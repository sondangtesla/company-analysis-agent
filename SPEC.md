# Counterparty Risk Monitoring & Due Diligence Agent: Project Specification

> Architecture status: **LOCKED** (see `keputusan_awal_architecture.md`). This file is the build specification.

## 1. Purpose

The company keeps a **watchlist** of counterparties listed on the **Indonesia Stock Exchange (IDX)**: existing partners plus new candidates under evaluation. The system:

1. Keeps quantitative financial and market data for every watchlist ticker **always ready** through a daily Python data pipeline (lightweight medallion on Postgres).
2. Computes a **transparent quantitative score** and detects material changes with **deterministic rules**, then **suggests** analysis modules per ticker.
3. Lets an **analyst** choose which tickers to review and which **analysis modules** to run (L1 Quantitative, L2 Web research, L3 Document analysis; any combination), then runs AI reviews in n8n that use deterministic Python data through MCP tools.
4. Sends **one digest email per batch** to a **decision maker**, records the decisions in Postgres, and shows them on the analyst dashboard.

The agent's output supports a decision; it never replaces it.

Principles:
- **Numbers and triggers are computed in Python; the LLM only reasons, explains and recommends.**
- **n8n first:** native n8n nodes for fixed steps; MCP only inside the AI agent; Python for what n8n cannot do or does poorly.

## 2. Roles

| Role | Responsibility |
|---|---|
| Analyst | Monitors the dashboard, selects tickers + analysis modules, starts reviews (human-in-the-loop #1) |
| Decision maker | Receives the digest email and records decisions on the dashboard decision page (human-in-the-loop #2) |

## 3. Architecture

| Component | Responsibility |
|---|---|
| Neon Postgres + pgvector | Single data store; schemas `ops`, `bronze`, `silver`, `gold`, `rag`, `review`; pgvector stores review insights |
| FastAPI + Python (Docker) | Data pipeline, calculations, quantitative score, change detection, news storage + event study, L3 page selection, MCP server, validation of every AI output, insight embeddings, REST API |
| n8n (Docker) | Daily schedule, Google Sheets intake, review orchestration: web-research agent (OpenAI + Tavily through the HTTP Request tool), document analysis (Gemini), Gemini Notebook creation, synthesis agent (OpenAI + MCP), digest email, error alerts |
| Gemini API / Gemini Notebook API | L3 page choice and PDF analysis / notebook link for manual follow-up |
| Next.js | Analyst dashboard |
| Google Sheets | Only intake channel (one or many tickers) |
| Google Drive | Official report PDFs, referenced by `report_location` |
| Gmail | One digest email per batch to `DIGEST_RECIPIENT` |

Market coverage (capstone version): IDX non-bank issuers, `.JK` tickers, benchmark IHSG (`^JKSE`), amounts in IDR. Market settings are configuration (`MARKET_*`); a US-market version is planned after the bootcamp.

```text
WORKFLOW 1: DATA PIPELINE (automatic)
  Google Sheets ──► n8n ──► POST /watchlist ──► ops.watchlist  (status written back to the sheet)
  n8n daily (after the IDX close) / on demand ──► POST /pipeline/run
      yfinance ──► bronze ──► silver ──► gold (ratios, market signals, quant scores, change events,
                                               suggested modules)

WORKFLOW 2: RISK REVIEW (analyst-triggered)
  Next.js dashboard: select tickers + modules ──► POST /reviews ──► FastAPI calls the n8n webhook
  n8n: GET /reviews/{batch_id}
       per item:
         L2: AI Agent (OpenAI + Tavily) ──► POST /reviews/items/{review_id}/web-research (event study)
         L3: Drive PDF ──► page selection (Python; Gemini picks notes and chapters) ──► Gemini Notebook (create, PDF)
             ──► Gemini ──► POST /reviews/items/{review_id}/document-analysis ──► notebook findings source
         synthesis: AI Agent (OpenAI) ◄──MCP──► Python tools
                    ──► POST /reviews/items/{review_id}/assessment (Pydantic; 422 → retry, max 3)
       batch done ──► digest (HTML email with a button to the dashboard decision page) ──► Gmail send
       ──► POST /reviews/{batch_id}/decide (decision page) ──► decisions shown on the dashboard
```

## 4. Workflow 1: Data Pipeline

### 4.1 Intake (Google Sheets)
- User columns: `ticker`, `company_name`, `relationship_status` (`candidate` | `active_partner`), `evaluation_purpose` (`Strategic Partnership` | `Minority Investment` | `Joint Venture`), `deal_value` (IDR, optional), `report_location` (Drive file or folder link; newest PDF in a folder is used; optional), `analysis_modules` (optional override, comma-separated, e.g. `L1,L3`).
- Columns written back by n8n: `intake_status` (`added` | `updated` | `invalid_ticker` | `error`), `intake_message`, `processed_at`.
- Deleting a row from the sheet does not delete the ticker from the database; `python -m remove_ticker <TICKER> --apply` removes a ticker without review history together with its market and financial data.
- n8n sends all unprocessed rows in one `POST /watchlist` call and writes the per-row result back.
- The seed partners are loaded from the same sheet. `ops.watchlist` is the source of truth.
- Second tab `relationship_assessment` (active partners only): `ticker`, `period` (`YYYYQn`), `payment_timeliness` (1–5), `delivery_quality` (1–5), `incident_count`, `previous_conditions_met` (`yes` | `partial` | `no` | `n/a`), `notes`, `assessor`; written back: `intake_status` (`added` | `error`), `intake_message`, `processed_at`. Rows are posted to `POST /relationship-assessments` and stored append-only (the newest row per ticker wins). The assessment is kept out of the 0–100 score. Template: `n8n/templates/relationship_assessment_template.csv`.

### 4.2 Triggers
- n8n Schedule Trigger calls `POST /pipeline/run` **once a day at 18:00 WIB, Monday–Friday** (after the IDX close), plus on-demand runs (after intake, before a demo).
- The run is asynchronous: it returns a `run_id`; status via `GET /pipeline/runs/{run_id}`.
- Only **completed trading sessions** (IDX calendar) are stored; a bar for a session that has not closed is ignored.
- A run with nothing new finishes in seconds without calling yfinance.

### 4.3 Catch-up after downtime
- Idempotent, watermark-based runs: whichever run happens next closes the whole gap (n8n does not replay missed schedules).
- Prices: fetch from `max(trade_date) + 1` per ticker up to the last completed session; new tickers backfill **two years** (so 252-session windows exist on the first run); all tickers and the benchmark index (`^JKSE`) in one batched `yf.download` call; the benchmark is stored like any ticker's prices.
- Statements: re-fetched when the last successful fetch is older than **24 h** or `force_refresh=true`. yfinance returns ~4–5 annual and ~5–6 quarterly periods; quarters older than that window are logged as an unrecoverable gap.
- Change detection compares with the **last evaluated state**, so a long gap produces one consolidated event.

### 4.4 Medallion layers
- **Bronze** (append-only): raw statement/info payloads and raw price payloads in separate tables with **separate payload hashes**.
- **Silver**: all line items and all periods in long format (NaN dropped, original label + snake_case key), company profiles, daily price history, data-quality issues (`missing_required_item`, `partial_period`, `capex_sign`, `unrecoverable_gap`).
- **Gold**: financial ratios, daily market signals, daily quantitative scores, change events. Every row carries `calc_version`; gold can be recomputed from silver without calling the API.

### 4.5 Financial metrics and flags (gold)
| Metric | Formula | Flag |
|---|---|---|
| Current Ratio | Current Assets / Current Liabilities | `< 1.0` → `LOW_LIQUIDITY` (MEDIUM) |
| Debt-to-Equity | Total Debt / Stockholders' Equity | `> 2.0` → `HIGH_LEVERAGE` (HIGH); equity ≤ 0 → `NEGATIVE_EQUITY` (HIGH) |
| Operating Margin | Operating Income / Total Revenue | `< 0` → `OPERATING_LOSS` (HIGH); `< 5%` → `THIN_OPERATING_MARGIN` (MEDIUM) |
| Free Cash Flow | Operating Cash Flow − \|CapEx\| | `< 0` → `NEGATIVE_FCF` (HIGH) |
| ROE | Net Income / Stockholders' Equity | — (score only) |
| Revenue growth | Revenue / previous-year revenue − 1 | — (score only) |
| Consecutive losses | Net income < 0 in the two latest years | `LOSS_TWO_YEARS` (HIGH) |
| Earnings quality | Net income > 0 and operating cash flow < 0 | `PROFIT_WITHOUT_CASH` (MEDIUM) |
| Altman Z''-score (emerging markets) | 3.25 + 6.56·WC/TA + 3.26·RE/TA + 6.72·EBIT/TA + 1.05·Equity/TL | `< 4.15` → `DISTRESS_ZONE` (HIGH); 4.15–5.85 grey (info); not part of the 0–100 score |

Ratios are computed only for periods where all required items exist. Operating cash flow is mapped from the direct-method label when `Operating Cash Flow` is absent (or derived as FCF − CapEx). Issuers reporting in a currency other than IDR are out of scope for the capstone version.

### 4.6 Market signals (gold, daily)
| Signal | Definition | Flag |
|---|---|---|
| 1-month return | Close / close 21 trading days earlier − 1 | `≤ -20%` → `PRICE_SHOCK` (HIGH) |
| 90-day max drawdown | Largest peak-to-trough fall in 90 days | `≤ -40%` → `DEEP_DRAWDOWN` (MEDIUM) |
| 30-day volatility | Annualised std. dev. of daily returns | `> 2.5 ×` its one-year median → `VOLATILITY_SPIKE` (MEDIUM) |
| 3/12-month return | Close / close 63 or 252 trading days earlier − 1 | — (score only) |
| Relative returns | 1/3/12-month return minus the IHSG return over the same window | — (score only) |
| Beta | OLS beta of 252 daily returns against IHSG | — (information, filter, abnormal returns) |
| Relative volatility / drawdown | 30-day volatility ÷ IHSG volatility; 90-day max drawdown − IHSG drawdown | — (information, filter) |
| Days without trading | Calendar days since the last session with volume | `≥ 30` → `TRADING_SUSPENDED` (HIGH) |

The thresholds of the first three signals were set from measured IDX distributions (Finding F1.5 in `implementation/fase1.md`).

### 4.7 Quantitative score (gold, daily)
- Five aspects, each 0–100: **price performance** (1/3/12-month returns, absolute and relative to IHSG), **risk** (volatility, max drawdown), **profitability** (revenue growth, operating margin, ROE, consecutive losses), **leverage & liquidity** (DER, current ratio), **cash flow** (operating cash flow, FCF, earnings quality).
- Metric score: linear interpolation between a "good" anchor (100) and a "bad" anchor (0). Aspect score = mean of its metrics. Total = weighted mean by purpose profile: **partner** (Strategic Partnership, Joint Venture) or **investment** (Minority Investment).
- While `TRADING_SUSPENDED` is set, price performance and risk are not scored: a price that cannot move is not a calm price.
- Missing metrics are excluded and the weights renormalised; `data_coverage` is stored, and a score below 60% coverage is marked unreliable.
- Bands: ≥ 70 `healthy`, 50–69 `needs_attention`, < 50 `weak`. Flags stay separate hard red flags.
- Operating cash flow and FCF are scored as ratios to revenue; anchors and weights in `implementation/fase1.md` §8.1.
- Anchors and weights live in configuration with `calc_version` and are documented in the README. Known weakness: not sector-adjusted.

### 4.8 Change events and suggested modules
- Events: financial risk signal worsens; new HIGH financial flag; new HIGH market flag; a new fiscal period becomes complete; an internal relationship assessment is poor (`relationship_concern`: HIGH when previous conditions were not met; MEDIUM when payment timeliness ≤ 2, delivery quality ≤ 2 or incidents ≥ 3; one event per poor row).
- Suggested modules: quarterly review without change → `L1`; open change event → `L1,L2`; new candidate or HIGH-severity event → `L1,L2,L3`. Precedence: sheet override → new candidate → HIGH event → other open event → `weak_fundamentals` (no open event, weak band, not reviewed in 30 days; suggests `L1`, L2/L3 optional) → quarterly. The sheet `analysis_modules` value is the override.
- Suggestions are shown on the dashboard as default checkboxes only; they never start a review.

## 5. Workflow 2: Risk Review

### 5.1 Batches
- The analyst selects tickers and modules on the dashboard; one `POST /reviews` call creates one batch.
- `trigger_reason` per item: `new_candidate` | `change_detected` | `weak_fundamentals` | `quarterly` | `analyst_manual`.
- `terminated` tickers cannot be reviewed.
- `review_type` = `candidate` or `partner` from `relationship_status`. A ticker already in an unfinished batch is rejected (409). `POST /reviews` creates the batch (`queued`), moves the ticker's open events to `in_review` and calls the n8n webhook with `batch_id`; if n8n is unreachable the batch stays `queued` with `error_message` and can be re-sent with `POST /reviews/{batch_id}/dispatch`.
- Timeout: a batch still in `collecting_evidence` / `running` 60 minutes (`REVIEW_TIMEOUT_MINUTES`) after n8n's first status report is marked `failed`; checked when batches are read or created and when a pipeline run starts. When the WF-C execution fails, WF-D calls `POST /reviews/executions/{execution_id}/failed`.
- Cancel: a batch still in `queued` / `collecting_evidence` / `running` can be cancelled from the dashboard (`POST /reviews/{batch_id}/cancel`). FastAPI stops the WF-C execution through the n8n public API (`N8N_API_KEY`; the sub-workflows stop with it), then sets the batch and its unfinished items to `cancelled`; stored results stay and the tickers can be reviewed again at once. WF-D sends no alert for a cancelled execution.
- Empty sub-workflow result: if C1, C2 or C3 ends without returning a result, WF-C does not stop. An empty C1 or C3 result fails the item with "returned no result"; an empty C2 result is handled as an L3 failure (the item continues to the synthesis with a diligence gap).

### 5.2 Analysis modules (checkboxes, any combination, at least one)
| Module | What runs | Output |
|---|---|---|
| L1 Quantitative | The synthesis agent writes the quantitative analysis from gold data and the quantitative score | `quant_analysis` |
| L2 Web research | n8n AI Agent with the Tavily Search tool and a company-specific prompt | `web_research`: insights (finding, why it matters for the relationship, source URL, date), main themes, one-line overall tone; each article checked for relevance (similar company names); the price–news correlation is written by the synthesis agent from the event study (§5.3) |
| L3 Document analysis | Gemini API reads the report PDF from Drive | `document_analysis`: (a) disclosed risks, (b) narrative vs numbers, (c) new insights; plus report figures vs yfinance (revenue, net income, total assets), auditor's opinion, going-concern doubts; each with page citations, absent information answered as "not found" |

Gold numbers are always passed as context, even when L1 is not selected.

### 5.3 Web research and event study (L2)
- The agent returns the articles it used; n8n sends them with the insights to `POST /reviews/items/{review_id}/web-research`.
- Python validates the output, stores the articles (`rag.news_articles`, one row per unique URL; `rag.news_article_tickers`, many-to-many ticker mapping), computes the **event study** (stock return and market-model abnormal return, AR = R − β·R_IHSG, from t−1 to t+1 and from t−1 to t+5 around each publication date, stored in `rag.news_event_returns`) and returns the returns. The synthesis agent reads them through `get_module_results` and writes the price–news correlation in the final assessment.
- Price–news correlation covers: negative news followed by a drop; a drop with no explaining news; major news with no price reaction.

### 5.4 Document analysis (L3)
- n8n resolves `report_location` (file, or newest PDF in a folder), downloads the PDF from Drive, has Python choose the pages, sends the resulting PDF to Gemini with the L3 prompt, and posts the result to `POST /reviews/items/{review_id}/document-analysis`.
- Page selection: `POST /documents/outline` reads the page texts and returns the route. A report of at most 120 pages (`L3_PAGE_CAP`) is sent unchanged. A longer one is cut: a small Gemini model (`gemini-3.5-flash-lite`) reads the contents pages and the list of note headings and chooses the notes and chapters; it can only choose what the document lists. `POST /documents/select-pages` finds the pages, checks them and builds the new PDF: financial statements, notes, management discussion, risk management, in that priority, at most 300 pages (`L3_CUT_PAGE_CAP`). What was not found or did not fit is stored in `page_selection`. When the layout rules cannot find the financial statements, Python searches the page tops for their titles before any model is asked: a statement of financial position title in Indonesian or English, a cash flow statement title within the next 30 pages and the first page of the notes within 60 pages of it (`page_selection.method` = `title_search`). If that finds nothing either (`reason` = `no_statements` in the outline response), the same model also chooses the chapter of the financial statements (`statements`) from the contents pages. Python accepts it only when its title is on or near the chapter's first page and a statement of financial position and a cash flow statement are near its start; it then reads the notes inside the chapter, chooses them by title keywords and cuts as usual (`method` = `model_fallback`). Without an accepted chapter the report is not sent and the review records a diligence gap. When the statements are found but the note headings cannot be read (`reason` = `no_notes` or `notes_truncated`), no note can be chosen and the whole notes range follows the statements. Page numbers in the result refer to the original PDF.
- A longer report whose financial statements no step can find, or a file above 25 MB (`L3_MAX_FILE_MB`) or 1,000 pages, is not sent; the review records a diligence gap that asks for a cut file of at most 120 pages. Sending such a file whole after an analyst's approval (`review.document_approvals`, the approval endpoints and WF-F) was built and then switched off on 2026-12-14, because an approved run never completed.
- Analyst checklist: besides the findings, L3 answers seven items (operating cash flow, debt due within 12 months, covenant breaches, contingencies and litigation, related parties, customer or supplier concentration, events after the reporting date), each `found` with a summary and page, or `not_found`. "Not found" means not in the pages sent.
- Before the analysis n8n creates a Gemini Notebook (official Gemini Notebook API, OAuth) and uploads the PDF; `notebook_url` is sent with `POST document-analysis`, and after it is accepted the validated findings are added as one Markdown source. Any notebook failure leaves the review running without the link.
- If `report_location` is empty, the review records the missing report as a diligence gap.
- If the L3 document analysis fails after its retries, the item is not failed: the error is stored in `document_analysis_error`, the synthesis still runs, and the report records "Annual report analysis failed: …" as a diligence gap. The report page always shows the L1 numbers from the stored gold snapshot, even when no verdict was written.
- Before the analysis n8n reads the Drive `md5Checksum` of the chosen PDF. If the same ticker already has a stored analysis, with the analyst checklist, of a PDF with the same checksum, that result (and its notebook link) is copied to the review through `POST /reviews/items/{review_id}/document-analysis/reuse`; no notebook is created and Gemini is not called. A new or replaced PDF is analysed as usual and its checksum stored.
- Page citations from Gemini are not machine-verified (known weakness, checked in the evaluation).

### 5.5 Synthesis and prompt requirements
- After the selected modules finish, a synthesis agent (n8n AI Agent, OpenAI) combines the module outputs into one verdict, using the MCP tools in §5.8.
- Partner reviews use the latest internal relationship assessment (`get_relationship_assessment`) in their own report section; when none exists the review runs and the report says so.
- Prompt texts (web research, document analysis, synthesis) are version-controlled in `n8n/prompts/` and pasted into the n8n nodes.
- All prompts: quote Python numbers exactly; never invent figures, pages, sources or dates; calibrate by `evaluation_purpose`, `deal_value` and review type.
- **L3** answers (a) does the report already disclose the risks seen in news or prices; (b) does management's narrative contradict the numbers; (c) **what new insights does the report reveal that neither the quantitative nor the news analysis showed?**
- Citations: `(Report p.<page>, <section>)` and `(News: <source>, <YYYY-MM-DD>)`.
- Reports are written in the configured output language (`OUTPUT_LANGUAGE=id`, Bahasa Indonesia); sources may be Indonesian or English.

### 5.6 Output and validation (Pydantic, strict)
- Every AI output is posted to Python and validated with Pydantic. A 422 response carries the validation errors; n8n feeds them back to the model (max 3 attempts), then calls `POST /reviews/items/{review_id}/failure`.
- Final assessment (`POST /reviews/items/{review_id}/assessment`): `ticker`, `review_type` (`candidate` | `partner`), `modules`, `trigger_reason`, `risk_level` (`LOW` | `MEDIUM` | `HIGH`), `headline` (one line for the digest), `risk_summary_reason` (< 1000 chars), `key_changes`, `quant_analysis` (L1), `price_news_correlation` (required when L2 is selected), `recommendation` (candidate: `PROCEED` | `PROCEED_WITH_CONDITIONS` | `DO_NOT_PROCEED`; partner: `CONTINUE` | `CONTINUE_WITH_CONDITIONS` | `TERMINATE`), `recommended_conditions` (required only for `*_WITH_CONDITIONS`).
- Agent outputs are sent as raw JSON (no output parser); a Markdown code fence around the whole body is removed before validation.
- Python attaches the validated module outputs and injects the gold numbers from the stored snapshot.
- On storage, every L2/L3 insight is embedded into `rag.insights`.
- `llm_usage` is sent with each output when n8n exposes token usage (verified in the agent phase).

### 5.7 Digest email and decisions
- One email per batch to `DIGEST_RECIPIENT`: **Needs decision** (sorted HIGH → LOW), then **No material change (FYI)**; one row per ticker (risk badge, total score + band, recommendation, headline, key changes); a link per ticker to its dashboard report page; a footer noting that the analysis is automated and supports, not replaces, the decision. Text in Bahasa Indonesia.
- The email is a complete HTML document rendered by FastAPI (`digest_html`, D4.18): one slip per ticker (ticker code, risk colour and label, AI recommendation, headline, key changes, conditions, report link), a risk tape of the batch and a button to the dashboard decision page `DASHBOARD_BASE_URL/batches/{batch_id}/decide`. n8n sends it with Gmail *Send* (HTML) and WF-C ends.
- Decision page (dashboard): one slip per ticker with the decision options as choices, the AI recommendation pre-selected, one optional note for all decisions. It saves through `POST /reviews/{batch_id}/decide` (no shared secret, like `POST /reviews`). Decisions can be taken as long as the batch is `awaiting_decision`; `POST /reviews/{batch_id}/decisions` (n8n secret) stays for Swagger.
- n8n calls `POST /reviews/{batch_id}/email-sent` right before sending the digest (`email_sent_at`).
- `POST /reviews/{batch_id}/decisions` stores the decisions. Decisions may be partial; the batch becomes `decided` when every item has one. Watchlist status: `PROCEED*` → `active_partner`; `DO_NOT_PROCEED` and `CONTINUE*` → unchanged; `TERMINATE` → `terminated`. `last_reviewed_at` is set at decision time and `next_quarterly_review_at` = decision + 90 days for active partners. The linked events are `closed`. `decided_by` = `DIGEST_RECIPIENT` (the application has no user accounts). Report links use `DASHBOARD_BASE_URL/reports/{review_id}`. No notification emails; decisions appear on the dashboard.

### 5.8 MCP tools
Served by FastAPI at `/mcp` (streamable HTTP), consumed by the synthesis agent through the n8n MCP Client Tool:

| Tool | Returns | Side effect |
|---|---|---|
| `get_review_context(review_id)` | Watchlist data, modules, trigger reason, gold snapshot (ratios, trends, market signals, quantitative score, flags, open events) | Stores `gold_snapshot` on the review item |
| `get_module_results(review_id)` | Validated L2/L3 outputs, including event-study returns | — |
| `search_past_insights(ticker, query)` | Similar insights from earlier reviews (pgvector), with dates | — |
| `get_relationship_assessment(ticker)` | Latest and previous internal relationship assessment, or `null` | — |

Every call requires the `X-Webhook-Secret` header.

### 5.9 Company comparison
- The analyst chooses 2 to 4 companies that have a completed review and states the business need in one sentence (10 to 300 characters).
- Python builds a fact sheet from the **latest completed review** of each company. Companies are listed alphabetically and get the same facts; a missing value reads "tidak tersedia".
- Per score aspect (price, risk, profitability, leverage, cash flow) a company is marked stronger or weaker only when the highest and lowest score differ by at least 10 points; a company within 10 points of the highest is stronger, within 10 of the lowest weaker.
- Critical facts: HIGH flags, an auditor's opinion other than unqualified, going-concern doubt, diligence gaps, an unreliable score, AI risk level HIGH.
- Warnings are shown when sectors, score profiles or review modules differ, or the reviews are more than 30 days apart.
- A narrative (n8n workflow WF-E, OpenAI, no tools; webhook `N8N_COMPARISON_WEBHOOK_URL`) describes strengths, weaknesses, the trade-off and the fit to the need per company, and the key differences. It never ranks or recommends a company; the analyst decides.
- The narrative is validated like every AI output (§5.6, max 3 attempts): exactly the compared companies, every claim cites fact ids of its own company, numbers come from the cited facts, no ranking wording, every critical fact cited as a weakness. A failed narrative leaves the fact sheet usable. The fact sheet is stored as it was when the comparison was made.

## 6. Analyst Dashboard (Next.js)
1. **Watchlist:** status, total score + band, latest signals, open events, suggested modules, last decision; filters for status, suggestion, Altman zone, beta range and relative-drawdown range; select tickers + modules (suggested modules pre-selected) → Run review.
2. **Ticker detail:** price chart with the IHSG comparison line, aspect scores, ratio trends, flags, data-quality issues, review history.
3. **Review batches:** batch status and per-ticker results.
4. **Report:** module outputs with citations, L3 checks (figures match, auditor's opinion, going concern), event-study results, Gemini Notebook link, recommendation, final decision.
5. **Compare:** choose 2 to 4 reviewed companies and state the need; warnings, the fact table (critical facts first, stronger/weaker marks) and the narrative with the facts behind every claim. The comparison on screen is part of the URL (`/compare?id=`).

UI text in Bahasa Indonesia (configurable). Guardrails: shadcn/ui, API types generated from the FastAPI OpenAPI schema (the GET endpoints the dashboard reads declare response models), the dashboard calls FastAPI only, no more than these five pages in the MVP.

## 7. Data Model (Neon Postgres)
```text
ops.watchlist              ticker PK, company_name, relationship_status, evaluation_purpose, deal_value,
                           report_location, analysis_modules_override text[], added_via, sheet_row, added_at,
                           last_reviewed_at, next_quarterly_review_at
ops.relationship_assessments  id PK, ticker FK, period, payment_timeliness, delivery_quality, incident_count,
                           previous_conditions_met, notes, assessor, source_sheet_row, created_at
ops.pipeline_runs          run_id PK, trigger, started_at, finished_at, status, tickers_total, tickers_ok,
                           tickers_failed, summary jsonb

bronze.statement_fetches   fetch_id PK, ticker, run_id, fetched_at, status, error_message, yfinance_version,
                           payload_hash, info jsonb, statements jsonb
bronze.price_fetches       fetch_id PK, run_id, fetched_at, tickers text[], start_date, end_date, status,
                           payload_hash, payload jsonb

silver.financial_line_items  (ticker, statement, frequency, period_end, line_item) PK, line_item_key,
                             value numeric, source_fetch_id
silver.company_profiles      ticker PK, long_name, sector, industry, country, currency, market_cap,
                             employees, exchange, source_fetch_id, updated_at
silver.price_history         (ticker, trade_date) PK, open, high, low, close, adj_close, volume, source_fetch_id
silver.data_quality_issues   id PK, ticker, source, source_fetch_id, check_name, severity, detail, created_at

gold.financial_ratios      (ticker, frequency, period_end) PK, current_ratio, debt_to_equity, operating_margin,
                           free_cash_flow, fcf_margin, roe, revenue_growth, inputs jsonb, flags jsonb,
                           risk_signal, calc_version, source_fetch_id, computed_at
gold.market_signals        (ticker, as_of_date) PK, close, return_1m, return_3m, return_1y, max_drawdown_90d,
                           volatility_30d, volatility_30d_median_1y, benchmark_return_1m, benchmark_return_3m,
                           benchmark_return_1y, market_cap, flags jsonb, calc_version, computed_at
gold.quant_scores          (ticker, as_of_date) PK, profile (partner|investment), price_score, risk_score,
                           profitability_score, leverage_score, cash_flow_score, total_score, band,
                           data_coverage, reliable, inputs jsonb, calc_version, computed_at
gold.risk_change_events    id PK, ticker, run_id, detected_at, event_type, previous jsonb, current jsonb,
                           severity, status (open|in_review|closed), review_id
gold.v_review_suggestions  view: ticker, suggested_modules text[], reasons

rag.news_articles          article_id PK, url UNIQUE, title, source, published_at, content, provider, fetched_at
rag.news_article_tickers   (article_id, ticker) PK, relevance, query
rag.news_event_returns     (article_id, ticker) PK, base_date, return_t1, return_t5, abnormal_return_t1,
                           abnormal_return_t5, beta_used, computed_at
rag.insights               insight_id PK, review_id FK, ticker, module (L2|L3), finding, why_it_matters,
                           source_url null, page_number null, published_at null, embedding vector(1536),
                           created_at  (HNSW cosine index)

review.batches             batch_id PK, created_at, status, ticker_count, email_sent_at, decided_at,
                           n8n_execution_id, error_message, processing_started_at
review.items               review_id PK, batch_id FK, ticker, review_type, modules text[],
                           suggested_modules text[], trigger_reason, status, report jsonb,
                           web_research jsonb, document_analysis jsonb, notebook_url, report_file_name,
                           report_file_md5, document_analysis_reused_from,
                           ai_risk_level, ai_recommendation, final_decision, decision_notes, decided_by,
                           decided_at, gold_snapshot jsonb, document_analysis_error, llm_usage jsonb
review.evidence            id PK, review_id FK, article_id FK (articles used by L2)
review.comparisons         comparison_id PK, created_at, business_need, tickers text[], facts jsonb,
                           narrative jsonb, status (queued|completed|failed), error_message, llm_usage jsonb
review.document_approvals  (review_id, file_md5) PK, file_name, page_count, size_bytes, reason, status,
                           requested_at, approved_at, previous_risk_level, previous_recommendation
                           (unused since approval was switched off)
```

## 8. API (FastAPI)
| Method & path | Purpose |
|---|---|
| `GET /health` | Service, DB and OpenAI status |
| `POST /watchlist` | Upsert 1..N sheet rows; per-row result for write-back |
| `GET /watchlist` | Watchlist with score, latest signals, open events, suggested modules, last decision |
| `POST /pipeline/run` | Start Workflow 1 (`tickers`, `force_refresh` optional); returns `run_id` |
| `GET /pipeline/runs/{run_id}` | Run status and per-ticker results |
| `GET /companies/{ticker}` | Gold ratios + history, market signals + price history (with benchmark), scores, events, data-quality issues, reviews, relationship assessments |
| `POST /relationship-assessments` | Insert 1..N assessment sheet rows; per-row result for write-back; opens `relationship_concern` events |
| `POST /reviews` | `{"items": [{"ticker": "TLKM.JK", "modules": ["L1","L2"]}]}` → `batch_id`; calls the n8n webhook |
| `GET /reviews` | List batches |
| `GET /reviews/{batch_id}` | Batch status, items; digest payload + HTML once every item is completed or failed (batch → `awaiting_decision`) |
| `POST /reviews/{batch_id}/dispatch` | Re-send a `queued` batch to the n8n webhook |
| `POST /reviews/{batch_id}/decide` | Dashboard decision page: same rules as `/decisions`, `decided_by` = `DIGEST_RECIPIENT` |
| `POST /reviews/{batch_id}/cancel` | Cancel a batch that is still processing: stop the n8n execution, batch and unfinished items → `cancelled` (409 once finished) |
| `POST /reviews/{batch_id}/status` | n8n reports `collecting_evidence` / `running` / `failed` |
| `GET /reviews/items/{review_id}` | Full report for the dashboard report page |
| `POST /reviews/items/{review_id}/web-research` | L2 output; store articles; event study; 422 on validation errors |
| `POST /reviews/items/{review_id}/document-analysis` | L3 output + `notebook_url`; 422 on validation errors |
| `POST /reviews/items/{review_id}/document-analysis/reuse` | Copy the stored L3 result of an earlier review of the same ticker and PDF checksum; `reused` true/false |
| `POST /documents/outline` | n8n: page count, note list and route of a report PDF (`cut`, `whole`, `too_big`) |
| `POST /documents/select-pages` | n8n: build the cut PDF from the chosen notes and chapters; `method` says how the statements were found (`rules`, `title_search`, `model_fallback`) |
| `POST /reviews/items/{review_id}/document-approval-request` | n8n: unused, approval is switched off |
| `POST /reviews/items/{review_id}/document-approval` | Dashboard: unused, approval is switched off |
| `POST /reviews/items/{review_id}/assessment` | Final verdict; 200 stored, 422 validation errors |
| `POST /reviews/items/{review_id}/failure` | Mark an item failed after retries; for `step = document_analysis` store the L3 error and keep the item running |
| `POST /reviews/{batch_id}/email-sent` | n8n reports that the digest is being sent (`email_sent_at`) |
| `POST /reviews/executions/{execution_id}/failed` | WF-D: the WF-C execution failed; fail its batch while still processing |
| `POST /reviews/{batch_id}/decisions` | Record decisions (n8n secret); not used by WF-C, kept for Swagger |
| `GET /comparisons/candidates` | Companies with a completed review (latest review, modules, risk level) |
| `POST /comparisons` | `{"tickers": [...], "business_need": "..."}` → fact sheet stored, narrative requested from WF-E; when n8n is unreachable the facts stay and the response carries a warning |
| `GET /comparisons/{comparison_id}` | Fact sheet, narrative and status |
| `POST /comparisons/{comparison_id}/narrative` | WF-E posts the narrative (n8n secret); 422 with validation errors |
| `POST /comparisons/{comparison_id}/failure` | WF-E reports that no narrative was produced (n8n secret) |
| `/mcp` | MCP server (streamable HTTP) |

## 9. Non-functional Requirements
- Repository content (code, comments, docs) in English; user-facing output (dashboard, digest, AI reports) in the configured output language.
- Idempotent pipeline; per-ticker failures never abort a run.
- Retries with backoff for yfinance and OpenAI embeddings; n8n Retry On Fail for Tavily, Gemini and OpenAI calls.
- LangSmith tracing for the n8n agents when available; `llm_usage` stored per review item when n8n exposes it.
- Unit tests for ratios, market signals, quantitative score, event study, change detection, MCP tools and output validation; n8n workflows are exported to `n8n/workflows/` and reviewed.
- Evaluation includes about 30 manually labelled articles for L2 relevance and insight quality.
- Market and language configuration: `MARKET_SUFFIX=.JK`, `MARKET_BENCHMARK=^JKSE`, `MARKET_CALENDAR=XIDX`, `MARKET_CURRENCY=IDR`, `OUTPUT_LANGUAGE=id`, `SEED_FILE`.
- CORS: `CORS_ORIGINS` = the dashboard origin (`http://localhost:3000` locally, the public address on the server).
- n8n-called write endpoints and `/mcp` require the `X-Webhook-Secret` header (`WEBHOOK_SHARED_SECRET`); FastAPI sends it on the webhook call.
- Secrets only in `.env` (`DATABASE_URL`, `OPENAI_API_KEY` for the FastAPI embeddings, `DIGEST_RECIPIENT`, `WEBHOOK_SHARED_SECRET`, `N8N_REVIEW_WEBHOOK_URL`, `N8N_API_KEY`, ...); API keys for OpenAI (agents), Gemini and Tavily and the Gemini Notebook OAuth live as n8n credentials.
- LLM cost in `llm_usage` from env prices: `LLM_PRICE_INPUT_PER_1M`, `LLM_PRICE_OUTPUT_PER_1M`, `GEMINI_PRICE_INPUT_PER_1M`, `GEMINI_PRICE_OUTPUT_PER_1M`, `EMBEDDING_PRICE_PER_1M`.

## 10. Scope
- **MVP / capstone version (before 2026-12-18):** IDX market, everything in sections 4–9, a seed of 10 partners (TLKM, ASII, ICBP, KLBF, ANTM, UNVR, SMGR, AMRT, JSMR, EXCL) plus 3 case-study candidates added through the sheet during the demo (AKRA, WIKA, GOTO).
- **After the bootcamp:** US-market version (configuration + seed), quarterly review schedule.
- **Public deployment (16–18 Dec 2026):** one AWS EC2 server runs the same Docker services plus a Caddy reverse proxy (`compose.server.yaml`, `deploy/Caddyfile`). Only Caddy is reachable from the internet (ports 80 and 443, automatic HTTPS). The dashboard is served at `https://<DOMAIN_NAME>` and the API under `/api`, both behind one shared password (HTTP Basic Auth). The n8n editor is served at `https://<N8N_DOMAIN_NAME>` behind n8n's own login; webhook, form, MCP and public-API paths are refused from outside, as only services on the server call them. Email, decision-page and report links use the public address. Services restart after a reboot. Only one n8n instance runs at a time, so the laptop's n8n stays stopped.
- **Local run:** `docker compose up -d` starts n8n (:5678), the `api` service (:8000) and the `dashboard` service (:3000, production build; rebuild with `docker compose up -d --build dashboard`); links use `localhost`.

## 11. Repository Structure
```text
company-analysis-agent/
├── docker-compose.yml
├── compose.server.yaml              # override for the public server
├── deploy/                          # Caddyfile (reverse proxy of the public server)
├── .env.example
├── README.md
├── SPEC.md                          # this specification
├── keputusan_awal_architecture.md   # locked decision record
├── docs/                            # data model, debug card
├── n8n/
│   ├── workflows/                   # exported workflow JSON (built by the author)
│   ├── prompts/                     # web research, document analysis and synthesis prompts
│   └── templates/                   # Google Sheet tab templates (CSV)
├── backend/
│   ├── Dockerfile                   # FastAPI image (service `api`)
│   ├── main.py, config.py, db.py, schemas.py
│   ├── migrations/                  # SQL schema files
│   ├── seed/                        # watchlist seed per market
│   ├── pipeline/                    # fetch, bronze, silver, gold, market signals, scores, change detection
│   ├── mcp_server.py                # MCP tools for the n8n synthesis agent
│   ├── news.py                      # article storage, ticker mapping, event study
│   ├── insights.py                  # insight embeddings and similarity search
│   ├── reviews.py                   # batches, output validation, digest, decisions
│   └── tests/
└── frontend/                        # Next.js analyst dashboard
```
