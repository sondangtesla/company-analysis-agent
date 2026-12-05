# Initial Architecture Decisions

**Status:** LOCKED, 2026-11-27
**Scope:** Counterparty Risk Monitoring & Due Diligence Agent (portfolio capstone, demo on 2026-12-16)
**Supersedes:** the original single-company due-diligence design (Tally form → one-off evaluation → Notion)

Any change to a locked decision must be recorded as a new dated entry at the end of this file, with the reason for the change.

---

## 1. Roles

| Role | Responsibility |
|---|---|
| **Analyst** | Monitors the dashboard, chooses which tickers to review and at which analysis level, and starts the review (human-in-the-loop #1) |
| **Decision maker** | Receives one digest email per review batch and records the final decisions (human-in-the-loop #2) |

In the portfolio demo both roles are played by the same person. The architecture keeps them separate because in a real organisation they are two different people.

## 2. Components

| Component | Decision |
|---|---|
| Data store | **Neon Postgres + pgvector** as the single store. Schemas: `ops`, `bronze`, `silver`, `gold`, `rag`, `review` |
| Backend | **FastAPI + Python**: pipeline, calculations, change detection, ingestion, agent, REST API |
| Reasoning | **LangChain agent (OpenAI)** with strict Pydantic output. Numbers are injected by Python, never produced by the LLM |
| Analyst dashboard | **Next.js** |
| Orchestration | **n8n** (Docker): daily schedule, Google Sheets intake, Google Drive download, digest email, decision form, error alerts |
| Intake | **Google Sheets** is the only intake channel, for one ticker or many |
| Report storage | **Google Drive**, referenced per ticker by a `report_location` column |
| Email | **Gmail**: one digest email per batch to the decision maker (`DIGEST_RECIPIENT`) only |
| Market coverage | **US equities** for the MVP |
| Language | All repository content in **English** |

Guiding principle: **numbers and triggers are computed in Python; the LLM only reasons, explains and recommends.**

## 3. Workflow 1: Data Pipeline (automatic)

- **Intake sheet columns (user):** `ticker`, `company_name`, `relationship_status` (`candidate` | `active_partner`), `evaluation_purpose`, `deal_value`, `report_location` (Drive file or folder link; the newest PDF in a folder is used; optional), `analysis_level` (optional override: `L1` | `L2` | `L3`).
- **Intake sheet columns (written back by n8n):** `intake_status` (`added` | `updated` | `invalid_ticker` | `error`), `intake_message`, `processed_at`.
- The 50 seed partners are loaded from the same sheet. Postgres `ops.watchlist` is the source of truth; the sheet is only the input surface.
- **Schedule:** n8n triggers the pipeline **once a day at 07:00 Asia/Jakarta** (after the US close), plus on-demand runs.
- **Catch-up:** every run is idempotent and watermark-based, so the next run after any downtime closes the whole gap. Change detection compares with the last evaluated state, not with "yesterday".
- **Prices:** only **completed trading sessions** (closed daily bars) are stored. New tickers backfill **one year** of daily prices. All tickers are fetched in one batched call.
- **Statements:** refreshed when the last successful fetch is older than **24 h**, or with `force_refresh`.
- **Lightweight medallion** (plain Python functions, no extra tooling):
  - **Bronze:** raw payloads, append-only; statements and prices stored separately with **separate payload hashes**.
  - **Silver:** all line items and all periods in long format, NaN dropped, original label + snake_case key, company profile, daily price history, data-quality issues (missing items, partial latest period, CapEx sign, unrecoverable gaps).
  - **Gold:** financial ratios, daily market signals, change events; every row carries `calc_version` so gold can be recomputed without calling the API.
- **Financial flags:** current ratio < 1.0 (MEDIUM); D/E > 2.0 or equity ≤ 0 (HIGH); operating margin < 0 (HIGH) or < 5% (MEDIUM); free cash flow < 0 (HIGH).
- **Market-signal flags** (documented in the README): 30-day return ≤ −20% → `PRICE_SHOCK` (HIGH); 90-day max drawdown ≤ −35% → `DEEP_DRAWDOWN` (MEDIUM); 30-day volatility > 2× its one-year median → `VOLATILITY_SPIKE` (MEDIUM).
- **Change events:** worsening financial risk signal, new HIGH financial flag, new HIGH market flag, newly completed fiscal period.
- **Suggested analysis level** per ticker (shown on the dashboard): quarterly review without change → **L1**; open change event → **L2**; new candidate or HIGH-severity event → **L3**. A sheet `analysis_level` value overrides the suggestion. The suggestion never starts a review by itself.

## 4. Workflow 2: Risk Review (analyst-triggered)

- The analyst selects tickers and levels on the dashboard and starts a review. All selected tickers form **one batch**.
- **Analysis levels:**

| Level | Evidence | Agent tools |
|---|---|---|
| **L1** | Quantitative analysis computed by Python (gold ratios + market signals) | None: the LLM reads the numbers and writes headline, summary and recommendation |
| **L2** | L1 + news from the last 30–60 days + event study | `search_evidence` (news) |
| **L3** | L2 + official financial report (PDF RAG) | `search_evidence` (news + report) |

- **Event study (Python):** for every article, the stock return from t−1 to t+1 and from t−1 to t+5 around its publication date is computed and attached before the agent sees it.
- **Required prompt instructions:**
  - **L2:** assess the correlation between price moves and news (negative news followed by a price drop; a price drop without explaining news; major news without a price reaction).
  - **L3:** additionally (a) does the report already disclose the risks visible in news or prices, (b) does management's narrative contradict the numbers, (c) **does the report reveal new insights that neither the quantitative analysis nor the news analysis showed?**
- No sentiment scoring: news is used purely as retrievable evidence.
- **Recommendations:** candidates → `PROCEED` | `PROCEED_WITH_CONDITIONS` | `DO_NOT_PROCEED`; partners → `CONTINUE` | `CONTINUE_WITH_CONDITIONS` | `TERMINATE`.
- **Flow:** analyst starts batch → (L3) n8n downloads the PDF from `report_location` and calls `/ingest` → agent → **one digest email** to the decision maker → **n8n decision form** (dropdown per ticker pre-filled with the AI recommendation, plus "approve all as recommended") → decisions stored in Postgres → watchlist status updated → decisions **shown on the dashboard**.
- **No result-notification emails.** The `owner_email` column is removed.
- `terminated` tickers stop being monitored and reviewed; their history is kept.

## 5. News Storage and Ticker Mapping

- `rag.news_articles`: one row per unique URL.
- `rag.news_article_tickers`: **many-to-many** mapping (`article_id`, `ticker`, `relevance`). One article can concern several companies; re-finding a URL for another ticker only adds a mapping row.
- `rag.news_event_returns`: event-study results per (article, ticker).
- `rag.chunks`: `source_type` (`report` | `news`) and `source_id`. News chunks are embedded once and filtered per ticker through a join with the mapping table.
- `review.evidence`: which articles and chunks each review used, for auditability.
- News lives in `rag` (not `review`) so later reviews within the time window can reuse it.

## 6. Analyst Dashboard (Next.js), four pages

1. **Watchlist:** status, latest signals, open events, suggested level, last decision; select tickers + level → **Run review**.
2. **Ticker detail:** price chart, ratio trends, flags, data-quality issues, indexed documents, review history.
3. **Review batches:** batch status and per-ticker results.
4. **Report:** full evidence with citations, event-study results, recommendation, and final decision. The digest email links here.

Implementation guardrails: shadcn/ui components, API types generated from the FastAPI OpenAPI schema, no more than the four pages above for the MVP.

## 7. Scope

- **MVP (before 2026-12-16):** everything above, plus a seed list of 50 US tickers (proposed list, reviewed and decided by the author).
- **After the core works:** quarterly review schedule (`trigger_reason` already modelled), IDX equities.
- **Demo setup:** everything runs locally: Next.js :3000, FastAPI :8000, n8n :5678. `DIGEST_RECIPIENT` is the author's email, and links in the email use `localhost`.

## 8. Rejected Alternatives

| Alternative | Reason for rejection |
|---|---|
| Local ChromaDB | No transactions for document versioning, unsafe for multiple processes, and keeps data in a second store. Postgres + pgvector holds everything and allows SQL joins (e.g. news-to-ticker mapping) |
| Full medallion tooling (Spark / dbt / separate orchestrator) | Over-engineered for ~50 tickers. Plain Python functions over three Postgres schemas give the same lineage and recompute benefits |
| Running the agent on every ticker every day | ~1,500 LLM calls per month while statements change quarterly. Deterministic change detection plus analyst selection is cheaper and auditable |
| Hourly pipeline trigger | Rejected by the author in favour of one daily run plus on-demand runs; catch-up logic makes missed schedules harmless |
| Windows Task Scheduler / scheduler inside FastAPI | n8n is already the orchestrator; a scheduler inside uvicorn can run twice with `--reload` |
| Tally / Google Form intake | One spreadsheet handles both one ticker and bulk intake with a single code path |
| Notion governance dashboard | Postgres is the system of record and the Next.js dashboard shows decisions |
| Per-article sentiment scoring (LLM or FinBERT) | News is more useful as retrievable evidence, and price reaction is measured deterministically by the event study |
| Streamlit or FastAPI + HTML dashboard | The author chose Next.js for presentation quality, accepting the extra build time |
| Automatic review after every pipeline run | The analyst decides which tickers and levels to review (human-in-the-loop) |
| Result-notification emails to ticker owners | Decisions are visible on the dashboard; `owner_email` removed |

## 9. Change Log

- 2026-11-27: initial architecture locked.
- 2026-11-27: approved additions (no locked decision changed):
  1. `trigger_reason` gains the value **`analyst_manual`**, for reviews the analyst starts on a ticker that has no automatic trigger. Full set: `new_candidate` | `change_detected` | `quarterly` | `analyst_manual`.
  2. Every review item stores **`llm_usage`** (tokens and cost), so cost per review can be reported and presented.
  3. The suggested analysis level is a **SQL view (`gold.v_review_suggestions`)**, not a table, so it always reflects the latest gold data and change events.
- 2026-11-27: review orchestration path decided (no locked decision changed). The dashboard talks **only to FastAPI**. `POST /reviews` creates the batch, then FastAPI calls an n8n webhook (`N8N_REVIEW_WEBHOOK_URL`). n8n downloads the PDFs for L3 items from Google Drive, calls `POST /ingest`, starts the review run, sends the digest email and handles the decision form. Python never needs Google credentials.
- 2026-11-27: **n8n-first principle and the review agent move to n8n** (changes locked decisions in §2 and §4):
  1. **Principle:** n8n first. Native n8n nodes for fixed steps (Sheets, Drive, Gmail, Tavily, schedules), because they are faster and deterministic. MCP only where an LLM chooses tools, i.e. inside the AI agent. Python only for what n8n cannot do or does poorly: yfinance pipeline + medallion, PDF parsing + RAG, news processing, validation, REST API; plus the Next.js dashboard.
  2. **Review agent:** runs in **n8n (AI Agent node)**, replacing the Python LangChain agent. The L1/L2/L3 prompts live in the n8n workflow.
  3. **MCP server in Python:** exposes deterministic tools to the n8n agent through the MCP Client Tool (e.g. gold snapshot, evidence search, event-study returns). Tool calls carry the `review_id`, so Python records the evidence used. New library approved: `mcp` (official Python SDK).
  4. **Validation stays in Python:** n8n submits the agent output to a FastAPI endpoint that validates it with Pydantic; rejected output is retried by n8n (max 3 attempts).
  5. **News fetching:** n8n calls Tavily (native/community node) and sends the results to a FastAPI endpoint; Python stores, de-duplicates, maps to tickers, chunks, embeds and computes the event study.
  6. **LangChain** stays in Python for embeddings and text splitting.
  7. **Ownership:** the author builds every n8n workflow; step-by-step node guides and prompt texts are provided, and exported workflow JSON (`n8n/workflows/`) is reviewed afterwards.
  8. **Open item:** whether token usage and cost (`llm_usage`) can be captured from the n8n AI Agent is verified during the agent phase.
  9. Rejected alternative added: *keeping the review agent in Python LangChain* (stronger unit testing and exact token accounting, but against the n8n-first principle and without MCP).
- 2026-11-27: the build specification `prompt.md` was renamed to **`SPEC.md`** (its role is a specification, not a prompt).
- 2026-12-02: **review modules redesigned after mentor feedback** (changes locked decisions in §4, §5 and §8):
  1. **Checkbox modules instead of strictly nested levels.** The three analyses can be selected independently or together per ticker: **L1 Quantitative** (unchanged: Python gold ratios + market signals), **L2 Web research**, **L3 Document analysis**. Gold numbers are always passed as context, even when L1 is not selected; selecting L1 adds the written quantitative analysis to the report.
  2. **Suggestions become default checkboxes:** quarterly review without change → L1; open change event → L1 + L2; new candidate or HIGH-severity event → L1 + L2 + L3. The sheet override and the "never starts a review by itself" rule stay.
  3. **L2 Web research:** an n8n AI Agent with the Tavily Search tool researches the company using a company-specific prompt and returns **insights** (finding, why it matters for the relationship, source URL), main themes and a one-line overall tone. The tone is a summary only; the insights are the output.
  4. **Event study kept:** the article URLs the agent used are sent to Python, which stores them, maps them to the ticker and computes the t−1→t+1 and t−1→t+5 returns, so the model's insights are cross-checked against price reactions.
  5. **L3 Document analysis:** the official report PDF is analysed by the **Gemini API** (the PDF is passed to the model directly). The prompt keeps questions (a), (b) and (c). Page citations are requested but cannot be verified like our own RAG; this is recorded as a known weakness and checked in the evaluation.
  6. **Gemini Notebook (formerly NotebookLM):** after the analysis, a notebook is created through the official Gemini Notebook API (OAuth, personal Google account, Public Preview) with the report and the insights as sources, and its link is shown on the report page for manual follow-up. Reason: the official API and MCP server can only create and manage notebooks and sources; asking questions of a notebook is on Google's roadmap only (checked 2026-12-02). Unofficial cookie-based libraries are rejected as fragile.
  7. **pgvector now stores insights,** not report or news chunks. Each insight from L2/L3 is embedded and searchable by the agent through a new MCP tool, so later reviews know what earlier reviews found (e.g. whether last quarter's litigation issue was resolved).
  8. **Removed:** the Python PDF RAG pipeline (parsing, chunking and embedding of reports) and vector search over news chunks.
  9. **New external services approved:** Gemini API and Gemini Notebook API.
  10. Rejected alternative revised: *per-article sentiment scoring* is still rejected as a score; the LLM now produces evidence-backed insights, cross-checked by the event study.
- 2026-12-02: **capstone version targets the Indonesian market; mentor plan adopted as input** (changes locked decisions in §2, §3, §4 and §7):
  1. **Goal priority:** first win the bootcamp capstone, whose audience is Indonesian recruiters; a US-market version for Toptal/Turing follows after the bootcamp. The mentor's plan (single-company IDX analysis in three levels) is used as input to enrich this design, not as a replacement.
  2. **Market:** IDX non-bank issuers (`.JK` tickers), IHSG (`^JKSE`) as the benchmark, the IDX trading calendar, amounts in IDR. Banks stay excluded (Finding F1.1). Market-specific settings (ticker suffix, benchmark, calendar, currency, seed file) are configuration, so the US version is mostly a configuration change.
  3. **Seed watchlist:** 10 active partners instead of 50: TLKM, ASII, ICBP, KLBF, ANTM, UNVR, SMGR, AMRT, JSMR, EXCL (all report in IDR). Case studies added as candidates through the sheet during the demo: AKRA (healthy), WIKA (stressed), GOTO (news-heavy). Purposes spread over the three values; deal values between Rp5 billion and Rp500 billion.
  4. **Quantitative score (L1):** transparent rule-based score, no AI. Five aspects scored 0–100: price performance (1/3/12-month returns, absolute and relative to IHSG), risk (volatility, max drawdown), profitability (revenue growth, operating margin, ROE, two consecutive loss years), leverage & liquidity (DER, current ratio), cash flow (operating cash flow, FCF, positive profit with negative operating cash flow). Each metric is interpolated linearly between a "good" (100) and a "bad" (0) anchor; aspect score = mean of its metrics; total = weighted mean with weights per purpose (partner profile for Strategic Partnership and Joint Venture, investment profile for Minority Investment). Missing metrics are excluded and the weights renormalised; data coverage is shown and a score below 60% coverage is marked unreliable. Bands: ≥ 70 healthy, 50–69 needs attention, < 50 weak. Flags remain separate hard red flags. Anchor values and weights are decided at the start of Phase 1. Known weakness: not sector-adjusted.
  5. **Suggestion from the score:** a weak quantitative score makes deeper modules optional in the suggestion (suggestion only, never a gate). Its precedence over the event-based rules is decided in Phase 1.
  6. **L2 additions:** each article the agent uses is checked for relevance (similar company names); evaluation uses about 30 manually labelled articles.
  7. **L3 additions:** the document analysis also checks that report figures match yfinance (revenue, net income, total assets), the auditor's opinion, and going-concern doubts; when information is absent the model must answer "not found".
  8. **Output language:** dashboard text, digest email and AI reports in **Bahasa Indonesia**, switchable by configuration for the US version; code, repository docs and comments stay in English.
  9. **Open items for Phase 1:** daily schedule time (IDX closes in the afternoon WIB); market-signal thresholds reviewed against IDX data.
  10. Data findings from the IDX check (recorded in Phase 1): operating cash flow uses direct-method labels; several issuers report in USD while trading in IDR; IHSG fell about 37% over the last year, so relative returns alone would flatter most issuers.
- 2026-12-02: **implementation details for the IDX version** (no locked principle changed):
  1. **Ticker format:** tickers are stored as full yfinance symbols (e.g. `TLKM.JK`); the sheet may contain `TLKM` and the API appends `MARKET_SUFFIX`. This keeps a future US version in the same database without name clashes.
  2. **Return columns:** `return_30d` is replaced by `return_1m` (21 trading days), with `return_3m` and `return_1y`; `PRICE_SHOCK` reads `return_1m`.
  3. **LangChain removed:** text splitting is no longer needed, so embeddings use the `openai` library directly. Also removed: `pymupdf4llm` (Gemini reads the PDF) and `tavily-python` (Tavily is called from n8n). Added: `mcp`.
  4. **FastAPI runs in Docker from Phase 1:** service `api` in `docker-compose.yml` next to `n8n`, with `backend/` mounted and `--reload` for development. n8n reaches it at `http://api:8000` and FastAPI reaches n8n at `http://n8n:5678`. Next.js stays a local `npm run dev`; Neon stays in the cloud.
  5. **Phase plan:** six phases become five (the former RAG and review-backend phases merge, since the Python PDF RAG was removed).
- 2026-12-04: **Phase 1 open items decided** (closes items 4, 5 and 9 of the first 2026-12-02 entry; details in `implementation/fase1.md` §8, §8.1 and Finding F1.5):
  1. **Schedule:** daily run at 18:00 WIB, Monday–Friday; holidays need no special handling.
  2. **Market thresholds (measured on IDX data):** `PRICE_SHOCK` stays at a 1-month return ≤ −20%; `DEEP_DRAWDOWN` becomes ≤ −40% (was −35%); `VOLATILITY_SPIKE` becomes > 2.5 × the one-year median (was 2 ×).
  3. **Score anchors and weights** fixed in `fase1.md` §8.1. Operating cash flow and FCF are scored as ratios to revenue; with equity ≤ 0, DER and ROE score 0.
  4. **`weak_fundamentals` precedence:** sheet override → new candidate → HIGH event → other open event → `weak_fundamentals` (no open event, weak band, not reviewed in 30 days; suggests L1, L2/L3 optional) → quarterly. `review.items.trigger_reason` gains `weak_fundamentals`.
  5. **Price backfill:** two years instead of one, because one IDX year (~238 sessions) is shorter than the 252-session windows.
  6. Known limitation: a suspended stock, or one stuck at the Rp50 floor, shows calm market signals.
- 2026-12-05: **`deal_value` becomes optional** (schema change, migration 003): a candidate may be analysed before any deal size is known. It is not part of the quantitative score; when present it gives the review reports their materiality context.
- 2026-12-05: **quantitative-finance additions** (D1.20–D1.25 in `implementation/fase1.md`):
  1. **Altman Z''-score** (emerging-market version) per period; the distress zone becomes the HIGH flag `DISTRESS_ZONE`. Kept out of the 0–100 score to avoid double counting.
  2. **Beta** against IHSG (252 sessions), **relative volatility** and **relative drawdown** stored daily as information and dashboard filters.
  3. **Event study** uses market-model **abnormal returns** (AR = R − β·R_IHSG) next to raw returns (Phase 2).
  4. Dashboard watchlist filters for Altman zone, beta and relative drawdown (Phase 4).
- 2026-12-05: **internal relationship assessment for active partners** (Phase 2): the company's own experience with a partner (payment timeliness, delivery quality, incidents, whether earlier conditions were met) is entered in a second sheet tab, stored as history, opens a `relationship_concern` change event when poor, and is given to the synthesis agent as context for CONTINUE / TERMINATE. It is kept out of the 0–100 score, which stays limited to auditable public data. Field list and event thresholds are decided at the start of Phase 2 (D2.20–D2.23).
