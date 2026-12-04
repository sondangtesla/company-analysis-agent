# Autonomous Company Due Diligence & Risk Intelligence Agent

An agent that assesses a company's financial, operational and reputational risk before a **Strategic Partnership**, **Minority Investment** or **Joint Venture** decision, by triangulating three pillars:

| Pillar | Source | Implementation |
|---|---|---|
| 1. Quantitative analytics | `yfinance` | `backend/analytics.py`: 4 ratios computed in Python (never by the LLM) + rule-based flags |
| 2. Official report (RAG) | 10-K / 10-Q PDF | `backend/ingestion.py`: MD5 versioning, section-aware + parent-child chunking, ChromaDB |
| 3. Public news | Tavily (fallback: `yfinance.news`) | `backend/agent.py`: `scan_recent_news` tool + keyword-based risk tags |

A LangChain tool-calling agent (OpenAI) calls the Pillar 2 and Pillar 3 tools and produces a `DueDiligenceReport` validated by Pydantic. Pillar 1 numbers are injected into the output directly from Python, so the LLM cannot alter or hallucinate them.

```text
Tally.so form ──► n8n (Docker) ──► Google Drive (PDF archive)
                     │
                     ├─► POST /ingest   (PDF + ticker)  ──► vector store
                     └─► POST /evaluate (JSON)          ──► yfinance + RAG + news ──► JSON report
                     │
                     ├─► Gmail "Send and Wait for Response" (decision-maker approval)
                     └─► Notion Governance Dashboard (audit log) + email to the requester
```

## Project Structure

```text
company-analysis-agent/
├── docker-compose.yml      # self-hosted n8n (port 5678)
├── .env.example            # environment variable template
├── README.md
└── backend/
    ├── requirements.txt
    ├── config.py           # .env loader shared by all modules
    ├── main.py             # FastAPI: /health, /ingest, /evaluate (+ /analytics/{ticker}, /documents/{ticker})
    ├── schemas.py          # Pydantic inputs & structured output
    ├── analytics.py        # Pillar 1
    ├── ingestion.py        # Pillar 2
    └── agent.py            # Pillar 3 + LangChain agent
```

## Setup

### 1. Environment

```powershell
Copy-Item .env.example .env
```

At minimum, set `OPENAI_API_KEY`. `TAVILY_API_KEY` is optional; without it, news comes from `yfinance`. Tavily has a free tier at https://tavily.com.

### 2. Backend (FastAPI)

Requires Python 3.10–3.12.

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\Activate.ps1
```

```powershell
pip install -r backend\requirements.txt
```

```powershell
cd backend; uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Open Swagger UI at http://localhost:8000/docs

> **Why `--host 0.0.0.0`?** The n8n container reaches the backend through `host.docker.internal`. On Docker Desktop those connections do not arrive from `127.0.0.1`, so uvicorn must listen on all interfaces. For purely local testing, `uvicorn main:app --reload` is enough.

### 3. n8n (Docker)

```powershell
docker compose up -d
```

Open http://localhost:5678 and create the owner account. n8n data is persisted in the `n8n_capstone_data` volume.

Inside n8n, call the backend at **`http://host.docker.internal:8000`**, not `localhost` (inside the container, `localhost` is the container itself). The same URL is available as the expression `{{ $env.FASTAPI_BASE_URL }}`.

### 4. Cloudflare Tunnel (so Tally can reach the n8n webhook)

Tally.so lives on the internet while n8n runs on your machine. Expose port 5678 through a public tunnel:

```powershell
winget install --id Cloudflare.cloudflared
```

```powershell
cloudflared tunnel --url http://localhost:5678
```

Copy the `https://xxxx.trycloudflare.com` URL into `.env` as `WEBHOOK_URL=https://xxxx.trycloudflare.com/`, then recreate n8n:

```powershell
docker compose up -d --force-recreate
```

> A quick-tunnel URL changes every time `cloudflared` restarts. When it changes, update `WEBHOOK_URL`, recreate n8n and update the webhook URL in Tally. For a stable URL, use a *named tunnel* on your own Cloudflare domain.

## Testing via Swagger (`/docs`)

1. **`GET /health`**: confirm `openai_configured: true`.
2. **`GET /analytics/WMT`**: tests Pillar 1 only (no OpenAI cost).
3. **`POST /ingest`**: upload a 10-K PDF with `ticker=WMT`. Uploading the same file again returns `"status": "skipped_duplicate"`.
4. **`POST /evaluate`**:

```json
{
  "company_name": "Walmart Inc.",
  "ticker": "WMT",
  "evaluation_purpose": "Strategic Partnership",
  "deal_value": "$500,000"
}
```

From a terminal:

```powershell
curl.exe -X POST http://localhost:8000/ingest -F "file=@WMT_2026_10K.pdf" -F "ticker=WMT"
```

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/evaluate -ContentType "application/json" -Body '{"company_name":"Walmart Inc.","ticker":"WMT","evaluation_purpose":"Strategic Partnership","deal_value":500000}'
```

### `/evaluate` response shape

```json
{
  "company_name": "Walmart Inc.",
  "ticker": "WMT",
  "risk_level": "LOW",
  "risk_summary_reason": "…executive summary under 1000 characters…",
  "financial_metrics": { "ratios": { "current_ratio": 0.79, "debt_to_equity": 0.67, "...": "..." }, "flags": [] },
  "risk_breakdown": [
    "[Pillar 1 - Financials] …",
    "[Pillar 2 - Official Report] … (Report p.23, Risk Factors)",
    "[Pillar 3 - News] … (News: reuters.com, 2026-11-02)"
  ],
  "recommendation": "PROCEED_WITH_CONDITIONS",
  "recommended_conditions": ["…"],
  "evaluation_purpose": "Strategic Partnership",
  "deal_value": 500000.0,
  "generated_at": "2026-11-27T08:00:00+00:00",
  "model": "gpt-4.1-mini",
  "tools_used": ["search_financial_report(...)", "scan_recent_news(...)"]
}
```

## Technical Details

**Pillar 1: ratios & flags** (`analytics.py`)

| Ratio | Formula | Flag |
|---|---|---|
| Current Ratio | Current Assets / Current Liabilities | `< 1.0` → `LOW_LIQUIDITY` (MEDIUM) |
| Debt-to-Equity | Total Debt / Stockholders' Equity | `> 2.0` → `HIGH_LEVERAGE`; equity ≤ 0 → `NEGATIVE_EQUITY` |
| Operating Margin | Operating Income / Total Revenue | `< 0` → `OPERATING_LOSS`; `< 5%` → `THIN_OPERATING_MARGIN` |
| Free Cash Flow | Operating Cash Flow − \|CapEx\| | `< 0` → `NEGATIVE_FCF` |

Data comes from the latest annual statements (falling back to quarterly). Division by zero, revenue ≤ 0 and missing data produce `null` plus a `MISSING_DATA` flag instead of an error.

**Market signals & thresholds** (daily, computed in Python; *planned in the Workflow 1 pipeline, see `SPEC.md` §4.6*)

| Signal | Definition | Flag |
|---|---|---|
| 30-day return | Close today / close 30 days ago − 1 | `≤ -20%` → `PRICE_SHOCK` (HIGH) |
| 90-day max drawdown | Largest peak-to-trough fall over the last 90 days | `≤ -35%` → `DEEP_DRAWDOWN` (MEDIUM) |
| 30-day volatility | Annualised standard deviation of daily returns | `> 2 ×` its 1-year median → `VOLATILITY_SPIKE` (MEDIUM) |

New tickers backfill one year of daily prices so every signal can be computed from the first run. Only completed trading sessions are stored. A HIGH market flag opens a change event that sends the partner to a deep re-review.

**Pillar 2: ingestion** (`ingestion.py`)
- MD5 hash per file. Same ticker + same hash → `skipped_duplicate`, with no embedding cost.
- The new version is stored first and older chunks for the ticker are deleted afterwards, so a failed embedding run never loses the previous version.
- `pymupdf4llm` converts each page to Markdown (tables preserved).
- Sections are detected from `Item 1A`, `Item 7`, `Item 8`, etc. headings (10-K and 10-Q). Table-of-contents pages are detected so they do not mislabel sections.
- Parent = one section slice of one page (exact page citation); child = ~1000-character chunk that gets embedded. Search hits return the parent context.

**Agent** (`agent.py`)
- Phase 1: tool-calling loop (`bind_tools`) capped at `AGENT_MAX_ITERATIONS`. If the model skips a tool, the system calls it automatically so triangulation stays complete.
- Phase 2: `llm.with_structured_output(AgentAssessment)`. On validation failure (e.g. `PROCEED_WITH_CONDITIONS` with no conditions) the error is fed back to the model, up to 3 attempts.
- The system prompt is calibrated by `evaluation_purpose` (different risk lens) and `deal_value` (4 tolerance tiers).

**Observability:** set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env` to see tokens, cost and latency per run in LangSmith, with no code changes.

## MCP in n8n (optional)

In n8n, MCP servers can only be used as **tools of an AI Agent node**, not as regular workflow nodes. For deterministic steps (writing to Notion, uploading to Drive, sending Gmail), n8n's built-in nodes are simpler and more reliable. MCP fits when you add an AI Agent inside n8n, for example to draft the approval email or answer follow-up questions from a reviewer.

There are three ways to connect one:

| Option | When to use | Setup |
|---|---|---|
| **MCP Client Tool** (built-in node) | The MCP server exposes an HTTP/SSE endpoint (remote MCP) | AI Agent → *Tools* → **MCP Client Tool**, set the SSE/HTTP endpoint and credentials |
| **`n8n-nodes-mcp` community node** | A stdio-based MCP server (`npx ...`) run directly inside the n8n container | n8n → **Settings → Community Nodes → Install** → `n8n-nodes-mcp`. Credentials: *Command* `npx`, *Arguments* `-y <mcp-package>`, *Environment* `API_KEY=...` |
| **`mcp-gateway` service** (commented-out example in `docker-compose.yml`) | A stdio MCP server you want to reach through the built-in MCP Client Tool | Uncomment the service, replace the `--stdio` command, run `docker compose up -d`, then use `http://mcp-gateway:8001/sse` in n8n |

Notes:
- Community nodes are stored in the `n8n_capstone_data` volume, so they survive container restarts. `N8N_REINSTALL_MISSING_PACKAGES=true` reinstalls them automatically when the image is updated.
- MCP API keys are passed to the n8n container from `.env` (`TAVILY_API_KEY`, `NOTION_API_KEY`) and can be read in n8n as `{{ $env.NOTION_API_KEY }}`. Add more variables to `docker-compose.yml` the same way.
- From inside the n8n container, other compose services are addressed by service name (`http://mcp-gateway:8001`), not `localhost`.

## n8n Workflow Blueprint

**Workflow 1: Submission & Evaluation**
1. **Tally Trigger** (or Webhook): receives `company_name`, `ticker`, `evaluation_purpose`, `deal_value` and the PDF file URL.
2. **Notion → Create Page**: log the submission with status `Processing`.
3. **HTTP Request (GET)**: download the PDF from the Tally URL (Response Format: *File*).
4. **Google Drive → Upload**: archive the PDF.
5. **HTTP Request (POST)** `{{ $env.FASTAPI_BASE_URL }}/ingest`: *Form-Data* body, `file` = binary field `data`, `ticker` = `{{ $json.ticker }}`. Timeout ≥ 300 s.
6. **HTTP Request (POST)** `{{ $env.FASTAPI_BASE_URL }}/evaluate`: JSON body. Timeout ≥ 300 s, enable *Retry On Fail*.
7. **Gmail → Send and Wait for Response**: HTML email with `risk_level`, `risk_summary_reason`, `risk_breakdown` and `recommended_conditions`, offering Proceed / Proceed with Conditions / Do Not Proceed.
8. **Notion → Update Page**: store the final decision, AI reasoning, conditions, reviewer and timestamp. Then **Gmail** notifies the requester.
9. **Error Trigger workflow**: set the Notion status to `Failed` and send an alert.

**Suggested Notion columns:** Company, Ticker, Purpose, Deal Value, Status (Processing / Awaiting Approval / Decided / Failed), AI Risk Level, AI Recommendation, AI Summary, Conditions, Final Decision, Reviewer, Decided At, Report JSON.

## Troubleshooting

| Symptom | Fix |
|---|---|
| n8n gets `ECONNREFUSED` from the backend | Run uvicorn with `--host 0.0.0.0`, use `http://host.docker.internal:8000`, and allow port 8000 in Windows Firewall |
| `/evaluate` returns 404 | yfinance does not recognise the ticker. Try `GET /analytics/{ticker}` |
| `/evaluate` returns 503 | `OPENAI_API_KEY` is empty, or you hit a rate limit / quota |
| `/ingest` returns 422 "no extractable text" | The PDF is a scanned image. Run OCR first |
| No Pillar 2 evidence in the report | The ticker has not been ingested yet. Check `GET /documents/{ticker}` |
| The model rejects `temperature` | Leave `OPENAI_TEMPERATURE=` empty in `.env` |
| Reset the vector store | Stop uvicorn and delete the `backend/chroma_db` folder |
