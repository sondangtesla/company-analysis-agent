"""Internal relationship assessment of active partners (D2.20-D2.23).

Each sheet row is stored append-only in `ops.relationship_assessments`; a poor row opens one
`relationship_concern` change event in the same transaction. The assessment never enters the 0-100 score.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from pydantic import ValidationError

import config
import db
from db import Jsonb
from schemas import RelationshipAssessmentRowIn, RelationshipRowResult
from watchlist import normalize_symbol

logger = logging.getLogger(__name__)

ASSESSMENT_COLUMNS = ("id, ticker, period, payment_timeliness, delivery_quality, incident_count, "
                      "previous_conditions_met, notes, assessor, source_sheet_row, created_at")


def concern(row: dict[str, Any]) -> tuple[Optional[str], list[str]]:
    """D2.21: (severity, reasons). HIGH when previous conditions were not met; MEDIUM on a poor score
    (payment timeliness or delivery quality at or below 2) or many incidents (3 or more); else (None, [])."""
    reasons: list[str] = []
    if row["previous_conditions_met"] == "no":
        reasons.append("previous_conditions_not_met")
    if row["payment_timeliness"] <= config.RELATIONSHIP_POOR_SCORE_MAX:
        reasons.append("poor_payment_timeliness")
    if row["delivery_quality"] <= config.RELATIONSHIP_POOR_SCORE_MAX:
        reasons.append("poor_delivery_quality")
    if row["incident_count"] >= config.RELATIONSHIP_INCIDENTS_MIN:
        reasons.append("many_incidents")
    if not reasons:
        return None, []
    return ("HIGH" if "previous_conditions_not_met" in reasons else "MEDIUM"), reasons


def _first_error(exc: ValidationError) -> str:
    err = exc.errors()[0]
    field = ".".join(str(p) for p in err.get("loc", ())) or "row"
    return f"{field}: {err.get('msg')}"


def insert_rows(rows: list[dict[str, Any]]) -> list[RelationshipRowResult]:
    """Validate and store each row independently; one bad row never fails the others."""
    results: list[RelationshipRowResult] = []
    for index, raw in enumerate(rows):
        raw = raw if isinstance(raw, dict) else {}
        sheet_row = raw.get("sheet_row")
        try:
            row = RelationshipAssessmentRowIn.model_validate(raw)
        except ValidationError as exc:
            ticker = normalize_symbol(raw["ticker"]) if raw.get("ticker") else None
            results.append(RelationshipRowResult(index=index, sheet_row=sheet_row, ticker=ticker,
                                                 intake_status="error", intake_message=_first_error(exc)))
            continue

        symbol = normalize_symbol(row.ticker)
        try:
            with db.transaction() as conn:
                entry = conn.execute("select relationship_status from ops.watchlist where ticker = %s",
                                     (symbol,)).fetchone()
                if entry is None:
                    message = f"{symbol} is not on the watchlist"
                elif entry["relationship_status"] != "active_partner":
                    message = (f"{symbol} is {entry['relationship_status']}; only active partners can be assessed")
                else:
                    message = None
                if message:
                    results.append(RelationshipRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                                         intake_status="error", intake_message=message))
                    continue

                previous = conn.execute(
                    f"select {ASSESSMENT_COLUMNS} from ops.relationship_assessments where ticker = %s "
                    "order by created_at desc, id desc limit 1", (symbol,)).fetchone()
                stored = conn.execute(
                    f"""insert into ops.relationship_assessments (ticker, period, payment_timeliness,
                            delivery_quality, incident_count, previous_conditions_met, notes, assessor,
                            source_sheet_row)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning {ASSESSMENT_COLUMNS}""",
                    (symbol, row.period, row.payment_timeliness, row.delivery_quality, row.incident_count,
                     row.previous_conditions_met, row.notes, row.assessor, row.sheet_row),
                ).fetchone()
                severity, reasons = concern(stored)
                if severity:
                    conn.execute(
                        """insert into gold.risk_change_events (ticker, event_type, severity, previous, current)
                           values (%s, 'relationship_concern', %s, %s, %s)""",
                        (symbol, severity, Jsonb(previous) if previous else None,
                         Jsonb({**stored, "reasons": reasons})),
                    )
            text = f"{symbol} {row.period} assessment stored"
            if severity:
                text += f"; relationship_concern ({severity}) opened: {', '.join(reasons)}"
            results.append(RelationshipRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                                 intake_status="added", intake_message=text,
                                                 assessment_id=stored["id"], event_severity=severity))
        except Exception as exc:
            logger.exception("Relationship assessment failed for %s", symbol)
            results.append(RelationshipRowResult(index=index, sheet_row=row.sheet_row, ticker=symbol,
                                                 intake_status="error",
                                                 intake_message=f"{type(exc).__name__}: {exc}"))
    return results


def history(conn, ticker: str) -> list[dict[str, Any]]:
    return conn.execute(
        f"select {ASSESSMENT_COLUMNS} from ops.relationship_assessments where ticker = %s "
        "order by created_at desc, id desc", (ticker,)).fetchall()


def latest_and_previous(ticker: str) -> Optional[dict[str, Any]]:
    """MCP `get_relationship_assessment`: None when the ticker has no assessment (D2.23)."""
    with db.connection() as conn:
        rows = conn.execute(
            f"select {ASSESSMENT_COLUMNS} from ops.relationship_assessments where ticker = %s "
            "order by created_at desc, id desc limit 2", (ticker,)).fetchall()
    if not rows:
        return None
    latest = rows[0]
    severity, reasons = concern(latest)
    return {"ticker": ticker, "latest": latest, "previous": rows[1] if len(rows) > 1 else None,
            "concern_severity": severity, "concern_reasons": reasons}
