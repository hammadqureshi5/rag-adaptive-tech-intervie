"""Shared dependencies: the runtime and admin authentication."""
from __future__ import annotations

import hmac
import os
import secrets
import time
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.runtime import Runtime

TOKEN_LIFETIME_S = 12 * 3600


class Auth:
    """One admin password from INTERVIEW_ADMIN_PASSWORD; login tokens live in memory."""

    def __init__(self):
        self.generated = "INTERVIEW_ADMIN_PASSWORD" not in os.environ
        self.password = os.environ.get("INTERVIEW_ADMIN_PASSWORD") or secrets.token_urlsafe(9)
        self._tokens: dict[str, float] = {}

    def login(self, password: str) -> str | None:
        if not hmac.compare_digest(password.encode(), self.password.encode()):
            time.sleep(0.5)  # slow down guessing
            return None
        now = time.time()
        self._tokens = {t: exp for t, exp in self._tokens.items() if exp > now}
        token = secrets.token_urlsafe(32)
        self._tokens[token] = now + TOKEN_LIFETIME_S
        return token

    def valid(self, token: str) -> bool:
        return self._tokens.get(token, 0) > time.time()


def get_runtime(request: Request) -> Runtime:
    return request.app.state.runtime


def require_admin(request: Request,
                  credentials: Annotated[HTTPAuthorizationCredentials | None,
                                         Depends(HTTPBearer(auto_error=False))] = None) -> None:
    if credentials is None or not request.app.state.auth.valid(credentials.credentials):
        raise HTTPException(401, "Please sign in.", headers={"WWW-Authenticate": "Bearer"})


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]
