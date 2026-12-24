"""Structured event log: one JSON object per line, in order, per session.

Logs contain answers and the ANONYMISED CV (both needed for replay), never the raw CV.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel


def _default(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if hasattr(value, "item"):  # numpy scalar
        return value.item()
    if isinstance(value, (set, tuple)):
        return list(value)
    raise TypeError(f"not JSON serialisable: {type(value)}")


def read_events(path: Path) -> list[dict[str, Any]]:
    """Split on newline only: str.splitlines() also breaks on U+2028 and similar,
    which can appear unescaped inside a candidate's answer or a PDF's text."""
    return [json.loads(line) for line in path.read_text("utf-8").split("\n") if line]


class EventLog:
    def __init__(self, session_id: str, path: Path | None = None,
                 clock: Callable[[], float] = time.time, keep: int | None = None):
        """keep=N resumes an existing log, discarding anything after its first N events
        (left behind if the server stopped halfway through a step)."""
        self.session_id = session_id
        self.path = path
        self.events: list[dict[str, Any]] = []
        self._clock = clock
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.events = read_events(path)[:keep] if keep and path.exists() else []
            lines = [json.dumps(event, ensure_ascii=False) + "\n" for event in self.events]
            path.write_text("".join(lines), "utf-8")

    def emit(self, event: str, **data: Any) -> None:
        record = {"seq": len(self.events), "ts": self._clock(),
                  "session_id": self.session_id, "event": event, "data": data}
        line = json.dumps(record, default=_default, ensure_ascii=False)
        self.events.append(json.loads(line))
        if self.path:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    def of(self, event: str) -> list[dict[str, Any]]:
        return [e["data"] for e in self.events if e["event"] == event]
