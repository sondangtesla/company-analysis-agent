"""Digest payload and HTML for one batch (SPEC §5.7, D2.7, D2.8). Text in Bahasa Indonesia.

Sections: "Perlu keputusan" (sorted HIGH -> LOW), then "Tidak ada perubahan material (FYI)" (partner reviews
recommended CONTINUE at LOW risk), then items that failed. n8n only sends the HTML.
"""
from __future__ import annotations

from html import escape
from typing import Any, Optional

import config
from db import jsonable

RISK_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
RISK_LABEL = {"HIGH": "TINGGI", "MEDIUM": "SEDANG", "LOW": "RENDAH"}
BAND_LABEL = {"healthy": "sehat", "needs_attention": "perlu perhatian", "weak": "lemah"}
RECOMMENDATION_LABEL = {
    "PROCEED": "Lanjutkan", "PROCEED_WITH_CONDITIONS": "Lanjutkan dengan syarat", "DO_NOT_PROCEED": "Jangan lanjutkan",
    "CONTINUE": "Pertahankan", "CONTINUE_WITH_CONDITIONS": "Pertahankan dengan syarat", "TERMINATE": "Akhiri",
}
REVIEW_TYPE_LABEL = {"candidate": "Kandidat", "partner": "Mitra"}
AUTOMATION_NOTE = ("Analisis ini dibuat secara otomatis dari data publik dan penilaian internal. "
                   "Analisis ini mendukung, bukan menggantikan, keputusan analis.")


def is_fyi(row: dict[str, Any]) -> bool:
    return row["review_type"] == "partner" and row["recommendation"] == "CONTINUE" and row["risk_level"] == "LOW"


def build_payload(conn, batch_id) -> dict[str, Any]:
    batch = conn.execute("select batch_id, created_at, status, decided_at from review.batches where batch_id = %s",
                         (batch_id,)).fetchone()
    items = conn.execute(
        """select i.review_id, i.ticker, w.company_name, i.review_type, i.modules, i.status, i.ai_risk_level,
                  i.ai_recommendation, i.report, i.error_message, i.final_decision
           from review.items i join ops.watchlist w using (ticker) where i.batch_id = %s order by i.ticker""",
        (batch_id,)).fetchall()
    needs, fyi, failed = [], [], []
    for item in items:
        url = f"{config.DASHBOARD_BASE_URL}/reports/{item['review_id']}"
        if item["status"] != "completed":
            failed.append({"review_id": item["review_id"], "ticker": item["ticker"],
                           "company_name": item["company_name"], "error_message": item["error_message"],
                           "report_url": url})
            continue
        report = item["report"] or {}
        gold = report.get("gold") or {}
        row = {"review_id": item["review_id"], "ticker": item["ticker"], "company_name": item["company_name"],
               "review_type": item["review_type"], "modules": item["modules"],
               "risk_level": item["ai_risk_level"], "recommendation": item["ai_recommendation"],
               "recommended_conditions": report.get("recommended_conditions") or [],
               "total_score": gold.get("total_score"), "band": gold.get("band"),
               "headline": report.get("headline"), "key_changes": report.get("key_changes") or [],
               "final_decision": item["final_decision"], "report_url": url}
        (fyi if is_fyi(row) else needs).append(row)
    needs.sort(key=lambda r: (RISK_ORDER.get(r["risk_level"], 9), r["ticker"]))
    return jsonable({"batch_id": batch["batch_id"], "created_at": batch["created_at"], "status": batch["status"],
                     "recipient": config.DIGEST_RECIPIENT or None,
                     "subject": f"Review risiko mitra: {len(needs)} perlu keputusan, {len(fyi)} FYI",
                     "needs_decision": needs, "fyi": fyi, "failed": failed,
                     "automation_note": AUTOMATION_NOTE})


def _score(total: Optional[float], band: Optional[str]) -> str:
    if total is None:
        return "-"
    return f"{total:.1f} ({escape(BAND_LABEL.get(band, band or '-'))})"


def _card_html(row: dict[str, Any]) -> str:
    """One ticker as a stacked card. Plain tags only: the n8n form sanitizer drops style and class (D3.28)."""
    risk = row["risk_level"]
    code = row["recommendation"] or "-"
    recommendation = RECOMMENDATION_LABEL.get(code, code)
    parts = [
        f"<h4>{escape(row['ticker'])} &middot; Risiko {escape(RISK_LABEL.get(risk, risk or '-'))} &middot; "
        f"{escape(recommendation)} ({escape(code)})</h4>",
        f"<p>{escape(row['company_name'] or '')} &middot; "
        f"{escape(REVIEW_TYPE_LABEL.get(row['review_type'], row['review_type']))} &middot; "
        f"Skor {_score(row['total_score'], row['band'])}</p>",
    ]
    if row["headline"]:
        parts.append(f"<p>{escape(row['headline'])}</p>")
    if row["key_changes"]:
        parts.append("<p><b>Perubahan utama</b></p><ul>"
                     + "".join(f"<li>{escape(c)}</li>" for c in row["key_changes"]) + "</ul>")
    if row["recommended_conditions"]:
        parts.append("<p><b>Syarat</b></p><ul>"
                     + "".join(f"<li>{escape(c)}</li>" for c in row["recommended_conditions"]) + "</ul>")
    parts.append(f'<p><a href="{escape(row["report_url"], quote=True)}" target="_blank">Buka laporan</a></p>')
    return "<div>" + "".join(parts) + "</div>"


def _cards(rows: list[dict[str, Any]]) -> str:
    return "".join(_card_html(r) for r in rows)


def render_html(payload: dict[str, Any]) -> str:
    parts = [
        "<div>",
        "<h2>Ringkasan review risiko mitra</h2>",
        f"<p>Batch {escape(str(payload['batch_id']))} &middot; "
        f"dibuat {escape(str(payload['created_at'])[:16].replace('T', ' '))}</p>",
        f"<h3>Perlu keputusan ({len(payload['needs_decision'])})</h3>",
        _cards(payload["needs_decision"]) if payload["needs_decision"] else "<p>Tidak ada.</p>",
        f"<h3>Tidak ada perubahan material (FYI) ({len(payload['fyi'])})</h3>",
        _cards(payload["fyi"]) if payload["fyi"] else "<p>Tidak ada.</p>",
    ]
    if payload["failed"]:
        items = "".join(f"<li><strong>{escape(f['ticker'])}</strong>: {escape(f['error_message'] or 'gagal')}</li>"
                        for f in payload["failed"])
        parts.append(f"<h3>Gagal diproses ({len(payload['failed'])})</h3><ul>{items}</ul>")
    parts.append(f"<p><i>{escape(payload['automation_note'])}</i></p>")
    parts.append("</div>")
    return "\n".join(parts)
