"""Provider-agnostic LLM interface, prompt templates and JSON parse-repair."""
from __future__ import annotations

import hashlib
import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from string import Template
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
PROMPT_DIR = Path(__file__).resolve().parents[1] / "generation" / "prompts"
DATA_TAGS = "cv_data|cv_evidence|jd_data|jd_context|job_title|passage|asked_questions"


class LLMOutputError(RuntimeError):
    """The model replied, but not with usable JSON (even after one repair attempt)."""


class LLMCallError(RuntimeError):
    """The model could not be reached or rejected the request."""


@dataclass(frozen=True)
class Prompt:
    task: str
    system: str
    user: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(f"{self.system}\0{self.user}".encode()).hexdigest()


@dataclass
class RawCompletion:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class LLMResult(Generic[T]):
    data: T
    raw: RawCompletion
    prompt_hash: str
    latency_s: float
    repaired: bool


def wrap_data(tag: str, text: str, **attributes: str) -> str:
    """Delimit untrusted text, defusing any delimiter it tries to forge."""
    safe = re.sub(rf"<(\s*/?\s*(?:{DATA_TAGS})\b)", r"(\1", text, flags=re.I)
    attrs = "".join(f' {k}="{re.sub(chr(34) + "|[<>]", "", v)}"' for k, v in attributes.items())
    return f"<{tag}{attrs}>\n{safe}\n</{tag}>"


@lru_cache
def _template(name: str) -> tuple[str, Template]:
    system, _, user = (PROMPT_DIR / f"{name}.txt").read_text("utf-8").partition("\n=== USER ===\n")
    if not user:
        raise ValueError(f"prompt {name} has no '=== USER ===' section")
    return system.strip(), Template(user.strip())


def render_prompt(task: str, **values: object) -> Prompt:
    system, user = _template(task)
    return Prompt(task, system, user.substitute({k: str(v) for k, v in values.items()}))


def parse_json_output(text: str, schema: type[T]) -> tuple[T, bool]:
    """Validate; on failure make exactly one repair (strip fences and surrounding text)."""
    try:
        return schema.model_validate_json(text), False
    except ValidationError:
        pass
    start = text.find("{")
    if start < 0:
        raise LLMOutputError(f"no JSON object in output for {schema.__name__}")
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
        return schema.model_validate(value), True
    except (json.JSONDecodeError, ValidationError) as exc:
        raise LLMOutputError(f"invalid {schema.__name__}: {type(exc).__name__}") from exc


class LLMClient(ABC):
    @abstractmethod
    def _complete(self, prompt: Prompt, schema: type[BaseModel]) -> RawCompletion:
        """Return raw model text. Raise LLMCallError or LLMOutputError."""

    def generate_json(self, prompt: Prompt, schema: type[T], log=None) -> LLMResult[T]:
        started = time.perf_counter()
        raw: RawCompletion | None = None
        repaired, error = False, None
        try:
            raw = self._complete(prompt, schema)
            data, repaired = parse_json_output(raw.text, schema)
            return LLMResult(data, raw, prompt.sha256, time.perf_counter() - started, repaired)
        except (LLMOutputError, LLMCallError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            if log:
                log.emit("llm_call", task=prompt.task, prompt_hash=prompt.sha256,
                         model=raw.model if raw else None, latency_s=time.perf_counter() - started,
                         input_tokens=raw.input_tokens if raw else None,
                         output_tokens=raw.output_tokens if raw else None,
                         repaired=repaired, error=error, raw_output=raw.text if raw else None)
