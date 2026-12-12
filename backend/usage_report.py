"""Cost and duration per module, for the evaluation (roadmap part 5). Read-only.

    python -m usage_report             # cost from llm_usage, duration from the n8n execution history
    python -m usage_report --no-n8n    # cost only

Cost: the token counts stored in `review.items.llm_usage`, priced with the `*_PRICE_*` values in `.env` as they
are now (the cost stored with each call was priced when the call was made, so it is not used). Set the prices
first; a missing price shows as n/a.
Duration: the run time of the module workflows (C1, C2, C3, WF-E) taken from the n8n execution history, because
the database keeps no per-module timestamps. n8n prunes old executions, so the count of runs is printed.
Not measured: the OpenAI agents (C1, C3, WF-E) do not expose token counts in n8n, so their cost is not recorded.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

C2 = "C2 Document analysis"
REUSED_LABEL = "C2 Document analysis (reused result)"
# Workflow name -> what it covers; the order is the order of the report.
MODULE_WORKFLOWS = {
    "C1 Web research": "L2 web research",
    C2: "L3 document analysis (Gemini called)",
    REUSED_LABEL: "L3 when the stored result of the same PDF is reused",
    "C3 Synthesis": "final verdict",
    "WF-E Comparison": "company comparison narrative",
}
STEP_MODULE = {"page_selection": "L3", "document_analysis": "L3", "web_research": "L2",
               "embedding": "L2/L3 insights", "synthesis": "synthesis"}
# n8n calls every C2 run that reaches a Return node a success, so the last node tells what happened.
STORED_LAST_NODE, REUSED_LAST_NODE, FAILED_LAST_NODE = "Return stored", "Return reused", "Return failed"


@dataclass
class UsageLine:
    step: str
    provider: str
    model: Optional[str]
    calls: int
    reviews: int
    input_tokens: int
    output_tokens: int
    cost_usd: Optional[float]


@dataclass
class DurationRow:
    workflow: str
    runs: int
    failed: int
    median: Optional[float]
    fastest: Optional[float]
    slowest: Optional[float]


def module_of(step: str) -> str:
    return STEP_MODULE.get(step, "other")


def _cost(provider: str, input_tokens: int, output_tokens: int, prices: dict) -> Optional[float]:
    price_in, price_out = prices.get(provider, (None, None))
    if price_in is None or (output_tokens and price_out is None):
        return None
    return round(input_tokens / 1e6 * price_in + output_tokens / 1e6 * (price_out or 0.0), 6)


def summarise_usage(rows: list[dict], prices: dict) -> list[UsageLine]:
    groups: dict[tuple, dict] = defaultdict(lambda: {"calls": 0, "reviews": set(), "in": 0, "out": 0})
    for row in rows:
        for call in (row.get("llm_usage") or {}).get("calls", []):
            group = groups[(call["step"], call["provider"], call.get("model"))]
            group["calls"] += 1
            group["reviews"].add(row["review_id"])
            group["in"] += call["input_tokens"]
            group["out"] += call["output_tokens"]
    return [UsageLine(step, provider, model, g["calls"], len(g["reviews"]), g["in"], g["out"],
                      _cost(provider, g["in"], g["out"], prices))
            for (step, provider, model), g in sorted(groups.items(), key=lambda kv: (module_of(kv[0][0]), kv[0]))]


def reused_count(rows: list[dict]) -> int:
    return sum(1 for r in rows if r["status"] == "completed" and r.get("document_analysis_reused_from"))


def seconds_between(execution: dict) -> Optional[float]:
    if not execution.get("startedAt") or not execution.get("stoppedAt"):
        return None
    started, stopped = (datetime.fromisoformat(execution[k].replace("Z", "+00:00"))
                        for k in ("startedAt", "stoppedAt"))
    return (stopped - started).total_seconds()


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def summarise_durations(runs: list[dict]) -> list[DurationRow]:
    """runs: {workflow, status, last_node, seconds}. Successful runs give the times; others are counted."""
    seconds: dict[str, list[float]] = defaultdict(list)
    failed: dict[str, int] = defaultdict(int)
    for run in runs:
        name = run["workflow"]
        if name not in MODULE_WORKFLOWS:
            continue
        if run["status"] != "success":
            failed[name] += 1
        elif name != C2:
            seconds[name].append(run["seconds"])
        elif run.get("last_node") == STORED_LAST_NODE:
            seconds[C2].append(run["seconds"])
        elif run.get("last_node") == REUSED_LAST_NODE:
            seconds[REUSED_LABEL].append(run["seconds"])
        elif run.get("last_node") == FAILED_LAST_NODE:
            failed[C2] += 1
        # other C2 endings (awaiting approval, no report) are not document analyses: not timed
    rows = []
    for name in MODULE_WORKFLOWS:
        if name not in seconds and name not in failed:
            continue
        values = seconds.get(name, [])
        rows.append(DurationRow(name, len(values), failed.get(name, 0),
                                _median(values) if values else None,
                                min(values) if values else None, max(values) if values else None))
    return rows


def _usd(value: Optional[float]) -> str:
    return "n/a (price not set)" if value is None else f"{value:.4f}"


def _clock(value: Optional[float]) -> str:
    if value is None:
        return "-"
    minutes, seconds = divmod(round(value), 60)
    return f"{minutes}m{seconds:02d}s"


def render(usage: list[UsageLine], durations: list[DurationRow], prices: dict, reused: int, reviews: int) -> str:
    out = ["# Cost and duration per module", ""]
    out += ["## Cost (token counts in llm_usage, priced with the current `.env` prices)", ""]
    if usage:
        out += ["| Module | Step | Model | Calls | Reviews | Input tokens | Output tokens | Cost (USD) |",
                "|---|---|---|---|---|---|---|---|"]
        for u in usage:
            out.append(f"| {module_of(u.step)} | {u.step} | {u.model or 'unknown'} | {u.calls} | {u.reviews} | "
                       f"{u.input_tokens:,} | {u.output_tokens:,} | {_usd(u.cost_usd)} |")
        known = [u.cost_usd for u in usage]
        total = "n/a" if any(c is None for c in known) else f"{sum(known):.4f}"
        per_gemini = [u for u in usage if u.provider == "gemini" and u.step == "document_analysis"
                      and u.cost_usd is not None and u.reviews]
        out += ["", f"Total over the listed calls: {total} USD, from {reviews} reviews with recorded usage."]
        for u in per_gemini:
            out.append(f"- {u.model}: {u.cost_usd / u.reviews:.4f} USD per review with a document analysis.")
    else:
        out.append("No data: no review has recorded usage.")
    out += ["", f"{reused} reviews reused a stored L3 result and made no Gemini call.", "",
            "**OpenAI agents (C1 web research, C3 synthesis, WF-E): token counts are not recorded.** n8n does not "
            "expose them for the AI Agent node (D3.32), so their cost is not in the table. The real figures are on "
            "the OpenAI Usage page, per day and model.", ""]
    out += ["## Duration (n8n execution history of each module workflow)", ""]
    if durations:
        out += ["| Workflow | Covers | Successful runs | Failed runs | Median | Fastest | Slowest |",
                "|---|---|---|---|---|---|---|"]
        for d in durations:
            out.append(f"| {d.workflow} | {MODULE_WORKFLOWS[d.workflow]} | {d.runs} | {d.failed} | "
                       f"{_clock(d.median)} | {_clock(d.fastest)} | {_clock(d.slowest)} |")
        out += ["", "The run time includes waiting for the model and retries. Failed runs are runs n8n marked as an error plus "
                "C2 runs that ended with a failed analysis; C2 runs that stopped to ask for approval or found no report "
                "are not timed. L1 is Python and has no workflow."]
    else:
        out.append("No data: the n8n history was not read or holds no run of these workflows.")
    return "\n".join(out) + "\n"


def prices_from_config() -> dict:
    import config
    return {"openai": (config.LLM_PRICE_INPUT_PER_1M, config.LLM_PRICE_OUTPUT_PER_1M),
            "gemini": (config.GEMINI_PRICE_INPUT_PER_1M, config.GEMINI_PRICE_OUTPUT_PER_1M),
            "embedding": (config.EMBEDDING_PRICE_PER_1M, 0.0)}


def fetch_runs() -> list[dict]:
    """Runs of the module workflows from the n8n API (read only). Needs N8N_API_KEY."""
    import httpx

    import config
    if not config.N8N_API_KEY:
        raise SystemExit("N8N_API_KEY is not configured; use --no-n8n for the cost only")
    base = config.N8N_API_BASE_URL.rstrip("/")
    runs = []
    with httpx.Client(base_url=base, headers={"X-N8N-API-KEY": config.N8N_API_KEY}, timeout=60) as client:
        workflows = {w["name"]: w["id"] for w in client.get("/workflows", params={"limit": 250}).json()["data"]}
        for name, workflow_id in workflows.items():
            if name not in MODULE_WORKFLOWS:
                continue
            cursor = None
            while True:
                params: dict[str, Any] = {"workflowId": workflow_id, "limit": 250}
                if cursor:
                    params["cursor"] = cursor
                page = client.get("/executions", params=params).json()
                for execution in page["data"]:
                    seconds = seconds_between(execution)
                    if seconds is None:
                        continue                              # still running
                    last_node = None
                    if name == C2 and execution["status"] == "success":
                        detail = client.get(f"/executions/{execution['id']}", params={"includeData": "true"}).json()
                        last_node = ((detail.get("data") or {}).get("resultData") or {}).get("lastNodeExecuted")
                    runs.append({"workflow": name, "status": execution["status"], "last_node": last_node,
                                 "seconds": seconds})
                cursor = page.get("nextCursor")
                if not cursor:
                    break
    return runs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-n8n", action="store_true", help="skip the n8n history (cost only)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    import db
    db.init_pool()
    with db.transaction() as conn:
        rows = conn.execute("""select review_id, status, modules, document_analysis_reused_from, llm_usage
                               from review.items order by created_at""").fetchall()
    prices = prices_from_config()
    usage = summarise_usage(rows, prices)
    reviews = sum(1 for r in rows if (r["llm_usage"] or {}).get("calls"))
    durations = [] if args.no_n8n else summarise_durations(fetch_runs())
    print(render(usage, durations, prices, reused_count(rows), reviews))
    return 0


if __name__ == "__main__":
    sys.exit(main())
