"""Structured event log: one JSON object per line, in order, per session.

Logs contain candidate answers (needed for replay) but never raw CV text.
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


class EventLog:
    def __init__(self, session_id: str, path: Path | None = None,
                 clock: Callable[[], float] = time.time):
        self.session_id = session_id
        self.path = path
        self.events: list[dict[str, Any]] = []
        self._clock = clock
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", "utf-8")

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
