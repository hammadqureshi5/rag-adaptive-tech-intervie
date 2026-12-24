"""FastAPI application. Interactive API docs are at /docs."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from typing import Callable

from fastapi import FastAPI

from app import workflow
from app.api import admin, candidate, jobs, research
from app.api.deps import Auth
from app.core.runtime import Runtime


def create_app(make_runtime: Callable[[], Runtime] = Runtime) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = make_runtime()
        app.state.auth = Auth()
        app.state.runs = research.RunManager(app.state.runtime)
        if app.state.auth.generated:
            print(f"\n  Admin password for this run: {app.state.auth.password}"
                  "\n  (set INTERVIEW_ADMIN_PASSWORD to choose your own)\n", flush=True)
        threading.Thread(target=workflow.recover, args=(app.state.runtime,), daemon=True).start()
        yield
        app.state.runs.cancel()

    app = FastAPI(title="Adaptive Interview API", version="0.2.0", lifespan=lifespan)
    for router in (admin.auth_router, jobs.router, candidate.router, admin.router, research.router):
        app.include_router(router)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, object]:
        rt = app.state.runtime
        return {"status": "ok", "llm_provider": rt.settings.llm.provider, "calibrated": rt.current.scorer.calibrated}

    return app


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
app = create_app()
