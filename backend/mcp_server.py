"""MCP tools for the n8n synthesis agent (SPEC §5.8), served by FastAPI at `/mcp` (streamable HTTP).

Stateless JSON mode: every request stands alone, which suits the n8n MCP Client Tool. The endpoint is
wrapped by the shared-secret check (D2.13) in main.py.
"""
from __future__ import annotations

from typing import Any, Optional
from uuid import UUID

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

import insights
import relationship
import reviews
from watchlist import normalize_symbol

server = MCPServer(
    name="counterparty-risk",
    instructions=("Deterministic data for the counterparty risk review. Quote numbers exactly as returned; "
                  "never invent figures, pages, sources or dates."),
)


@server.tool()
def get_review_context(review_id: str) -> dict[str, Any]:
    """Watchlist data, selected modules, trigger reason and the gold snapshot (ratios, trends, market signals,
    quantitative score, flags, open events) of one review item. The first call stores the snapshot; later calls
    return the stored snapshot, so every number in the report comes from the same moment."""
    return reviews.review_context(UUID(review_id))


@server.tool()
def get_module_results(review_id: str) -> dict[str, Any]:
    """Validated L2 (web research, with event-study returns per article) and L3 (document analysis) outputs."""
    return reviews.module_results(UUID(review_id))


@server.tool()
def search_past_insights(ticker: str, query: str, review_id: Optional[str] = None) -> dict[str, Any]:
    """Up to five similar insights from earlier reviews of the same ticker, with review date and module.
    Pass the current review_id so that only reviews created before it are searched."""
    rows = insights.search_past(normalize_symbol(ticker), query, review_id)
    return {"ticker": normalize_symbol(ticker), "results": [_plain(r) for r in rows]}


@server.tool()
def get_relationship_assessment(ticker: str) -> dict[str, Any]:
    """Latest and previous internal relationship assessment of a partner (payment timeliness, delivery quality,
    incidents, whether earlier conditions were met). `assessment` is null when none exists; then the report
    states that no internal assessment is available."""
    symbol = normalize_symbol(ticker)
    return {"ticker": symbol, "assessment": _plain(relationship.latest_and_previous(symbol))}


def _plain(value: Any) -> Any:
    from db import jsonable

    return jsonable(value) if value is not None else None


def http_app():
    """Starlette app with the route `/mcp`; its session manager must run inside the FastAPI lifespan."""
    return server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        # Called from the n8n container as http://api:8000/mcp; access is guarded by the shared secret instead.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
