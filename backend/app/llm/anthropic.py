"""Claude API backend using structured outputs.

A refusal is not retried on another model: switching models silently would break
the provenance the paper relies on. It surfaces as LLMOutputError and is logged.
"""
from __future__ import annotations

import anthropic
from pydantic import BaseModel

from app.core.settings import LLMSettings
from app.llm.base import LLMCallError, LLMClient, LLMOutputError, Prompt, RawCompletion


class AnthropicLLM(LLMClient):
    def __init__(self, cfg: LLMSettings, client: anthropic.Anthropic | None = None):
        self._cfg = cfg
        self._client = client or anthropic.Anthropic(timeout=cfg.timeout_s)

    def _complete(self, prompt: Prompt, schema: type[BaseModel]) -> RawCompletion:
        try:
            response = self._client.messages.create(
                model=self._cfg.anthropic_model,
                max_tokens=self._cfg.max_tokens,
                system=prompt.system,
                messages=[{"role": "user", "content": prompt.user}],
                output_config={
                    "effort": self._cfg.anthropic_effort,
                    "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)},
                },
            )
        except anthropic.APIStatusError as exc:
            raise LLMCallError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMCallError("could not reach the Claude API") from exc
        except anthropic.AnthropicError as exc:  # e.g. no credentials configured
            raise LLMCallError(f"Claude client error: {exc}") from exc
        if response.stop_reason in ("refusal", "max_tokens"):
            raise LLMOutputError(f"Claude stopped early: {response.stop_reason}")
        text = "".join(b.text for b in response.content if b.type == "text")
        return RawCompletion(text, response.model, response.usage.input_tokens, response.usage.output_tokens)
