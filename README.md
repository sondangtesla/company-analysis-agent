# Counterparty Risk Monitoring & Due Diligence Agent

Monitors a watchlist of companies listed on the Indonesia Stock Exchange (IDX), existing partners and new candidates, and runs AI-assisted due-diligence reviews before a partnership, investment or joint-venture decision.

> **Interim README (end of Phase 4).** It covers how to run the system as it is today. The full README (architecture, score method, risk rules and thresholds, evaluation results, design decisions, limitations) is written in Phase 5. The build specification is [`SPEC.md`](SPEC.md).

## What it does

- **Numbers in Python, reasoning by the LLM.** A daily Python pipeline keeps prices, financial ratios, market signals and a transparent score for every ticker (Neon Postgres, bronze → silver → gold). Deterministic rules raise risk flags and change events.
- **The analyst chooses what to review.** Per ticker, any combination of three modules: **L1** quantitative (gold data), **L2** web research (OpenAI agent with Tavily news search and an event study), **L3** annual-report analysis (Gemini, with a Gemini Notebook for follow-up).
- **A human decides.** A synthesis agent writes one verdict per ticker; the decision maker gets one digest email per batch and records the decisions on the dashboard.

```text
Google Sheet (intake) ──► n8n WF-A ──► FastAPI ──► Neon Postgres
n8n WF-B (daily) ──────► FastAPI pipeline: prices, ratios, signals, scores, change events
Analyst (dashboard / Swagger) ──► POST /reviews ──► n8n WF-C
      └─ per ticker: C1 web research (L2) ─► C2 annual report (L3) ─► C3 synthesis
      └─ digest email (Gmail) ──► decision page on the dashboard ──► decisions in Postgres
n8n WF-D: error alerts
```

## Run it

Requirements: Docker Desktop, a Neon Postgres database, and accounts for OpenAI, Tavily and Gemini (with billing for annual-report analysis, see [`docs/llm-usage-and-cost.md`](docs/llm-usage-and-cost.md)).

1. Copy the environment template and fill it in:

   ```powershell
   Copy-Item .env.example .env
   ```

   Secrets and settings live only in `.env`: `DATABASE_URL`, `TEST_DATABASE_URL` (a separate Neon branch for the integration tests), `OPENAI_API_KEY`, `WEBHOOK_SHARED_SECRET`, `N8N_REVIEW_WEBHOOK_URL`, `N8N_API_KEY`, `DIGEST_RECIPIENT`, `DASHBOARD_BASE_URL`, `CORS_ORIGINS`, `GOOGLE_CLOUD_PROJECT` and the `*_PRICE_*` values. The Tavily, Gemini and Google keys are stored as n8n credentials, not in `.env`.

2. Start all services:

   ```powershell
   docker compose up -d
   ```

   | Service | Address |
   |---|---|
   | n8n | http://localhost:5678 |
   | FastAPI (Swagger) | http://localhost:8000/docs |
   | Dashboard | http://localhost:3000 |

3. Apply the database migrations:

   ```powershell
   docker exec api_capstone python -m migrate
   ```

4. Import the workflows from [`n8n/workflows`](n8n/workflows) into n8n and connect their credentials. The step-by-step guides are [`docs/n8n-guide-phase2.md`](docs/n8n-guide-phase2.md), [`docs/n8n-guide-phase3.md`](docs/n8n-guide-phase3.md) and [`docs/n8n-guide-phase4.md`](docs/n8n-guide-phase4.md).

After a frontend change, rebuild the dashboard image with `docker compose up -d --build dashboard`.

## Use it

1. Add a company to the intake Google Sheet; WF-A puts it on the watchlist and WF-B fills its data.
2. Start a review from Swagger: `POST /reviews`, for example `{"items": [{"ticker": "AKRA", "modules": ["L1", "L3"]}]}`.
3. Follow the batch on the dashboard (**Batch review**); a running batch can be cancelled there.
4. The digest email links to the decision page; the decisions appear on the batch, report and company pages.

Deleting a row from the intake sheet does not delete the ticker from the database. To remove a ticker that has no review history, together with its market and financial data:

```powershell
docker exec api_capstone python -m remove_ticker BBCA
```

That command only shows what would be deleted; add `--apply` to delete.

## Tests

```powershell
docker exec api_capstone python -m pytest -q tests
```

```powershell
docker exec api_capstone python -m pytest -q -m integration tests
```

The second command runs the integration tests against `TEST_DATABASE_URL`; it refuses to run against `DATABASE_URL`.

## Documentation

| File | Content |
|---|---|
| [`SPEC.md`](SPEC.md) | Build specification |
| [`implementation/`](implementation) | Plan, decisions and status per phase |
| [`docs/implementation-log.md`](docs/implementation-log.md) | What was built and verified, per phase |
| [`docs/llm-usage-and-cost.md`](docs/llm-usage-and-cost.md) | Token use and cost per review |
| [`frontend/README.md`](frontend/README.md) | Dashboard development |
