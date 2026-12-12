"""Strips a Markdown code fence around the JSON body of the module-output endpoints (D3.13).

The n8n agents return their output as text. Models sometimes wrap the JSON in ```json ... ```; without this
step such a body fails JSON parsing and costs one of the three validation attempts. n8n's HTTP client encodes
such a body, which is not valid JSON, as one JSON string; that form is unwrapped too. Only a fence around the
whole body is removed; anything else is passed through unchanged, so real errors still reach the validator.
"""
from __future__ import annotations

import json
import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

FENCED_PATHS = re.compile(
    r"^/(reviews/items/[^/]+/(web-research|document-analysis|assessment)|comparisons/[^/]+/narrative)/?$")
FENCE = re.compile(r"^```[A-Za-z0-9_-]*[ \t]*\r?\n(?P<body>.*?)\r?\n?[ \t]*```$", re.DOTALL)


def strip_json_fence(raw: bytes) -> bytes:
    try:
        text = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return raw
    if text.startswith('"'):
        try:
            decoded = json.loads(text)
        except ValueError:
            return raw
        text = decoded.strip() if isinstance(decoded, str) else text
    match = FENCE.match(text)
    return match.group("body").strip().encode("utf-8") if match else raw


class StripJsonFenceASGI:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or not FENCED_PATHS.match(scope["path"]):
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        more = True
        while more:
            message = await receive()
            if message["type"] != "http.request":   # client disconnected
                await self.app(scope, _replay([message], receive), send)
                return
            chunks.append(message.get("body", b""))
            more = message.get("more_body", False)
        body = strip_json_fence(b"".join(chunks))

        headers = [(k, v) for k, v in scope.get("headers", []) if k.lower() != b"content-length"]
        headers.append((b"content-length", str(len(body)).encode()))
        scope = {**scope, "headers": headers}
        await self.app(scope, _replay([{"type": "http.request", "body": body, "more_body": False}], receive), send)


def _replay(messages: list[Message], receive: Receive) -> Receive:
    pending = list(messages)

    async def replay() -> Message:
        if pending:
            return pending.pop(0)
        return await receive()

    return replay
