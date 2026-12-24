"""Process-wide state: settings file, database, loaded models and knowledge versions."""
from __future__ import annotations

import os
import threading
from collections import OrderedDict, defaultdict
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from ruamel.yaml import YAML
from sqlmodel import Session

from app.core.db import make_engine
from app.core.knowledge import KnowledgeFiles
from app.core.logging import EventLog
from app.core.settings import ROOT, Settings, load_settings
from app.pipeline import Models, Services

# Not editable at runtime: changing these needs a restart (or would break provenance).
LOCKED_SECTIONS = {"seed", "models", "paths"}


class SettingsError(ValueError):
    pass


def cv_cipher() -> Fernet | None:
    key = os.environ.get("INTERVIEW_CV_KEY")
    return Fernet(key) if key else None


class Runtime:
    def __init__(self, settings_path: Path | None = None, use_models: bool = True):
        self.settings_path = settings_path or ROOT / "config" / "settings.yaml"
        self.settings = load_settings(self.settings_path)
        self.engine = make_engine(self.settings.resolve(self.settings.paths.database))
        self.models = Models.load(self.settings, use_models)
        self.files = KnowledgeFiles.current(self.settings)  # the live, editable files
        self.logs = self.settings.resolve(self.settings.paths.logs)
        self.knowledge_root = self.logs / "knowledge"
        self.edit_lock = threading.RLock()  # settings, bank, passages, taxonomy
        self.reindex_status: dict[str, Any] = {"state": "idle", "error": None}
        self._pinned: OrderedDict[str, Services] = OrderedDict()
        self._session_locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self._guard = threading.Lock()
        self.reload()

    # ---- database, logs, locks ----
    def db(self) -> Session:
        return Session(self.engine, expire_on_commit=False)

    def session_log(self, session_id: str, keep: int | None = None) -> EventLog:
        return EventLog(session_id, self.log_path(session_id), keep=keep)

    def log_path(self, session_id: str) -> Path:
        return self.logs / f"{session_id}.jsonl"

    def raw_cv_path(self, session_id: str) -> Path:
        return self.settings.resolve(self.settings.paths.raw_cvs) / f"{session_id}.bin"

    def session_lock(self, session_id: str) -> threading.RLock:
        with self._guard:
            return self._session_locks[session_id]

    # ---- knowledge ----
    def reload(self) -> None:
        """Rebuild indexes from the files. If that fails, the old version stays in use."""
        with self.edit_lock:
            digest = self.files.save_snapshot(self.knowledge_root)
            self.current = Services.build(self.settings, models=self.models,
                                          files=KnowledgeFiles.in_snapshot(self.knowledge_root / digest))
            self.digest = digest

    def pin_knowledge(self) -> str:
        """Digest of the knowledge now in use. New sessions store it and keep using that version."""
        with self.edit_lock:
            self._remember(self.digest, self.current)
            return self.digest

    def _remember(self, digest: str, services: Services) -> None:
        self._pinned[digest] = services
        while len(self._pinned) > 4:
            self._pinned.popitem(last=False)

    def services_for(self, settings: Settings, digest: str, llm=None) -> Services:
        """Services for a session: its own settings and its own knowledge version."""
        with self.edit_lock:
            base = self._pinned.get(digest)
            chunking = (settings.retrieval.chunk_tokens, settings.retrieval.chunk_overlap)
            if base is None or chunking != (base.settings.retrieval.chunk_tokens,
                                            base.settings.retrieval.chunk_overlap):
                folder = self.knowledge_root / digest
                if not folder.exists():
                    raise FileNotFoundError(f"knowledge snapshot {digest} is missing")
                base = Services.build(settings, models=self.models, files=KnowledgeFiles.in_snapshot(folder))
                self._remember(digest, base)
        return base.with_settings(settings, llm)

    # ---- settings ----
    def update_settings(self, changes: dict[str, Any]) -> Settings:
        """Validate, write back to the settings file (keeping its comments), then apply.

        Interviews already prepared keep the settings they started with.
        """
        with self.edit_lock:
            yaml = YAML()
            yaml.preserve_quotes = True
            yaml.width = 4096
            raw = yaml.load(self.settings_path.read_text("utf-8"))
            for section, values in changes.items():
                if section in LOCKED_SECTIONS or section not in raw or not isinstance(values, dict):
                    raise SettingsError(f"'{section}' cannot be changed here")
                for key, value in values.items():
                    if key not in raw[section]:
                        raise SettingsError(f"unknown setting '{section}.{key}'")
                    if isinstance(raw[section][key], dict) and isinstance(value, dict):
                        for inner, inner_value in value.items():
                            existing = {str(k): k for k in raw[section][key]}
                            if inner not in existing:
                                raise SettingsError(f"unknown setting '{section}.{key}.{inner}'")
                            raw[section][key][existing[inner]] = inner_value
                    else:
                        raw[section][key] = value
            temporary = self.settings_path.with_suffix(".tmp")
            try:
                with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                    yaml.dump(raw, handle)
                updated = load_settings(temporary)
                if updated.privacy.store_raw_cv and cv_cipher() is None:
                    raise SettingsError("set INTERVIEW_CV_KEY before turning on raw CV storage")
                temporary.replace(self.settings_path)
            finally:
                temporary.unlink(missing_ok=True)
            self.settings = updated
            self.current = self.current.with_settings(updated)
            return updated
