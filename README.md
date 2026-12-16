# Counterparty Risk Monitoring & Due Diligence Agent

Monitors a watchlist of companies listed on the Indonesia Stock Exchange (IDX), existing partners and new candidates, and runs AI-assisted due-diligence reviews before a partnership, investment or joint-venture decision.

The system supports a decision; it never makes one.

## What it does

- **Numbers in Python, reasoning by the model.** A daily Python pipeline keeps prices, financial ratios, market signals and a transparent 0–100 score for every ticker. Deterministic rules raise risk flags and change events.
- **The analyst chooses what to review.** Per ticker, any combination of three modules: quantitative, web research, and annual-report analysis.
- **AI outputs are checked.** Module results, verdicts and comparison narratives are validated by Python before they are stored; a rejected output goes back to the model with the errors, at most three attempts.
- **A human decides.** One verdict per ticker, one digest email per batch, decisions recorded on the dashboard.
- **Companies can be compared** side by side for a stated business need, without ranking them.

## Architecture

```text
Google Sheet (intake) ──► n8n WF-A ──► FastAPI ──► Neon Postgres
n8n WF-B (daily 18:00 WIB) ──► pipeline: bronze ──► silver ──► gold (ratios, signals, scores, events)

Dashboard ──► POST /reviews ──► n8n WF-C
   per ticker: C1 web research (L2) ──► C2 annual report (L3) ──► C3 synthesis (MCP tools)
   batch done ──► digest email (Gmail) ──► decision page on the dashboard ──► Postgres

Dashboard ──► POST /comparisons ──► fact sheet (Python) ──► n8n WF-E narrative
n8n WF-D: error alerts
```

| Component | Responsibility |
|---|---|
| Neon Postgres + pgvector | One data store; schemas `ops`, `bronze`, `silver`, `gold`, `rag`, `review` |
| FastAPI (Python) | Pipeline, ratios, scores, change detection, event study, page selection, MCP server, output validation, REST API |
| n8n | Schedule, sheet intake, review orchestration, agents, email, error alerts |
| Next.js dashboard | Watchlist, company detail, review batches, reports, decisions, comparison |
| OpenAI | Web-research and synthesis agents, comparison narrative (`gpt-6.1-sol`), insight embeddings (`text-embedding-3-small`) |
| Tavily | News search |
| Gemini | Annual-report analysis (`gemini-3.8-flash`), page choice (`gemini-3.5-flash-lite`), Gemini Notebook |
| Google Sheets, Drive, Gmail | Intake, report PDFs, digest |

Workflow exports are in [`n8n/workflows`](n8n/workflows), prompts in [`n8n/prompts`](n8n/prompts).

## Review modules

| Module | What runs | What it gives |
|---|---|---|
| **L1** Quantitative | The synthesis agent writes the analysis from the gold data | Score, weakest aspects, ratio trends, market signals against the IHSG, flags |
| **L2** Web research | An agent searches news; Python runs an event study on each article date | Insights with source and date; abnormal return from t−1 to t+1 and t+5 |
| **L3** Annual report | Gemini reads the report PDF | Disclosed risks, narrative against numbers, new insights, a seven-item analyst checklist, auditor's opinion, going concern, three figure checks, page citations |

The seven checklist items are operating cash flow, debt due within 12 months, covenant breaches, contingencies and litigation, related parties, customer or supplier concentration, and events after the reporting date. Revenue, net income and total assets read from the report are compared with the yfinance figures.

### L3 page selection

A full annual report is large, so only the pages L3 needs are sent. The model chooses only from what the document lists (chapters on the contents pages, numbered note headings); Python finds the pages, checks them and cuts the PDF. Page numbers in the result refer to the original PDF.

- A report of up to 120 pages is sent unchanged; a longer one is cut to at most 300 pages: statements, notes, management discussion, risk management, in that priority.
- A stored analysis is reused when the same ticker has a PDF with the same checksum, with no new Gemini call.
- A longer report whose financial statements cannot be found, or a file above 1,000 pages or 25 MB, is not sent. When the statements are found but the note headings cannot be read, the whole notes range is sent with them. The review records a diligence gap that asks for a cut file of at most 120 pages.

## Quantitative score

Five aspects, each 0–100. A metric is interpolated linearly between a good value (100) and a bad value (0); an aspect is the mean of its metrics; the total is a weighted mean.

| Aspect | Metric: good → bad | Partner weight | Investment weight |
|---|---|---|---|
| Leverage and liquidity | Debt-to-equity 0.5 → 2.0; current ratio 2.0 → 0.8 | 30 | 15 |
| Cash flow | Operating cash flow / revenue 15% → 0%; free cash flow / revenue 10% → −5%; operating cash flow / net income 1.0 → 0 | 25 | 10 |
| Profitability | Revenue growth 10% → −10%; operating margin 20% → 0%; ROE 15% → 0%; loss years 0 → 2 | 20 | 30 |
| Risk | 30-day volatility 20% → 60%; 90-day maximum drawdown −10% → −40% | 15 | 20 |
| Price performance | Return 1 month 5% → −15%, 3 months 10% → −25%, 1 year 20% → −40%; the same against the IHSG ±5%, ±10%, ±15% | 10 | 25 |

- The partner weights apply to *Strategic Partnership* and *Joint Venture*, the investment weights to *Minority Investment*.
- Bands: 70 and above `healthy`, 50–69 `needs_attention`, below 50 `weak`.
- Missing metrics are left out and the weights renormalised. Below 60% coverage the score is marked unreliable.
- Equity of zero or less scores debt-to-equity and ROE as the worst case.
- A share that has not traded for 30 days gets no price or risk score: a price that cannot move is not a calm price.

Anchors and weights are in [`backend/config.py`](backend/config.py) and every stored row carries a calculation version.

## Flags, events and verdict

| Flag | Rule | Severity |
|---|---|---|
| `LOW_LIQUIDITY` | Current ratio below 1.0 | Medium |
| `HIGH_LEVERAGE` | Debt-to-equity above 2.0 | High |
| `NEGATIVE_EQUITY` | Equity zero or less | High |
| `OPERATING_LOSS` / `THIN_OPERATING_MARGIN` | Operating margin below 0 / below 5% | High / Medium |
| `NEGATIVE_FCF` | Free cash flow below zero | High |
| `LOSS_TWO_YEARS` | Net loss in the two latest years | High |
| `PROFIT_WITHOUT_CASH` | Profit with negative operating cash flow | Medium |
| `DISTRESS_ZONE` | Altman Z'' below 4.15 (not part of the score) | High |
| `PRICE_SHOCK` | One-month return −20% or worse | High |
| `DEEP_DRAWDOWN` | 90-day maximum drawdown −40% or worse | Medium |
| `VOLATILITY_SPIKE` | 30-day volatility above 2.5 times its one-year median | Medium |
| `TRADING_SUSPENDED` | 30 days or more without trading | High |

**Change events** are raised when the financial risk signal worsens, a new high flag appears, a new fiscal period is complete, or an internal relationship assessment is poor. They suggest modules on the dashboard and never start a review.

**Risk level** (set by the synthesis agent, following the rules in its prompt):

- `HIGH`: an unresolved high flag or event, a `weak` band, going-concern doubt, an adverse, disclaimer or qualified opinion, or serious negative news.
- `MEDIUM`: a `needs_attention` band, medium flags or events, mixed news, a poor relationship assessment, or an important gap.
- `LOW`: a `healthy` band, no material flags or events, neutral or positive evidence.

**Recommendation:** for a candidate `PROCEED`, `PROCEED_WITH_CONDITIONS` or `DO_NOT_PROCEED`; for a partner `CONTINUE`, `CONTINUE_WITH_CONDITIONS` or `TERMINATE`. The decision maker records the final decision. `PROCEED*` makes a candidate an active partner; `TERMINATE` removes the ticker from the watchlist view and blocks new reviews.

## Company comparison

The analyst picks two to four reviewed companies and states the business need in one sentence. Python builds a fact sheet from the latest completed review of each; a model then writes strengths, weaknesses, trade-offs and fit for each company.

- Companies are listed alphabetically and get the same facts; a missing value reads "tidak tersedia".
- Every claim cites facts of its own company, numbers must come from those facts, and every critical fact must appear as a weakness.
- It never ranks or recommends a company.
- Limit: a newer review without L3 hides an earlier document analysis; the page warns when the modules differ.

## Evaluation

Details and limits are in [`docs/evaluation.md`](docs/evaluation.md). These are small samples on three case studies (AKRA, GOTO, WIKA).

| Test | Result |
|---|---|
| Verdict consistency, 3 companies × 3 runs | Risk level and recommendation agree in 9 of 9. All three companies are `HIGH`, so this shows stability, not discrimination or correctness |
| Comparison neutrality | Same input three times, a need favouring one company, and reversed order: no contradiction, no ranking |
| Selected pages against the full report (AKRA) | Same three figures, opinion and going concern; input fell by about three quarters. Two different models were used |
| Page citations, 40 claims | 22 supported by the cited page, 15 partly, 3 wrong or not on the page (an addition error, a wrong inference, a page one off). Pre-check from page text; the author checked the doubtful ones |
| Page selection coverage (GOTO) | Statements, opinion and main notes included; several passages that answer checklist questions were not sent |
| Median duration | Web research 1m11s, document analysis 2m38s, synthesis 40s, comparison 46s |

## Design decisions

- **Python calculates, the model explains.** Ratios, scores, flags and event returns are reproducible and testable.
- **n8n for orchestration, Python for the rest.** Fixed steps use native n8n nodes; MCP is used only inside the synthesis agent.
- **Pages, not extracted text.** Sending selected PDF pages keeps tables and page numbers.
- **Validate, retry, degrade.** If document analysis fails, the review continues and records a diligence gap instead of failing.
- **Two human steps.** The analyst starts a review; a decision maker records the outcome.

## Limitations

- Page citations are not verified by machine. Open the page before relying on a finding. A figure that is on the cited page does not make the claim right: in the evaluation, a wrong total and a wrong inference both used figures that are in the report.
- In a report laid out as two-page spreads, a cited page can be one off.
- The document model can add figures itself, and one stored total was wrong. Only the three figure checks are compared by Python.
- "Not found" in the checklist means not in the pages sent, not necessarily not in the report.
- The page finder looks for the financial statements in three steps: layout rules (Indonesian headings), then a search of the page tops for the statement titles in Indonesian or English, then the model, which reads the contents pages and points to them. Python accepts a model answer only when the pages show it, and the method is stored with the result. If all three fail, for example with scanned pages or a contents page without a page number for the statements, the report is not analysed. Sending it whole after an analyst's approval was built but switched off, because an approved run never completed.
- The score is not adjusted for sector. Banks and issuers reporting in a currency other than IDR are out of scope.
- Market and statement data come from yfinance, an unofficial source.
- There are no user accounts. The public deployment puts the dashboard and the API behind one shared password, so the decision record does not show who decided. A local run has no password at all: keep it off untrusted networks.
- Email, report and decision links use `DASHBOARD_BASE_URL`. In a local run they point to `localhost` and open only on the machine that runs the system.
- The relevance of web-research articles has not been measured against labelled examples.
- Token use of the OpenAI agents is not recorded, so the stored cost covers Gemini and embeddings only.

## Next development

- **Citation check.** Python looks for each cited figure in the text shown on the cited page and its neighbours, with the report's unit (thousands or millions), and marks what it cannot find. Claims without figures, and whether a conclusion follows, need a second model; scanned pages need OCR.

## Run it

Requirements: Docker Desktop, a Neon Postgres database, accounts for OpenAI, Tavily and Gemini, and a Google account for Sheets, Drive and Gmail. On the Gemini free tier, request limits can make document analysis fail; see [`docs/llm-usage-and-cost.md`](docs/llm-usage-and-cost.md).

1. Copy the environment template and fill it in. Every setting is explained in the file.

   ```powershell
   Copy-Item .env.example .env
   ```

   Secrets live only in `.env` and in n8n credentials. The keys for the n8n agents (OpenAI, Tavily, Gemini) and the Google OAuth connections are n8n credentials.

2. Start the services:

   ```powershell
   docker compose up -d
   ```

   | Service | Address |
   |---|---|
   | Dashboard | http://localhost:3000 |
   | FastAPI (Swagger) | http://localhost:8000/docs |
   | n8n | http://localhost:5678 |

3. Apply the database migrations:

   ```powershell
   docker compose run --rm api python -m migrate
   ```

4. Import the workflows from [`n8n/workflows`](n8n/workflows), connect their credentials and publish them. Guides: [phase 2](docs/n8n-guide-phase2.md), [phase 3](docs/n8n-guide-phase3.md), [phase 4](docs/n8n-guide-phase4.md), [L3 upgrade](docs/n8n-guide-l3-upgrade.md), [comparison](docs/n8n-guide-comparison.md).

After a frontend change, rebuild the dashboard with `docker compose up -d --build dashboard`.

To run it on a public server with a password and HTTPS, see [`docs/deployment.md`](docs/deployment.md).

## Use it

1. Add a company to the intake Google Sheet (ticker, name, status, purpose, optional deal value and report link). WF-A adds it to the watchlist.
2. On **Watchlist**, select tickers and modules, then run the review.
3. Follow the batch on **Batch review**; a running batch can be cancelled.
4. Open the digest email, or the batch page, and record the decisions.
5. On **Compare**, choose two to four reviewed companies and state the need.

Deleting a row from the sheet does not delete the ticker. To remove a ticker without review history, together with its market and financial data (the command only lists what would be deleted until `--apply` is added):

```powershell
docker compose run --rm api python -m remove_ticker BBCA
```

To report cost and duration per module:

```powershell
docker compose run --rm api python -m usage_report
```

## Tests

```powershell
docker compose run --rm api pytest
```

```powershell
docker compose run --rm api pytest -m integration
```

The second command needs `TEST_DATABASE_URL`, a separate Neon branch; it refuses to run against `DATABASE_URL`. For the dashboard, run `npm run lint` and `npm run build` in [`frontend`](frontend).

## Documentation

| File | Content |
|---|---|
| [`SPEC.md`](SPEC.md) | Build specification |
| [`docs/deployment.md`](docs/deployment.md) | Public deployment on a server |
| [`docs/evaluation.md`](docs/evaluation.md) | Evaluation results and limits |
| [`docs/llm-usage-and-cost.md`](docs/llm-usage-and-cost.md) | Token use and cost per review |
| [`implementation/`](implementation) | Plans, decisions and status |
| [`docs/implementation-log.md`](docs/implementation-log.md) | What was built and verified, per phase |
| [`frontend/README.md`](frontend/README.md) | Dashboard development |
