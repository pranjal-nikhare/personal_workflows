"""Optional static API key authentication for Shortcuts and frontend clients."""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, Query, Request, status

from backend.core.config import Settings, get_settings


def verify_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    api_key: str | None = Query(default=None),
) -> None:
    """Validate optional static API key via `X-API-Key` header or `api_key` query param.

    When `settings.api_key` is empty, authentication is disabled so simple
    local iPhone Shortcuts work out of the box.
    """
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    expected = settings.api_key
    if not expected:
        return

    provided = x_api_key if x_api_key is not None else api_key
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )
