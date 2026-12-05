# Command Cheatsheet

Commands used in this project, for Windows PowerShell. Run them from the project root (`company-analysis-agent/`) unless a step says `cd backend`.

## Docker (n8n + API)

| Task | Command |
|---|---|
| Start both services | `docker compose up -d` |
| Rebuild the API image (after `requirements.txt` changes) | `docker compose up -d --build` |
| Show status | `docker compose ps` |
| Follow API logs | `docker compose logs -f api` |
| Follow n8n logs | `docker compose logs -f n8n` |
| Restart the API | `docker compose restart api` |
| Stop everything | `docker compose down` |

Code changes in `backend/` reload the API automatically; no rebuild needed.

## Health

| Task | Command |
|---|---|
| From the laptop | open http://localhost:8000/health or `Invoke-RestMethod http://localhost:8000/health` |
| From inside n8n | `docker exec n8n_capstone wget -qO- http://api:8000/health` |
| API docs (Swagger) | http://localhost:8000/docs |
| n8n UI | http://localhost:5678 |

Healthy answer: `"status": "ok", "database": true`.

## Database

| Task | Command |
|---|---|
| Apply migrations (main DB) | `docker compose run --rm api python -m migrate` |
| Apply migrations (test branch) | `docker compose run --rm api python -m migrate --database-url "<TEST_DATABASE_URL>"` |
| Load the seed watchlist | `docker compose run --rm api python -m seed.load_seed` |

Migrations and the seed loader are safe to run again: applied files are skipped and existing tickers are updated.

## Pipeline

Start a run for the whole watchlist:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/pipeline/run -ContentType "application/json" -Body '{}'
```

Only some tickers, re-fetching statements even if they are fresh:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/pipeline/run -ContentType "application/json" -Body '{"tickers": ["TLKM", "AKRA"], "force_refresh": true}'
```

Check a run (use the `run_id` returned above):

```powershell
Invoke-RestMethod http://localhost:8000/pipeline/runs/<run_id> | ConvertTo-Json -Depth 6
```

A `409` answer means another run is still active; its `run_id` is in the answer.

## Watchlist and companies

| Task | Command |
|---|---|
| List the watchlist with scores and suggestions | `Invoke-RestMethod http://localhost:8000/watchlist \| Format-Table ticker, total_score, band, risk_signal, suggested_modules` |
| One company in full | `Invoke-RestMethod http://localhost:8000/companies/TLKM \| ConvertTo-Json -Depth 4` |

Add or update a ticker (same body n8n sends from the sheet):

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/watchlist -ContentType "application/json" -Body '{"rows": [{"ticker": "AKRA", "company_name": "PT AKR Corporindo Tbk", "relationship_status": "candidate", "evaluation_purpose": "Strategic Partnership", "deal_value": 100000000000}]}'
```

## Tests

| Task | Command |
|---|---|
| Unit tests (no database) | `cd backend; ..\.venv\Scripts\python.exe -m pytest` |
| Integration tests (Neon test branch) | `cd backend; ..\.venv\Scripts\python.exe -m pytest -m integration` |
| Unit tests inside Docker | `docker compose run --rm api pytest` |
| One test file, verbose | `cd backend; ..\.venv\Scripts\python.exe -m pytest tests/test_gold_scores.py -v` |

Integration tests empty every table of `TEST_DATABASE_URL`; never point it at the main database.

## Local Python environment

| Task | Command |
|---|---|
| Install dependencies | `.venv\Scripts\python.exe -m pip install -r backend\requirements.txt` |
| Run the API without Docker | `cd backend; ..\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000` |

Stop the Docker `api` service first, because both use port 8000.

## Git

| Task | Command |
|---|---|
| What changed | `git status` |
| History | `git log --oneline` |
| Diff of unstaged changes | `git diff` |
