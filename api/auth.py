from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .config import get_settings

security = HTTPBasic()


def require_auth(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    """Single-password basic auth; username ignored.

    The constant-time compare is on the password only, but using `secrets.compare_digest`
    keeps us from leaking length differences on the password specifically.
    """
    expected = get_settings().feed_password.encode("utf-8")
    provided = credentials.password.encode("utf-8")
    if not secrets.compare_digest(expected, provided):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username or "user"
