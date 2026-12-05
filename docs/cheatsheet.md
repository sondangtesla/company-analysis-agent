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

Write endpoints called by n8n need the shared secret (D2.13). Run these two lines once per PowerShell window, from the project root; they read the secret from `.env`, so nothing is copied by hand:

```powershell
$secret = (Select-String -Path .env -Pattern '^WEBHOOK_SHARED_SECRET=(.*)$').Matches[0].Groups[1].Value.Trim()
```

```powershell
$h = @{ "X-Webhook-Secret" = $secret }
```

A `401` means `$h` is missing in this window or holds a different value; a `503` means `.env` has no secret or the containers were not restarted after editing it.

Start a run for the whole watchlist:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/pipeline/run -Headers $h -ContentType "application/json" -Body '{}'
```

Only some tickers, re-fetching statements even if they are fresh:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/pipeline/run -Headers $h -ContentType "application/json" -Body '{"tickers": ["TLKM", "AKRA"], "force_refresh": true}'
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
Invoke-RestMethod -Method Post http://localhost:8000/watchlist -Headers $h -ContentType "application/json" -Body '{"rows": [{"ticker": "AKRA", "company_name": "PT AKR Corporindo Tbk", "relationship_status": "candidate", "evaluation_purpose": "Strategic Partnership", "deal_value": 100000000000}]}'
```

## Relationship assessments and reviews

Add an assessment row (same body n8n sends from the `relationship_assessment` tab):

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/relationship-assessments -Headers $h -ContentType "application/json" -Body '{"rows": [{"ticker": "EXCL", "period": "2026Q4", "payment_timeliness": 2, "delivery_quality": 3, "incident_count": 3, "previous_conditions_met": "no", "assessor": "Partnership Team"}]}'
```

| Task | Command |
|---|---|
| Start a review batch (dashboard call, no secret) | `Invoke-RestMethod -Method Post http://localhost:8000/reviews -ContentType "application/json" -Body '{"items": [{"ticker": "EXCL", "modules": ["L1","L2"]}]}'` |
| List batches | `Invoke-RestMethod http://localhost:8000/reviews \| Format-Table batch_id, status, tickers` |
| One batch (items, digest once finished) | `Invoke-RestMethod http://localhost:8000/reviews/<batch_id> \| ConvertTo-Json -Depth 6` |
| Re-send a queued batch to n8n | `Invoke-RestMethod -Method Post http://localhost:8000/reviews/<batch_id>/dispatch` |
| One report | `Invoke-RestMethod http://localhost:8000/reviews/items/<review_id> \| ConvertTo-Json -Depth 6` |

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
| Staged diff (what will be committed) | `git diff --staged --stat` |

### Commit routine

Run from the project root. `.env`, `.venv/` and `__pycache__/` are ignored by `.gitignore`; still read the file list before committing.

1. Check what changed (new files show as `??`, deleted ones as `D`):

```powershell
git status --short
```

2. Stage everything (new, changed and deleted files):

```powershell
git add -A
```

3. Check the staged list; no `.env`, keys or exported credentials may appear:

```powershell
git diff --staged --stat
```

4. Commit with a short title and an optional body. Use a single-quoted here-string; the closing `'@` must start at column 0:

```powershell
git commit -m @'
Phase 2: short title of the change

- first point
- second point
'@
```

5. Confirm:

```powershell
git log --oneline -3
```

To unstage a file added by mistake: `git restore --staged <path>`. To change the message of the last commit (not pushed yet): `git commit --amend`.
