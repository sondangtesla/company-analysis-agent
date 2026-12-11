"""Company comparison: neutrality checks, storage and the hand-off to n8n (implementation/comparison_design.md).

The fact sheet is built here (comparison_facts) and stored with the comparison, so an older comparison does not
change when a company is reviewed again. The model only writes a narrative that cites fact ids, and nothing is
stored unless `validate_narrative` accepts it.
"""
from __future__ import annotations

import re
from typing import Any, Optional
from uuid import UUID

import httpx

import config
import db
import security
import watchlist
from comparison_facts import build_facts
from db import Jsonb, jsonable
from reviews import Conflict, Invalid, NotFound, merge_usage, usage_entry
from schemas import Claim, ComparisonIn, ComparisonNarrativeOut, FailureIn

# Wording that names a winner or tells the analyst what to choose (whole words, any case).
RANKING_WORDS = ("terbaik", "terburuk", "paling unggul", "pemenang", "juara", "sebaiknya pilih",
                 "disarankan memilih", "lebih layak dipilih", "best", "winner")
RANKING = re.compile(r"\b(" + "|".join(w.replace(" ", r"\s+") for w in RANKING_WORDS) + r")\b", re.IGNORECASE)
# A number that is not part of a word: "70", "72,45" and "1.250" count, the "3" in "L3" does not.
NUMBER = re.compile(r"(?<![A-Za-z\d.,])\d+(?:[.,]\d+)*|(?<=Rp)\d+(?:[.,]\d+)*")
YEARS = range(2000, 2101)

# The latest completed review of each company
LATEST_SQL = """
select distinct on (i.ticker) i.review_id, i.ticker, i.modules, i.completed_at, i.report, i.web_research,
       i.document_analysis, i.ai_risk_level, i.ai_recommendation, i.gold_snapshot,
       coalesce(p.long_name, w.company_name) as company_name, p.sector
from review.items i
join ops.watchlist w on w.ticker = i.ticker
left join silver.company_profiles p on p.ticker = i.ticker
where i.status = 'completed' and (%(tickers)s::text[] is null or i.ticker = any(%(tickers)s))
order by i.ticker, i.completed_at desc
"""


# ---------------------------------------------------------------------------
# Neutrality checks (pure)
# ---------------------------------------------------------------------------
def _numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in NUMBER.findall(text)}


def validate_narrative(out: ComparisonNarrativeOut, sheet: dict[str, Any]) -> list[str]:
    """Reasons to reject the narrative; an empty list means it may be stored."""
    errors: list[str] = []
    facts = {f["id"]: f for f in sheet["facts"]}
    expected = sorted(c["ticker"] for c in sheet["companies"])
    if sorted(c.ticker for c in out.companies) != expected:
        errors.append(f"companies must list {', '.join(expected)}, each exactly once")

    def check(where: str, claim: Claim, owner: Optional[str] = None) -> None:
        unknown = [i for i in claim.fact_ids if i not in facts]
        if unknown:
            errors.append(f"{where}: unknown fact id {', '.join(unknown)}")
        cited = [facts[i] for i in claim.fact_ids if i in facts]
        if owner and any(f["ticker"] != owner for f in cited):
            errors.append(f"{where}: a strength or weakness of {owner} cites another company's fact")
        allowed = set().union(*(_numbers(f"{f['label']} {f['value']}") for f in cited)) if cited else set()
        invented = sorted(n for n in _numbers(claim.text) - allowed if not (n.isdigit() and int(n) in YEARS))
        if invented:
            errors.append(f"{where}: number {', '.join(invented)} is not in the cited facts")
        ranking = RANKING.search(claim.text)
        if ranking:
            errors.append(f"{where}: ranking or recommendation wording '{ranking.group(0)}' is not allowed")

    for company in out.companies:
        for name, claims, owner in (("strengths", company.strengths, company.ticker),
                                    ("weaknesses", company.weaknesses, company.ticker),
                                    ("tradeoff", [company.tradeoff], None), ("need_fit", company.need_fit, None)):
            for position, claim in enumerate(claims):
                check(f"{company.ticker}.{name}[{position}]", claim, owner)
        weak = {i for claim in company.weaknesses for i in claim.fact_ids}
        for fact in sheet["facts"]:
            if fact["ticker"] == company.ticker and fact["critical"] and fact["id"] not in weak:
                errors.append(f"{company.ticker}: critical fact {fact['id']} ({fact['label']}: {fact['value']}) "
                              "must be cited by one of its weaknesses")
    for position, claim in enumerate(out.key_differences):
        check(f"key_differences[{position}]", claim)
    return errors


# ---------------------------------------------------------------------------
# Database and n8n
# ---------------------------------------------------------------------------
def _latest(conn, tickers: Optional[list[str]] = None) -> list[dict[str, Any]]:
    return conn.execute(LATEST_SQL, {"tickers": tickers}).fetchall()


def candidates() -> list[dict[str, Any]]:
    with db.connection() as conn:
        return [{"ticker": r["ticker"], "company_name": r["company_name"], "sector": r["sector"],
                 "review_id": r["review_id"], "reviewed_at": r["completed_at"], "modules": r["modules"],
                 "risk_level": r["ai_risk_level"]} for r in _latest(conn)]


def create(body: ComparisonIn) -> dict[str, Any]:
    tickers = sorted({watchlist.normalize_symbol(t) for t in body.tickers})
    if len(tickers) != len(body.tickers):
        raise Invalid([{"loc": ["body", "tickers"], "msg": "a ticker is listed twice", "type": "value_error"}])
    with db.transaction() as conn:
        items = _latest(conn, tickers)
        missing = [t for t in tickers if t not in {i["ticker"] for i in items}]
        if missing:
            raise Invalid([{"loc": ["body", "tickers"], "msg": f"{t} has no completed review", "type": "value_error"}
                           for t in missing])
        comparison_id = conn.execute(
            """insert into review.comparisons (business_need, tickers, facts) values (%s, %s, %s)
               returning comparison_id""",
            (body.business_need, tickers, Jsonb(build_facts(items)))).fetchone()["comparison_id"]
    warning = _call_workflow(comparison_id)
    if warning:   # the facts stay readable; only the narrative is marked as not written
        with db.transaction() as conn:
            conn.execute("""update review.comparisons set status = 'failed', error_message = %s
                            where comparison_id = %s and status = 'queued'""", (warning, comparison_id))
    return jsonable({"comparison_id": comparison_id, "dispatched": warning is None, "warning": warning})


def _call_workflow(comparison_id: UUID) -> Optional[str]:
    if not config.N8N_COMPARISON_WEBHOOK_URL:
        return "N8N_COMPARISON_WEBHOOK_URL is not configured"
    try:
        httpx.post(config.N8N_COMPARISON_WEBHOOK_URL, json={"comparison_id": str(comparison_id)},
                   headers=security.outbound_headers(), timeout=config.N8N_WEBHOOK_TIMEOUT).raise_for_status()
    except httpx.HTTPError as exc:
        return f"n8n webhook call failed: {type(exc).__name__}: {exc}"
    return None


def _row(conn, comparison_id: UUID, for_update: bool = False) -> dict[str, Any]:
    row = conn.execute("select * from review.comparisons where comparison_id = %s"
                       + (" for update" if for_update else ""), (comparison_id,)).fetchone()
    if row is None:
        raise NotFound(f"Comparison {comparison_id} not found")
    return row


def get(comparison_id: UUID) -> dict[str, Any]:
    with db.connection() as conn:
        return _row(conn, comparison_id)


def store_narrative(comparison_id: UUID, out: ComparisonNarrativeOut) -> dict[str, Any]:
    with db.transaction() as conn:
        row = _row(conn, comparison_id, for_update=True)
        if row["status"] != "queued":
            raise Conflict(f"Comparison is already {row['status']}")
        errors = validate_narrative(out, row["facts"])
        if errors:
            raise Invalid([{"loc": ["body"], "msg": e, "type": "value_error"} for e in errors])
        narrative = out.model_dump(mode="json", exclude={"llm_usage"})
        narrative["companies"].sort(key=lambda c: c["ticker"])   # never in an order the model chose
        usage = [usage_entry(u.step, u.provider, u.model, u.input_tokens, u.output_tokens)
                 for u in out.llm_usage or []]
        conn.execute("""update review.comparisons set narrative = %s, status = 'completed', error_message = null,
                            llm_usage = %s where comparison_id = %s""",
                     (Jsonb(narrative), Jsonb(merge_usage(row["llm_usage"], usage)), comparison_id))
    return {"comparison_id": str(comparison_id), "status": "completed"}


def store_failure(comparison_id: UUID, body: FailureIn) -> dict[str, Any]:
    with db.transaction() as conn:
        row = _row(conn, comparison_id, for_update=True)
        if row["status"] == "completed":
            raise Conflict("Comparison is already completed")
        usage = [usage_entry(u.step, u.provider, u.model, u.input_tokens, u.output_tokens)
                 for u in body.llm_usage or []]
        conn.execute("""update review.comparisons set status = 'failed', error_message = %s, llm_usage = %s
                        where comparison_id = %s""",
                     (body.error_message, Jsonb(merge_usage(row["llm_usage"], usage)), comparison_id))
    return {"comparison_id": str(comparison_id), "status": "failed"}
