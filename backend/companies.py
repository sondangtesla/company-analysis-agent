"""GET /companies/{ticker}: everything the dashboard company page needs from Workflow 1."""
from __future__ import annotations

from typing import Any, Optional

import config
import db
import relationship


def company_detail(ticker: str) -> Optional[dict[str, Any]]:
    with db.connection() as conn:
        entry = conn.execute("select * from ops.watchlist where ticker = %s", (ticker,)).fetchone()
        if entry is None:
            return None
        profile = conn.execute("select * from silver.company_profiles where ticker = %s", (ticker,)).fetchone()
        ratios = conn.execute(
            """select frequency, period_end, current_ratio, debt_to_equity, operating_margin, free_cash_flow,
                      fcf_margin, roe, revenue_growth, inputs, flags, risk_signal, calc_version, computed_at
               from gold.financial_ratios where ticker = %s order by frequency, period_end desc""",
            (ticker,),
        ).fetchall()
        market = conn.execute(
            """select * from gold.market_signals where ticker = %s order by as_of_date desc limit 1""", (ticker,)
        ).fetchone()
        price_history = conn.execute(
            """select p.trade_date, p.close, p.adj_close, b.close as benchmark_close, b.adj_close as benchmark_adj_close
               from silver.price_history p
               left join silver.price_history b on b.ticker = %s and b.trade_date = p.trade_date
               where p.ticker = %s order by p.trade_date""",
            (config.MARKET_BENCHMARK, ticker),
        ).fetchall()
        scores = conn.execute(
            """select as_of_date, profile, price_score, risk_score, profitability_score, leverage_score,
                      cash_flow_score, total_score, band, data_coverage, reliable, inputs, calc_version
               from gold.quant_scores where ticker = %s order by as_of_date desc""",
            (ticker,),
        ).fetchall()
        events = conn.execute(
            """select id, run_id, detected_at, event_type, severity, previous, current, status, review_id
               from gold.risk_change_events where ticker = %s order by detected_at desc""",
            (ticker,),
        ).fetchall()
        issues = conn.execute(
            """select id, source, source_fetch_id, check_name, severity, detail, created_at
               from silver.data_quality_issues where ticker = %s order by created_at desc limit 200""",
            (ticker,),
        ).fetchall()
        assessments = relationship.history(conn, ticker)
        reviews = conn.execute(
            """select i.review_id, i.batch_id, i.created_at, i.review_type, i.modules, i.trigger_reason, i.status,
                      i.ai_risk_level, i.ai_recommendation, i.final_decision, i.decided_at
               from review.items i where i.ticker = %s order by i.created_at desc""",
            (ticker,),
        ).fetchall()
        suggestion = conn.execute(
            "select suggested_modules, trigger_reason, events from gold.v_review_suggestions where ticker = %s",
            (ticker,),
        ).fetchone()

    return {
        "ticker": ticker,
        "watchlist": entry,
        "profile": profile,
        "ratios": {
            "annual": [r for r in ratios if r["frequency"] == "annual"],
            "quarterly": [r for r in ratios if r["frequency"] == "quarterly"],
        },
        "market_signals": market,
        "benchmark": config.MARKET_BENCHMARK,
        "price_history": price_history,
        "scores": scores,
        "latest_score": scores[0] if scores else None,
        "events": events,
        "data_quality_issues": issues,
        "suggestion": suggestion,
        "relationship_assessments": assessments,
        "reviews": reviews,
    }
