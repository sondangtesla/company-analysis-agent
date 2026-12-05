"""Shared-secret check between n8n and FastAPI (D2.13).

n8n sends `X-Webhook-Secret` on every write endpoint it calls and on `/mcp`; FastAPI sends the same header
on its call to the n8n review webhook. An unset WEBHOOK_SHARED_SECRET rejects every protected call (503),
so a missing configuration never leaves the endpoints open.
"""
from __future__ import annotations

import hmac
import json
from typing import Optional

from fastapi import Header, HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

import config


def secret_is_valid(provided: Optional[str]) -> bool:
    expected = config.WEBHOOK_SHARED_SECRET
    return bool(expected) and provided is not None and hmac.compare_digest(provided.encode(), expected.encode())


def check_secret(provided: Optional[str]) -> None:
    if not config.WEBHOOK_SHARED_SECRET:
        raise HTTPException(status_code=503, detail="WEBHOOK_SHARED_SECRET is not configured in .env")
    if not secret_is_valid(provided):
        raise HTTPException(status_code=401, detail=f"Missing or wrong {config.WEBHOOK_SECRET_HEADER} header")


def require_webhook_secret(x_webhook_secret: Optional[str] = Header(None, alias="X-Webhook-Secret")) -> None:
    """FastAPI dependency for the n8n-called write endpoints."""
    check_secret(x_webhook_secret)


def outbound_headers() -> dict[str, str]:
    return {config.WEBHOOK_SECRET_HEADER: config.WEBHOOK_SHARED_SECRET} if config.WEBHOOK_SHARED_SECRET else {}


class SecretRequiredASGI:
    """Wraps an ASGI app (the MCP endpoint) with the same check."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
            provided = headers.get(config.WEBHOOK_SECRET_HEADER.lower())
            status = 503 if not config.WEBHOOK_SHARED_SECRET else (None if secret_is_valid(provided) else 401)
            if status is not None:
                detail = ("WEBHOOK_SHARED_SECRET is not configured in .env" if status == 503
                          else f"Missing or wrong {config.WEBHOOK_SECRET_HEADER} header")
                body = json.dumps({"detail": detail}).encode()
                await send({"type": "http.response.start", "status": status,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)
