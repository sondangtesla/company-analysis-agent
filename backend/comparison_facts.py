"""Company comparison: the fact sheet built from stored review items (implementation/comparison_design.md).

Pure Python. Every fact and every stronger/weaker mark is decided here, never by a model.
Companies are listed alphabetically; every company gets the same base facts.
"""
from __future__ import annotations

from typing import Any, Optional

import document_approvals as approvals
from digest import BAND_LABEL, RECOMMENDATION_LABEL
from schemas import CHECKLIST_ITEMS

MISSING = "tidak tersedia"
NOT_IN_DOCUMENT = "tidak ditemukan di dokumen"
MARK_MIN_GAP = 10          # points between two scores before one counts as stronger (approved 2026-12-11)
DATE_WARNING_DAYS = 30

ASPECT_LABEL = {"price": "Kinerja harga", "risk": "Risiko (skor tinggi = lebih aman)",
                "profitability": "Profitabilitas", "leverage": "Leverage & likuiditas", "cash_flow": "Arus kas"}
RISK_VALUE = {"HIGH": "tinggi", "MEDIUM": "sedang", "LOW": "rendah"}
FLAG_LABEL = {
    "PRICE_SHOCK": "Guncangan harga", "DEEP_DRAWDOWN": "Penurunan harga dalam",
    "VOLATILITY_SPIKE": "Lonjakan volatilitas", "LOW_LIQUIDITY": "Likuiditas rendah",
    "NEGATIVE_EQUITY": "Ekuitas negatif", "HIGH_LEVERAGE": "Utang tinggi", "OPERATING_LOSS": "Rugi operasi",
    "THIN_OPERATING_MARGIN": "Margin operasi tipis", "NEGATIVE_FCF": "Arus kas bebas negatif",
    "LOSS_TWO_YEARS": "Rugi dua tahun", "PROFIT_WITHOUT_CASH": "Laba tanpa kas", "DISTRESS_ZONE": "Zona distress",
    "TRADING_SUSPENDED": "Saham tidak diperdagangkan",
}
OPINION_VALUE = {
    "unqualified": "wajar tanpa pengecualian",
    "unqualified_with_emphasis": "wajar tanpa pengecualian dengan penekanan",
    "qualified": "wajar dengan pengecualian", "adverse": "tidak wajar", "disclaimer": "tidak menyatakan pendapat",
    "not_found": NOT_IN_DOCUMENT,
}
GOING_CONCERN_VALUE = {"yes": "ada keraguan", "no": "tidak ada keraguan", "not_found": NOT_IN_DOCUMENT}
FIGURE_LABEL = {"revenue": "Pendapatan", "net_income": "Laba bersih", "total_assets": "Total aset"}
CHECKLIST_LABEL = {
    "operating_cash_flow": "Apakah laba menjadi kas?", "debt_due_12m": "Utang jatuh tempo 12 bulan",
    "covenant_breach": "Pelanggaran covenant", "contingencies_litigation": "Kontinjensi dan perkara hukum",
    "related_party": "Transaksi pihak berelasi", "concentration": "Konsentrasi pelanggan atau pemasok",
    "subsequent_events": "Peristiwa setelah tanggal pelaporan",
}
GAP_VALUE = {
    approvals.GAP_PENDING: "Dokumen menunggu persetujuan analis; kesimpulan tidak memakai dokumen.",
    approvals.GAP_RUNNING: "Dokumen yang disetujui masih dianalisis; kesimpulan belum memakainya.",
    approvals.GAP_DECLINED: "Pengiriman dokumen ditolak analis; kesimpulan tidak memakai dokumen.",
    approvals.GAP_FAILED: "Analisis dokumen setelah disetujui gagal; kesimpulan tidak memakai dokumen.",
}
GAP_PREFIX_VALUE = {
    "Annual report analysis failed": "Analisis laporan tahunan gagal; kesimpulan tidak memakai dokumen.",
    "No annual report location": "Tidak ada lokasi laporan tahunan; analisis dokumen tidak dilakukan.",
}


def number(value: float) -> str:
    """Indonesian decimal comma, at most two decimals."""
    return f"{float(value):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _gap_value(text: str) -> str:
    if text in GAP_VALUE:
        return GAP_VALUE[text]
    return next((value for prefix, value in GAP_PREFIX_VALUE.items() if text.startswith(prefix)), text)


def _company_facts(item: dict[str, Any]) -> list[dict[str, Any]]:
    ticker = item["ticker"]
    report = item.get("report") or {}
    gold = report.get("gold") or {}
    document = item.get("document_analysis") or {}
    facts: list[dict[str, Any]] = []

    def add(key: str, label: str, value: Optional[str], critical: bool = False) -> None:
        facts.append({"id": f"{ticker}.{key}", "ticker": ticker, "key": key, "label": label,
                      "value": value or MISSING, "critical": critical})

    total = gold.get("total_score")
    reliable = gold.get("score_reliable")
    add("total_score", "Skor total", None if total is None else number(total))
    add("band", "Kategori skor", BAND_LABEL.get(gold.get("band")))
    add("score_reliable", "Keandalan skor", None if reliable is None else ("andal" if reliable else "tidak andal"),
        critical=reliable is False)
    for aspect, label in ASPECT_LABEL.items():
        score = (gold.get("aspect_scores") or {}).get(aspect)
        add(aspect, label, None if score is None else number(score))

    add("risk_level", "Tingkat risiko (AI)", RISK_VALUE.get(item.get("ai_risk_level")),
        critical=item.get("ai_risk_level") == "HIGH")
    add("recommendation", "Rekomendasi (AI)", RECOMMENDATION_LABEL.get(item.get("ai_recommendation")))
    add("conditions", "Syarat yang disarankan", "; ".join(report.get("recommended_conditions") or []) or "tidak ada")

    for flag in gold.get("flags") or []:
        high = flag.get("severity") == "HIGH"
        add(f"flag.{flag['code']}", FLAG_LABEL.get(flag["code"], flag["code"]),
            f"ada (peringatan {RISK_VALUE.get(flag.get('severity'), 'sedang')})", critical=high)

    opinion = (document.get("auditor_opinion") or {}).get("opinion")
    add("auditor_opinion", "Opini auditor", OPINION_VALUE.get(opinion),
        critical=opinion is not None and opinion != "unqualified")
    doubt = (document.get("going_concern") or {}).get("doubt")
    add("going_concern", "Kelangsungan usaha", GOING_CONCERN_VALUE.get(doubt), critical=doubt == "yes")
    for check in document.get("figure_checks") or []:
        if check.get("matches") is False:
            difference = check.get("difference_pct")
            add(f"figure_mismatch.{check['metric']}",
                f"{FIGURE_LABEL.get(check['metric'], check['metric'])} berbeda dari data pasar",
                "angka laporan tidak sama" if difference is None else f"selisih {number(difference)}%")

    answers = {answer["item"]: answer for answer in document.get("analyst_checklist") or []}
    for key in CHECKLIST_ITEMS:
        answer = answers.get(key)
        value = None
        if answer is not None:
            value = answer.get("summary") if answer.get("status") == "found" else NOT_IN_DOCUMENT
        add(f"checklist.{key}", CHECKLIST_LABEL[key], value)

    add("news_tone", "Nada berita", (item.get("web_research") or {}).get("overall_tone"))
    for position, gap in enumerate(report.get("diligence_gaps") or [], start=1):
        add(f"gap.{position}", "Celah pemeriksaan", _gap_value(gap), critical=True)
    return facts


def _marks(items: list[dict[str, Any]], aspect: str) -> dict[str, list[str]]:
    scores = {}
    for item in items:
        score = (((item.get("report") or {}).get("gold") or {}).get("aspect_scores") or {}).get(aspect)
        if score is not None:
            scores[item["ticker"]] = float(score)
    if len(scores) < 2:
        return {"stronger": [], "weaker": []}
    highest, lowest = max(scores.values()), min(scores.values())
    # Rounded so that float noise does not turn a gap of exactly 10 into 9.999...
    near = lambda a, b: round(a - b, 2) < MARK_MIN_GAP
    if near(highest, lowest):
        return {"stronger": [], "weaker": []}
    stronger = [t for t, s in scores.items() if near(highest, s)]
    weaker = [t for t, s in scores.items() if near(s, lowest)]
    return {"stronger": [t for t in stronger if t not in weaker],
            "weaker": [t for t in weaker if t not in stronger]}


def _warnings(items: list[dict[str, Any]]) -> list[str]:
    def listing(values: dict[str, str]) -> str:
        return "; ".join(f"{ticker} {value}" for ticker, value in values.items())

    warnings = []
    sectors = {i["ticker"]: i.get("sector") or MISSING for i in items}
    if len(set(sectors.values())) > 1:
        warnings.append(f"Perusahaan berada di sektor yang berbeda ({listing(sectors)}); angka tidak sepenuhnya sebanding.")
    profiles = {i["ticker"]: ((i.get("gold_snapshot") or {}).get("score") or {}).get("profile") or MISSING
                for i in items}
    if len(set(profiles.values())) > 1:
        warnings.append(f"Skor dihitung dengan profil skor yang berbeda ({listing(profiles)}).")
    dates = [i["completed_at"] for i in items if i.get("completed_at")]
    if dates and (max(dates) - min(dates)).days > DATE_WARNING_DAYS:
        warnings.append(f"Tanggal review terpaut lebih dari {DATE_WARNING_DAYS} hari.")
    modules = {i["ticker"]: ", ".join(sorted(i["modules"])) for i in items}
    if len(set(modules.values())) > 1:
        warnings.append(f"Modul review berbeda ({listing(modules)}); yang tidak diperiksa bukan berarti baik.")
    return warnings


def build_facts(items: list[dict[str, Any]]) -> dict[str, Any]:
    """items: review.items rows of completed reviews, joined with company_name and sector."""
    items = sorted(items, key=lambda i: i["ticker"])
    return {
        "companies": [{
            "ticker": i["ticker"], "company_name": i.get("company_name"), "sector": i.get("sector"),
            "review_id": str(i["review_id"]), "modules": list(i["modules"]),
            "reviewed_at": i["completed_at"].isoformat() if i.get("completed_at") else None,
        } for i in items],
        "facts": [fact for i in items for fact in _company_facts(i)],
        "marks": {aspect: _marks(items, aspect) for aspect in ASPECT_LABEL},
        "warnings": _warnings(items),
    }
