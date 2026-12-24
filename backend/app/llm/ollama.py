"""Local Ollama backend using schema-constrained output."""
from __future__ import annotations

import httpx
from pydantic import BaseModel

from app.core.settings import LLMSettings
from app.llm.base import LLMCallError, LLMClient, Prompt, RawCompletion


class OllamaLLM(LLMClient):
    def __init__(self, cfg: LLMSettings, seed: int, transport: httpx.BaseTransport | None = None):
        self._cfg = cfg
        self._seed = seed
        self._http = httpx.Client(base_url=cfg.ollama_url, timeout=cfg.timeout_s, transport=transport)

    def _complete(self, prompt: Prompt, schema: type[BaseModel]) -> RawCompletion:
        body = {
            "model": self._cfg.ollama_model,
            "stream": False,
            "format": schema.model_json_schema(),
            "options": {"temperature": 0, "seed": self._seed, "num_ctx": self._cfg.ollama_num_ctx},
            "messages": [{"role": "system", "content": prompt.system},
                         {"role": "user", "content": prompt.user}],
        }
        try:
            response = self._http.post("/api/chat", json=body)
            response.raise_for_status()
            payload = response.json()
            text = payload["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LLMCallError(f"Ollama request failed ({type(exc).__name__}). Is Ollama running, and is "
                               f"{self._cfg.ollama_model} pulled?") from exc
        return RawCompletion(text, self._cfg.ollama_model, payload.get("prompt_eval_count"),
                             payload.get("eval_count"))
