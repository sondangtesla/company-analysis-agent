"""Pillar 3 (news scanner) + LangChain tool-calling reasoning agent.

Two-phase design:
  Phase 1 - evidence collection: a tool-calling loop (ChatOpenAI.bind_tools) where the model
            queries the official report (RAG) and recent news.
  Phase 2 - structured verdict: the same conversation is sent to
            `llm.with_structured_output(AgentAssessment)` so the final answer is a validated
            Pydantic object. Pillar 1 numbers are injected by Python, never written by the LLM.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional
from urllib.parse import urlparse

import yfinance as yf
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from pydantic import ValidationError

import config
import ingestion
from schemas import AgentAssessment, DueDiligenceReport, EvaluateRequest

logger = logging.getLogger(__name__)

MAX_TOOL_OUTPUT_CHARS = 14000
MAX_CONTEXT_CHARS_PER_HIT = 1800
STRUCTURED_OUTPUT_ATTEMPTS = 3

SectionName = Literal[
    "Business", "Risk Factors", "Cybersecurity", "Properties", "Legal Proceedings", "MD&A",
    "Market Risk", "Financial Statements", "Controls and Procedures", "Other",
]


class AgentError(Exception):
    """Raised when the agent cannot produce a valid report."""


# ---------------------------------------------------------------------------
# Pillar 3 - news collection
# ---------------------------------------------------------------------------
_RISK_KEYWORDS: dict[str, list[str]] = {
    "LEGAL": ["lawsuit", "lawsuits", "sued", "sues", "litigation", "class action", "settlement", "court",
              "verdict", "antitrust", "injunction"],
    "REGULATORY": ["investigation", "probe", "sec", "doj", "ftc", "regulator", "regulators", "fine", "fined",
                   "penalty", "subpoena", "sanction", "sanctions"],
    "GOVERNANCE": ["fraud", "scandal", "accounting", "restatement", "whistleblower", "bribery", "misconduct",
                   "short seller", "embezzlement"],
    "LEADERSHIP": ["ceo", "cfo", "resigns", "resign", "resignation", "steps down", "step down", "departure",
                   "ousted", "fired", "succession"],
    "OPERATIONAL": ["recall", "outage", "strike", "breach", "cyberattack", "hack", "hacked", "disruption",
                    "shutdown", "shortage", "fire", "explosion", "ransomware"],
    "FINANCIAL": ["downgrade", "downgraded", "default", "bankruptcy", "layoffs", "layoff", "restructuring",
                  "profit warning", "guidance cut", "impairment", "writedown"],
}
_RISK_REGEX = {
    tag: re.compile(r"\b(" + "|".join(re.escape(k) for k in words) + r")\b", re.IGNORECASE)
    for tag, words in _RISK_KEYWORDS.items()
}


def _risk_tags(text: str) -> list[str]:
    return [tag for tag, pattern in _RISK_REGEX.items() if pattern.search(text or "")]


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.removeprefix("www.")
    except Exception:
        return ""


def _parse_date(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    text = str(value).strip()
    for parser in (
        lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")),
        lambda s: datetime.strptime(s, "%a, %d %b %Y %H:%M:%S %Z"),
    ):
        try:
            parsed = parser(text)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
    return None


def _tavily_news(company_name: str, ticker: str) -> list[dict[str, Any]]:
    from tavily import TavilyClient

    client = TavilyClient(api_key=config.TAVILY_API_KEY)
    queries = [
        f"{company_name} {ticker} lawsuit OR investigation OR scandal OR recall OR layoffs OR CEO resigns",
        f"{company_name} {ticker} company news",
    ]
    articles: list[dict[str, Any]] = []
    seen: set[str] = set()
    for query in queries:
        params = dict(query=query, topic="news", max_results=8, search_depth="basic")
        try:
            response = client.search(**params, days=config.NEWS_LOOKBACK_DAYS)
        except TypeError:  # SDK versions without the `days` argument
            response = client.search(**params, time_range="month")
        for item in response.get("results", []):
            url = item.get("url") or ""
            if not url or url in seen:
                continue
            seen.add(url)
            published = _parse_date(item.get("published_date"))
            articles.append({
                "title": item.get("title") or "",
                "source": _domain(url),
                "published_date": published.date().isoformat() if published else "",
                "url": url,
                "snippet": (item.get("content") or "")[:600],
            })
    return articles


def _yfinance_news(ticker: str) -> list[dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=config.NEWS_LOOKBACK_DAYS)
    raw_items = yf.Ticker(ticker).news or []
    articles: list[dict[str, Any]] = []
    for raw in raw_items:
        content = raw.get("content") if isinstance(raw.get("content"), dict) else raw
        provider = content.get("provider")
        source = provider.get("displayName") if isinstance(provider, dict) else raw.get("publisher", "")
        url = (
            (content.get("canonicalUrl") or {}).get("url")
            or (content.get("clickThroughUrl") or {}).get("url")
            or raw.get("link")
            or ""
        )
        published = _parse_date(content.get("pubDate") or content.get("displayTime") or raw.get("providerPublishTime"))
        if published and published < cutoff:
            continue
        articles.append({
            "title": content.get("title") or "",
            "source": source or _domain(url),
            "published_date": published.date().isoformat() if published else "",
            "url": url,
            "snippet": (content.get("summary") or content.get("description") or "")[:600],
        })
    return articles


def collect_news(company_name: str, ticker: str) -> dict[str, Any]:
    provider, articles, notes = "none", [], []
    if config.tavily_configured():
        try:
            articles, provider = _tavily_news(company_name, ticker), "tavily"
        except Exception as exc:
            logger.warning("Tavily search failed, falling back to yfinance news: %s", exc)
            notes.append(f"Tavily failed ({type(exc).__name__}); used yfinance fallback.")
    else:
        notes.append("TAVILY_API_KEY not set; used yfinance news.")

    if not articles:
        try:
            articles, provider = _yfinance_news(ticker), "yfinance"
        except Exception as exc:
            logger.warning("yfinance news failed for %s: %s", ticker, exc)
            notes.append(f"yfinance news failed ({type(exc).__name__}).")

    for article in articles:
        article["risk_tags"] = _risk_tags(f"{article['title']} {article['snippet']}")

    tag_counts: dict[str, int] = {}
    for article in articles:
        for tag in article["risk_tags"]:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1

    return {
        "company_name": company_name,
        "ticker": ticker,
        "provider": provider,
        "lookback_days": config.NEWS_LOOKBACK_DAYS,
        "article_count": len(articles),
        "risk_tag_counts": tag_counts,
        "articles": articles,
        "notes": notes or (["No recent news found."] if not articles else []),
    }


# ---------------------------------------------------------------------------
# LangChain tools
# ---------------------------------------------------------------------------
def _truncate(text: str, limit: int = MAX_TOOL_OUTPUT_CHARS) -> str:
    return text if len(text) <= limit else text[:limit] + "\n...[truncated]"


@tool
def search_financial_report(ticker: str, query: str, section: Optional[SectionName] = None) -> str:
    """Search the company's official annual/quarterly report (10-K / 10-Q) stored in the vector database.

    Use focused natural-language queries to find management explanations (MD&A) and disclosed risks
    (Risk Factors, Legal Proceedings) that explain or contradict the quantitative findings.
    Optionally restrict to one section such as "Risk Factors", "MD&A" or "Financial Statements".
    Returns passages with their section name and exact page number for citation.
    """
    ticker = ticker.strip().upper()
    try:
        hits = ingestion.search_report(ticker=ticker, query=query, k=5, section=section)
    except Exception as exc:
        logger.exception("search_financial_report failed")
        return json.dumps({"error": f"Report search failed: {type(exc).__name__}: {exc}"})

    if not hits:
        message = (
            f"No indexed report passages for ticker {ticker}"
            + (f" in section '{section}'" if section else "")
            + ". Pillar 2 evidence is unavailable for this query."
        )
        return json.dumps({"ticker": ticker, "query": query, "result_count": 0, "message": message})

    for hit in hits:
        hit["context"] = hit["context"][:MAX_CONTEXT_CHARS_PER_HIT]
        hit.pop("matched_passage", None)
    payload = {"ticker": ticker, "query": query, "section_filter": section, "result_count": len(hits), "results": hits}
    return _truncate(json.dumps(payload, ensure_ascii=False))


@tool
def scan_recent_news(company_name: str, ticker: str) -> str:
    """Scan recent public news (last 30-60 days) about the company for lawsuits, regulatory investigations,
    scandals, leadership changes or operational disruptions not yet reflected in the financial reports.
    Each article is returned with title, source, date, URL, snippet and keyword-based risk tags.
    """
    try:
        result = collect_news(company_name, ticker.strip().upper())
    except Exception as exc:
        logger.exception("scan_recent_news failed")
        return json.dumps({"error": f"News scan failed: {type(exc).__name__}: {exc}"})
    return _truncate(json.dumps(result, ensure_ascii=False))


TOOLS = [search_financial_report, scan_recent_news]
TOOL_MAP = {t.name: t for t in TOOLS}


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------
PURPOSE_GUIDANCE = {
    "Strategic Partnership": (
        "Focus on counterparty continuity and reliability over the partnership term: liquidity to honour "
        "commitments, operational disruptions, supply-chain or service-delivery risk, reputational and "
        "compliance exposure that could damage your brand by association. Moderate leverage is tolerable "
        "when operating cash flow is stable."
    ),
    "Minority Investment": (
        "Focus on value preservation with limited control: profitability and free-cash-flow quality, leverage "
        "and refinancing risk, dilution, governance and accounting red flags, and litigation or regulatory "
        "actions that could impair equity value. Governance and disclosure quality weigh heavily because a "
        "minority investor cannot fix problems from the inside."
    ),
    "Joint Venture": (
        "Apply the highest scrutiny: long-term capital commitment and shared liability. Focus on balance-sheet "
        "capacity to fund capital calls, legal/regulatory exposure that could contaminate the JV, leadership "
        "stability, ethics and cultural risk. Tolerance for any HIGH-severity flag is low."
    ),
}


def _deal_calibration(deal_value: float) -> tuple[str, str]:
    if deal_value < 1_000_000:
        return "small ticket (< $1M)", (
            "Limited financial exposure: moderate, mitigable risks can still lead to PROCEED or "
            "PROCEED_WITH_CONDITIONS, but legal/governance red flags must always be escalated."
        )
    if deal_value < 10_000_000:
        return "mid-size ($1M-$10M)", (
            "Standard scrutiny: every HIGH-severity flag needs an explicit mitigation condition."
        )
    if deal_value < 100_000_000:
        return "large ($10M-$100M)", (
            "Elevated scrutiny: a single unmitigated HIGH-severity finding justifies at least "
            "PROCEED_WITH_CONDITIONS; multiple HIGH findings lean towards DO_NOT_PROCEED."
        )
    return "material / strategic (>= $100M)", (
        "Maximum scrutiny: recommend PROCEED only if all three pillars are clean; otherwise "
        "PROCEED_WITH_CONDITIONS with strong protections or DO_NOT_PROCEED."
    )


def build_system_prompt(request: EvaluateRequest, doc_status: dict[str, Any]) -> str:
    tier, deal_guidance = _deal_calibration(request.deal_value)
    if doc_status.get("indexed"):
        doc_note = (
            f"An official report is indexed for {request.ticker}: '{doc_status.get('file_name')}' "
            f"({doc_status.get('chunk_count')} chunks)."
        )
    else:
        doc_note = (
            f"WARNING: no official report is indexed for {request.ticker}. search_financial_report will return "
            "no results. State explicitly that Pillar 2 evidence is unavailable and treat it as a diligence gap "
            "(e.g. require the counterparty to provide audited financial statements)."
        )

    return f"""You are a senior corporate due-diligence analyst producing an auditable risk assessment for an investment / partnership committee.

ENGAGEMENT
- Counterparty: {request.company_name} ({request.ticker})
- Evaluation purpose: {request.evaluation_purpose}
- Deal value: ${request.deal_value:,.0f} USD -> {tier}

PURPOSE-SPECIFIC LENS
{PURPOSE_GUIDANCE[request.evaluation_purpose]}

DEAL-SIZE CALIBRATION
{deal_guidance}

THREE-PILLAR TRIANGULATION METHOD
1. Pillar 1 - Deterministic financials: provided by the user message as JSON computed in Python. Treat it as ground truth. NEVER recompute, re-round or invent numbers; quote them exactly as given.
2. Pillar 2 - Official report: use `search_financial_report` with focused queries. At minimum: (a) Risk Factors relevant to the company and this deal purpose, (b) MD&A explanation for the weakest Pillar 1 metric or flag, (c) Legal Proceedings / contingencies. {doc_note}
3. Pillar 3 - Recent news: call `scan_recent_news` once to detect lawsuits, investigations, scandals, leadership changes or operational disruptions from the last {config.NEWS_LOOKBACK_DAYS} days.

EVIDENCE RULES
- Every claim must be traceable. Cite report evidence as "(Report p.<page_number>, <section>)" using the exact page_number returned by the tool. Cite news as "(News: <source>, <YYYY-MM-DD>)".
- Never fabricate page numbers, quotes, sources or dates. If a pillar returned nothing, say so: missing evidence is itself a diligence gap.
- Actively look for contradictions between pillars (e.g. healthy ratios but serious litigation in the news, or management optimism contradicted by negative free cash flow).
- Keyword risk_tags on news are hints only; read the title/snippet before treating an article as a risk.

RISK RUBRIC
- HIGH: multiple HIGH-severity financial flags, OR credible evidence of fraud, major litigation/regulatory action, or existential operational disruption.
- MEDIUM: one HIGH-severity flag or several MEDIUM flags, OR material but manageable legal/operational issues.
- LOW: solid financials, no material adverse disclosures beyond boilerplate, no significant negative news.

RECOMMENDATION MAPPING
- PROCEED: risk is LOW and no unresolved material issue.
- PROCEED_WITH_CONDITIONS: material but mitigable risks. Conditions must be specific and each tied to an identified risk (e.g. financial covenants, escrow/holdback, staged funding tied to milestones, indemnities, MAC clause, audit/information rights, board observer seat, KPI-based exit triggers).
- DO_NOT_PROCEED: severe or unmitigable risks, or credible evidence of fraud / existential threat.

When you have enough evidence from both tools, stop calling tools and reply with one short line: EVIDENCE COLLECTION COMPLETE."""


def build_user_prompt(metrics: dict[str, Any], doc_status: dict[str, Any]) -> str:
    return (
        "Run the due-diligence investigation now.\n\n"
        "PILLAR 1 - DETERMINISTIC FINANCIAL METRICS (computed in Python, read-only):\n"
        f"```json\n{json.dumps(metrics, indent=2, default=str)}\n```\n\n"
        "PILLAR 2 - DOCUMENT STATUS:\n"
        f"```json\n{json.dumps(doc_status, indent=2, default=str)}\n```\n\n"
        "Start from the weakest Pillar 1 metrics and flags, query the official report about them, "
        "then scan the recent news."
    )


FINAL_INSTRUCTION = (
    "Evidence collection is finished. Produce the final structured due-diligence assessment now, using ONLY "
    "the evidence in this conversation.\n"
    "- risk_breakdown: 4-8 items, each starting with one tag: [Pillar 1 - Financials], "
    "[Pillar 2 - Official Report], [Pillar 3 - News] or [Triangulation]; include citations "
    "'(Report p.X, Section)' / '(News: Source, YYYY-MM-DD)'. Quote Pillar 1 numbers exactly.\n"
    "- risk_summary_reason: plain-text executive summary under 900 characters (it goes into Notion and Gmail).\n"
    "- recommended_conditions: 3-6 concrete clauses ONLY if recommendation is PROCEED_WITH_CONDITIONS, "
    "otherwise an empty list."
)


# ---------------------------------------------------------------------------
# Agent execution
# ---------------------------------------------------------------------------
def _build_llm() -> ChatOpenAI:
    kwargs: dict[str, Any] = {
        "model": config.OPENAI_MODEL,
        "api_key": config.OPENAI_API_KEY,
        "timeout": config.OPENAI_TIMEOUT,
        "max_retries": 2,
    }
    if config.OPENAI_TEMPERATURE is not None:
        kwargs["temperature"] = config.OPENAI_TEMPERATURE
    return ChatOpenAI(**kwargs)


def _collect_evidence(llm: ChatOpenAI, messages: list[BaseMessage]) -> list[dict[str, Any]]:
    """Phase 1: let the model call tools until it is done or the iteration budget is spent."""
    llm_with_tools = llm.bind_tools(TOOLS)
    tool_log: list[dict[str, Any]] = []

    for step in range(1, config.AGENT_MAX_ITERATIONS + 1):
        response = llm_with_tools.invoke(messages)
        messages.append(response)
        if not response.tool_calls:
            logger.info("Agent finished evidence collection after %d step(s)", step)
            break
        for call in response.tool_calls:
            name, args = call["name"], call.get("args") or {}
            logger.info("Agent step %d -> %s(%s)", step, name, json.dumps(args, ensure_ascii=False))
            selected = TOOL_MAP.get(name)
            if selected is None:
                output = json.dumps({"error": f"Unknown tool '{name}'"})
            else:
                try:
                    output = selected.invoke(args)
                except Exception as exc:
                    logger.exception("Tool %s raised", name)
                    output = json.dumps({"error": f"{type(exc).__name__}: {exc}"})
            tool_log.append({"tool": name, "args": args})
            messages.append(ToolMessage(content=str(output), tool_call_id=call["id"]))
    else:
        logger.warning("Agent hit AGENT_MAX_ITERATIONS=%d", config.AGENT_MAX_ITERATIONS)

    return tool_log


def _ensure_triangulation(
    request: EvaluateRequest, doc_status: dict[str, Any], tool_log: list[dict[str, Any]], messages: list[BaseMessage]
) -> None:
    """Guarantee all three pillars are represented even if the model skipped a tool."""
    used = {entry["tool"] for entry in tool_log}
    supplemental: list[str] = []

    if "scan_recent_news" not in used:
        args = {"company_name": request.company_name, "ticker": request.ticker}
        supplemental.append("scan_recent_news result:\n" + scan_recent_news.invoke(args))
        tool_log.append({"tool": "scan_recent_news", "args": args, "auto": True})

    if doc_status.get("indexed") and "search_financial_report" not in used:
        for query, section in (
            (f"principal risks relevant to a {request.evaluation_purpose.lower()}", "Risk Factors"),
            ("management explanation of results, liquidity and cash flow", "MD&A"),
        ):
            args = {"ticker": request.ticker, "query": query, "section": section}
            supplemental.append(f"search_financial_report ({section}) result:\n" + search_financial_report.invoke(args))
            tool_log.append({"tool": "search_financial_report", "args": args, "auto": True})

    if supplemental:
        logger.info("Auto-collected %d supplemental evidence block(s)", len(supplemental))
        messages.append(HumanMessage(
            "Additional evidence collected automatically to complete the triangulation:\n\n" + "\n\n".join(supplemental)
        ))


def _structured_verdict(llm: ChatOpenAI, messages: list[BaseMessage]) -> AgentAssessment:
    """Phase 2: force a schema-valid answer, feeding validation errors back on failure."""
    structured_llm = llm.with_structured_output(AgentAssessment, method="function_calling")
    conversation = messages + [HumanMessage(FINAL_INSTRUCTION)]
    last_error: Optional[Exception] = None

    for attempt in range(1, STRUCTURED_OUTPUT_ATTEMPTS + 1):
        try:
            result = structured_llm.invoke(conversation)
            if isinstance(result, AgentAssessment):
                return result
            last_error = AgentError(f"Unexpected structured output type: {type(result).__name__}")
        except (ValidationError, OutputParserException, ValueError) as exc:
            last_error = exc
        logger.warning("Structured output attempt %d failed: %s", attempt, last_error)
        conversation = conversation + [HumanMessage(
            f"Your previous answer failed validation: {last_error}. Fix the problem and answer again."
        )]

    raise AgentError(f"Agent could not produce a valid report after {STRUCTURED_OUTPUT_ATTEMPTS} attempts: {last_error}")


def run_due_diligence(request: EvaluateRequest, metrics: dict[str, Any]) -> DueDiligenceReport:
    """Run Pillar 2 + Pillar 3 triangulation on top of Pillar 1 metrics and return a validated report."""
    doc_status = ingestion.document_status(request.ticker)
    llm = _build_llm()
    messages: list[BaseMessage] = [
        SystemMessage(build_system_prompt(request, doc_status)),
        HumanMessage(build_user_prompt(metrics, doc_status)),
    ]

    tool_log = _collect_evidence(llm, messages)
    _ensure_triangulation(request, doc_status, tool_log, messages)
    assessment = _structured_verdict(llm, messages)

    return DueDiligenceReport(
        company_name=request.company_name,
        ticker=request.ticker,
        risk_level=assessment.risk_level,
        risk_summary_reason=assessment.risk_summary_reason,
        financial_metrics=metrics,  # injected verbatim from Python, never from the LLM
        risk_breakdown=assessment.risk_breakdown,
        recommendation=assessment.recommendation,
        recommended_conditions=assessment.recommended_conditions,
        evaluation_purpose=request.evaluation_purpose,
        deal_value=request.deal_value,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        model=config.OPENAI_MODEL,
        tools_used=[
            f"{e['tool']}({', '.join(f'{k}={v}' for k, v in e['args'].items())})" + (" [auto]" if e.get("auto") else "")
            for e in tool_log
        ],
    )
