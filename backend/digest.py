"""Digest payload and HTML email for one batch (SPEC §5.7, D2.7, D2.8, D4.18, D4.19). Text in Bahasa Indonesia.

Sections: "Perlu keputusan" (sorted HIGH -> LOW), then "Tanpa perubahan material" (partner reviews
recommended CONTINUE at LOW risk), then items that failed. n8n only sends the HTML; the button opens the
decision page of the dashboard.

The email is a complete HTML document for mail clients: layout tables, inline styles, no scripts and no
external CSS. Design (D4.18): each ticker is a "decision slip" with a heavy ticker code and a thick left rule
in its risk colour; the risk is always written out next to the colour.
"""
from __future__ import annotations

from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo
from typing import Any, Optional

import config
from db import jsonable
from document_approvals import UNRESOLVED

JAKARTA = ZoneInfo("Asia/Jakarta")
RISK_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
RISK_LABEL = {"HIGH": "Risiko tinggi", "MEDIUM": "Risiko sedang", "LOW": "Risiko rendah"}
BAND_LABEL = {"healthy": "sehat", "needs_attention": "perlu perhatian", "weak": "lemah"}
RECOMMENDATION_LABEL = {
    "PROCEED": "Lanjutkan", "PROCEED_WITH_CONDITIONS": "Lanjutkan dengan syarat", "DO_NOT_PROCEED": "Jangan lanjutkan",
    "CONTINUE": "Teruskan kemitraan", "CONTINUE_WITH_CONDITIONS": "Teruskan dengan syarat",
    "TERMINATE": "Akhiri kemitraan",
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
                  i.ai_recommendation, i.report, i.error_message, i.final_decision,
                  d.status as document_status, d.file_name, d.page_count
           from review.items i join ops.watchlist w using (ticker)
           left join lateral (select status, file_name, page_count from review.document_approvals a
                              where a.review_id = i.review_id order by a.requested_at desc limit 1) d on true
           where i.batch_id = %s order by i.ticker""",
        (batch_id,)).fetchall()
    needs, fyi, failed, documents = [], [], [], []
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
               "final_decision": item["final_decision"], "report_url": url,
               "document_declined": item["document_status"] in ("declined", "closed")}
        (fyi if is_fyi(row) else needs).append(row)
        if item["document_status"] in UNRESOLVED and item["final_decision"] is None:
            documents.append({"ticker": item["ticker"], "status": item["document_status"],
                              "file_name": item["file_name"], "page_count": item["page_count"], "report_url": url})
    needs.sort(key=lambda r: (RISK_ORDER.get(r["risk_level"], 9), r["ticker"]))
    recipient, subject = config.DIGEST_RECIPIENT, _subject(needs, fyi)
    if documents:                       # the decision email waits; the analyst is told first
        recipient = config.ANALYST_RECIPIENT or config.DIGEST_RECIPIENT
        subject = "Perlu persetujuan analis: dokumen " + ", ".join(_short(d["ticker"]) for d in documents)
    return jsonable({"batch_id": batch["batch_id"], "created_at": batch["created_at"], "status": batch["status"],
                     "email_kind": "document_alert" if documents else "decision_digest", "documents": documents,
                     "recipient": recipient or None,
                     "subject": subject,
                     "decide_url": f"{config.DASHBOARD_BASE_URL}/batches/{batch['batch_id']}/decide",
                     "needs_decision": needs, "fyi": fyi, "failed": failed,
                     "automation_note": AUTOMATION_NOTE})


def _subject(needs: list, fyi: list) -> str:
    total = len(needs) + len(fyi)
    tickers = ", ".join(_short(r["ticker"]) for r in needs + fyi)
    return f"Keputusan diperlukan: {total} review risiko mitra ({tickers})" if total else "Review risiko mitra selesai"


# ---------------------------------------------------------------------------
# HTML email (D4.18, D4.19)
# ---------------------------------------------------------------------------
INK, MUTED, PAPER, SHEET, RULE, ACTION = "#1b2633", "#556273", "#eef1f5", "#ffffff", "#d3dae3", "#2c4a8c"
RISK_COLOR = {"HIGH": "#b42318", "MEDIUM": "#b54708", "LOW": "#067647"}
FONT = "'Instrument Sans','Segoe UI',Roboto,Helvetica,Arial,sans-serif"
TICKER_FONT = "'Instrument Sans','Arial Narrow','Roboto Condensed','Segoe UI',Arial,sans-serif"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")
BAND_COLOR = {"weak": "#b42318", "needs_attention": "#b54708", "healthy": "#067647"}


def _short(ticker: str) -> str:
    return ticker.removesuffix(".JK")


def _date(value: Any) -> str:
    """'2026-12-08T10:15:00+07:00' -> '8 Des 2026, 10.15' (Asia/Jakarta, as the dashboard writes it)."""
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(JAKARTA)
    except ValueError:
        return escape(str(value))
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}, {moment:%H.%M}"


def _square(color: str) -> str:
    return (f'<span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:{color};'
            f'margin-right:6px;vertical-align:1px;"></span>')


def _risk(level: Optional[str]) -> str:
    color = RISK_COLOR.get(level or "", MUTED)
    return f"{_square(color)}{escape(RISK_LABEL.get(level or '', 'Risiko belum dinilai'))}"


def _score(total: Optional[float], band: Optional[str]) -> str:
    if total is None:
        return "Skor belum ada"
    label = BAND_LABEL.get(band, band or "")
    return f"Skor {total:.1f}".replace(".", ",") + (f" ({escape(label)})" if label else "")


def _list(title: str, values: list[str]) -> str:
    rows = "".join(f'<li style="margin:0 0 4px;">{escape(v)}</li>' for v in values)
    return (f'<p style="margin:14px 0 4px;font-size:13px;font-weight:600;color:{INK};">{title}</p>'
            f'<ul style="margin:0;padding-left:18px;font-size:14px;line-height:1.5;color:{INK};">{rows}</ul>')


def _slip(row: dict[str, Any]) -> str:
    """One ticker as a decision slip: heavy ticker code, the risk rule on the left, the AI recommendation."""
    color = RISK_COLOR.get(row["risk_level"] or "", RULE)
    code = row["recommendation"] or ""
    review_type = REVIEW_TYPE_LABEL.get(row["review_type"], row["review_type"])
    parts = [
        f'<p style="margin:0;font-family:{TICKER_FONT};font-size:28px;line-height:1;font-weight:700;'
        f'font-stretch:condensed;letter-spacing:0.5px;color:{INK};">{escape(_short(row["ticker"]))}</p>',
        f'<p style="margin:6px 0 0;font-size:13px;color:{MUTED};">{escape(row["company_name"] or "")}, '
        f'{escape(review_type.lower())}, {_score(row["total_score"], row["band"])}</p>',
        f'<p style="margin:14px 0 0;font-size:14px;color:{INK};">{_risk(row["risk_level"])}'
        f'<span style="color:{MUTED};">&nbsp;&nbsp;Rekomendasi AI:</span> '
        f'<strong>{escape(RECOMMENDATION_LABEL.get(code, code or "-"))}</strong></p>',
    ]
    if row["headline"]:
        parts.append(f'<p style="margin:10px 0 0;font-size:15px;line-height:1.5;color:{INK};">'
                     f'{escape(row["headline"])}</p>')
    if row.get("document_declined"):
        used = " dan ".join(m for m in row["modules"] if m != "L3") or "data kuantitatif"
        parts.append(f'<p style="margin:12px 0 0;font-size:14px;line-height:1.5;color:{INK};">'
                     f'<strong>Dokumen tidak dipakai: rekomendasi ini hanya dari {escape(used)}.</strong></p>')
    if row["key_changes"]:
        parts.append(_list("Perubahan utama", row["key_changes"][:4]))
    if row["recommended_conditions"]:
        parts.append(_list("Syarat yang disarankan", row["recommended_conditions"][:4]))
    parts.append(f'<p style="margin:14px 0 0;font-size:14px;"><a href="{escape(row["report_url"], quote=True)}" '
                 f'style="color:{ACTION};font-weight:600;text-decoration:underline;">Buka laporan lengkap</a></p>')
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="margin:0 0 12px;background:{SHEET};border:1px solid {RULE};border-left:4px solid {color};'
            f'border-radius:4px;"><tr><td style="padding:18px 20px;font-family:{FONT};">'
            + "".join(parts) + "</td></tr></table>")


def _section(title: str, note: str = "") -> str:
    extra = f'<span style="font-weight:400;color:{MUTED};"> {escape(note)}</span>' if note else ""
    return (f'<p style="margin:28px 0 10px;font-family:{FONT};font-size:15px;font-weight:600;color:{INK};">'
            f'{escape(title)}{extra}</p>')


def _tape(rows: list[dict[str, Any]]) -> str:
    """The batch at a glance: every ticker with its risk colour, in decision order."""
    cells = "".join(
        f'<td style="padding:0 8px 0 0;"><span style="display:inline-block;padding:4px 10px 4px 8px;'
        f'border-left:3px solid {RISK_COLOR.get(r["risk_level"] or "", RULE)};background:{SHEET};'
        f'font-family:{TICKER_FONT};font-size:13px;font-weight:700;color:{INK};">'
        f'{escape(_short(r["ticker"]))}</span></td>' for r in rows)
    return f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:16px 0 0;"><tr>{cells}</tr></table>'


def _button(url: str, label: str) -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 0;"><tr>'
            f'<td style="background:{ACTION};border-radius:4px;">'
            f'<a href="{escape(url, quote=True)}" style="display:inline-block;padding:13px 22px;font-family:{FONT};'
            f'font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;">{escape(label)}</a></td></tr></table>')


def _document_line(document: dict[str, Any]) -> str:
    state = {"pending": "menunggu persetujuan", "running": "sedang dianalisis",
             "failed": "analisis setelah disetujui gagal; coba lagi atau tolak"}[document["status"]]
    return (f'<strong>{escape(_short(document["ticker"]))}</strong>: {escape(document["file_name"])}, '
            f'{document["page_count"]} halaman, {state}.')


def render_alert(payload: dict[str, Any]) -> str:
    """The analyst's email: one solid red box; the decision email follows after every document is answered."""
    red = RISK_COLOR["HIGH"]
    rows = "".join(
        f'<p style="margin:16px 0 8px;font-size:15px;line-height:1.5;color:#ffffff;">{_document_line(d)}</p>'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
        f'<td bgcolor="#ffffff" style="background:#ffffff;border-radius:4px;">'
        f'<a href="{escape(d["report_url"], quote=True)}" style="display:inline-block;padding:11px 20px;'
        f'font-size:15px;font-weight:700;color:{red};text-decoration:none;">'
        f'Tinjau dokumen {escape(_short(d["ticker"]))}</a></td></tr></table>' for d in payload["documents"])
    body = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
        f'<tr><td bgcolor="{red}" style="background:{red};border-radius:6px;padding:26px 24px;font-family:{FONT};'
        f'color:#ffffff;">'
        f'<h1 style="margin:0;font-size:24px;line-height:1.25;font-weight:700;color:#ffffff;">'
        f'&#9888; Perlu persetujuan analis</h1>{rows}'
        f'<p style="margin:20px 0 0;font-size:14px;line-height:1.5;color:#ffffff;">'
        f'Email keputusan ditahan sampai semua dokumen dijawab.</p></td></tr></table>'
        f'<p style="margin:20px 0 0;font-family:{FONT};font-size:12px;line-height:1.5;color:{MUTED};">'
        f'Batch {escape(str(payload["batch_id"])[:8])}, dibuat {_date(payload["created_at"])}.</p>'
    )
    return _document(payload["subject"], body)


def render_email(payload: dict[str, Any]) -> str:
    return render_alert(payload) if payload.get("email_kind") == "document_alert" else render_html(payload)


def _document(subject: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="id">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="color-scheme" content="light">\n'
        f'<title>{escape(subject)}</title>\n</head>\n'
        f'<body style="margin:0;padding:0;background:{PAPER};">\n'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{PAPER};">'
        f'<tr><td align="center" style="padding:32px 12px;">\n'
        f'<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;max-width:600px;"><tr><td style="text-align:left;">\n'
        + body
        + "\n</td></tr></table>\n</td></tr></table>\n</body>\n</html>\n"
    )


def render_html(payload: dict[str, Any]) -> str:
    needs, fyi, failed = payload["needs_decision"], payload["fyi"], payload["failed"]
    decidable = len(needs) + len(fyi)
    title = (f"{decidable} perusahaan menunggu keputusan Anda" if decidable
             else "Tidak ada perusahaan yang bisa diputuskan")
    batch = str(payload["batch_id"])
    preheader = ", ".join(f"{_short(r['ticker'])} {RISK_LABEL.get(r['risk_level'] or '', '').lower()}"
                          for r in needs + fyi)
    decide_url = payload.get("decide_url") or f"{config.DASHBOARD_BASE_URL}/batches/{batch}/decide"

    body = [
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>',
        f'<p style="margin:0;font-family:{FONT};font-size:13px;color:{MUTED};">'
        f'<span style="display:inline-block;width:3px;height:12px;background:#b42318;margin-right:2px;"></span>'
        f'<span style="display:inline-block;width:3px;height:12px;background:#b54708;margin-right:2px;"></span>'
        f'<span style="display:inline-block;width:3px;height:12px;background:#067647;margin-right:8px;"></span>'
        f'Pemantauan risiko mitra</p>',
        f'<h1 style="margin:20px 0 0;font-family:{FONT};font-size:26px;line-height:1.2;font-weight:600;'
        f'color:{INK};">{escape(title)}</h1>',
        f'<p style="margin:8px 0 0;font-family:{FONT};font-size:14px;color:{MUTED};">'
        f'Batch {escape(batch[:8])}, dibuat {_date(payload["created_at"])}. Setiap keputusan sudah terisi '
        f'sesuai rekomendasi AI; Anda tinggal memeriksa dan menyimpannya.</p>',
    ]
    if decidable:
        body.append(_tape(needs + fyi))
        body.append(_button(decide_url, "Buka halaman keputusan"))
    if needs:
        body.append(_section("Perlu keputusan", "diurutkan dari risiko tertinggi"))
        body.extend(_slip(r) for r in needs)
    if fyi:
        body.append(_section("Tanpa perubahan material", "mitra berisiko rendah, rekomendasi teruskan"))
        body.extend(_slip(r) for r in fyi)
    if failed:
        body.append(_section("Tidak dapat diproses"))
        rows = "".join(
            f'<li style="margin:0 0 6px;"><strong>{escape(_short(f["ticker"]))}</strong> '
            f'<span style="color:{MUTED};">{escape(f["error_message"] or "gagal diproses")}</span></li>'
            for f in failed)
        body.append(f'<ul style="margin:0;padding-left:18px;font-family:{FONT};font-size:14px;line-height:1.5;'
                    f'color:{INK};">{rows}</ul>')
        body.append(f'<p style="margin:8px 0 0;font-family:{FONT};font-size:13px;color:{MUTED};">'
                    f'Ticker ini bisa direview ulang dari watchlist.</p>')
    if decidable:
        body.append(_button(decide_url, "Buka halaman keputusan"))
    body.append(f'<p style="margin:32px 0 0;padding-top:16px;border-top:1px solid {RULE};font-family:{FONT};'
                f'font-size:12px;line-height:1.5;color:{MUTED};">{escape(payload["automation_note"])}</p>')

    return _document(payload["subject"], "\n".join(body))
