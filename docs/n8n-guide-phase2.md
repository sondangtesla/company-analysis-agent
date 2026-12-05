# n8n Guide, Phase 2: WF-B Daily Pipeline, WF-A Intake, WF-D Errors

Node-by-node guide for the three workflows of steps 2.11–2.13 (`implementation/step_fase2.md`). Build them in the n8n UI at `http://localhost:5678`, then export each one to `n8n/workflows/` for review.

Build order: **WF-D first** (the other two point to it as their error workflow), then WF-B, then WF-A.

## Quick path: import the prepared workflows

Ready-made drafts are in `n8n/workflows/` (`wf_d_errors.json`, `wf_b_daily_pipeline.json`, `wf_a_intake.json`). They contain no credentials and no spreadsheet IDs. After §0 below:

1. n8n → **Workflows → Create Workflow → ⋯ → Import from File**, choose the file. Repeat for each file, WF-D first.
2. Follow the yellow **Setup notes** sticky note in each workflow:
   - select the credentials (Header Auth `FastAPI secret`, Gmail, Google Sheets, Google Sheets Trigger);
   - in WF-A pick the spreadsheet and tab in the two triggers, the two Read nodes and the two Write back nodes, and check *Column to match on* = `row_number` in the Write back nodes;
   - **Settings → Error Workflow** = `WF-D Errors` in WF-B and WF-A.
3. Save, run the **Verify** steps of each section below, then activate.
4. Export the adjusted workflows back to the same files (⋯ → Download) so the review sees what really runs.

The drafts use only native nodes (no Code node), following the rule "native nodes for fixed steps; a Code node only when no native node can do it". The Google Sheets Trigger needs its own credential type (*Google Sheets Trigger OAuth2 API*).

The sections below describe every node, for building by hand or for understanding the drafts.

## 0. Preparation

### 0.1 Stack and `.env`

Add the Phase 2 variables to `.env` (see `.env.example`):

| Variable | Value |
|---|---|
| `WEBHOOK_SHARED_SECRET` | a long random string, e.g. the output of `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `DIGEST_RECIPIENT` | the email address that receives digests and error alerts |
| `N8N_REVIEW_WEBHOOK_URL` | leave the example value; WF-C (Phase 3) defines the real path |
| `DASHBOARD_BASE_URL` | `http://localhost:3000` |

Remove the old `NOTION_API_KEY`, `CHROMA_*`, `AGENT_MAX_ITERATIONS`, `OPENAI_MODEL` and `OPENAI_TEMPERATURE` lines if they are still there (they are no longer read).

Rebuild and restart, then apply migration 005:

```powershell
docker compose up -d --build
docker compose run --rm api python -m migrate
```

Check `http://localhost:8000/health`: `webhook_secret_configured` must be `true`.

### 0.2 Credentials in n8n (Settings → Credentials → Add credential)

| Credential | Type | Fields |
|---|---|---|
| `FastAPI secret` | **Header Auth** | Name `X-Webhook-Secret`, Value = the `WEBHOOK_SHARED_SECRET` value |
| `Google Sheets` | Google Sheets OAuth2 API | your Google account |
| `Gmail` | Gmail OAuth2 API | your Google account |

Every HTTP Request node that **writes** to FastAPI uses *Authentication: Generic Credential Type → Header Auth → FastAPI secret*. GET requests need no credential.

Base URL inside n8n: `{{ $env.FASTAPI_BASE_URL }}` (= `http://api:8000`).

### 0.3 Intake spreadsheet

One spreadsheet with two tabs:

- `watchlist_intake`, header exactly as `SPEC.md` §4.1: `ticker, company_name, relationship_status, evaluation_purpose, deal_value, report_location, analysis_modules, intake_status, intake_message, processed_at`.
- `relationship_assessment`: import `n8n/templates/relationship_assessment_template.csv` as described in `docs/guide-relationship-assessment-sheet.md`.

---

## 1. WF-D Errors (step 2.13)

Name: `WF-D Errors`.

| # | Node | Settings |
|---|---|---|
| 1 | **Error Trigger** | none |
| 2 | **Gmail** `Send alert` | Send; To `{{ $env.DIGEST_RECIPIENT }}`; Subject `[n8n error] {{ $json.workflow.name }} failed at {{ $json.execution.lastNodeExecuted }}`; Email Type *HTML*; Message with workflow, node, `{{ $json.execution.error.message }}` and a link to `{{ $json.execution.url }}`; Options → Append n8n Attribution off |

The WF-C branch (`POST /reviews/{batch_id}/status` with `{"status": "failed", "error_message": ...}`) is added in Phase 3, when WF-C exists and we know where its `batch_id` can be read.

**Verify:** error workflows fire only for production executions, not for runs started with the editor's **Execute workflow** button. Build a throw-away workflow (Schedule Trigger every minute → Stop and Error with message `test`), set its *Settings → Error Workflow* to `WF-D Errors`, activate it, wait for one alert email, then deactivate and delete it.

---

## 2. WF-B Daily Pipeline (step 2.11, D1.15, D2.18)

Name: `WF-B Daily pipeline`. Settings → Error Workflow: `WF-D Errors`. Timezone `Asia/Jakarta` (workflow setting and docker compose).

| # | Node | Settings |
|---|---|---|
| 1 | **Schedule Trigger** `Every weekday 18:00` | Cron `0 18 * * 1-5` |
| 1b | **Manual Trigger** `Manual run` | for on-demand runs |
| 2 | **HTTP Request** `Start run` | POST `{{ $env.FASTAPI_BASE_URL }}/pipeline/run`; Header Auth `FastAPI secret`; Body JSON `{"trigger": "schedule"}`; Options → Response: *Include Response Headers and Status* on, *Never Error* on |
| 3 | **IF** `Run accepted?` | `{{ $json.statusCode }}` = 202 **or** = 409; false → node 3b |
| 3b | **Stop and Error** `Start failed` | `POST /pipeline/run returned {{ $json.statusCode }}: ...` |
| 4 | **Edit Fields (Set)** `Run info` | `run_id` = `{{ $json.body.run_id }}`; `joined_existing_run` = `{{ $json.statusCode === 409 }}`; `started_at` = `{{ $now.toMillis() }}` |
| 5 | **Wait** `Wait 30 s` | 30 seconds |
| 6 | **HTTP Request** `Get run` | GET `{{ $env.FASTAPI_BASE_URL }}/pipeline/runs/{{ $('Run info').first().json.run_id }}` |
| 7 | **Switch** `Run status` | Rules on `{{ $json.status }}`: `succeeded`, `partial`, `failed`; Fallback Output *Extra Output* named `still running` |
| 8 | **No Operation** `Done` | outputs `succeeded` and `partial` |
| 9 | **Stop and Error** `Run failed` | output `failed` |
| 10 | **IF** `Timed out?` | output `still running`: `{{ $now.toMillis() - $('Run info').first().json.started_at }}` > 1800000; true → **Stop and Error** `Run timed out`; false → back to `Wait 30 s` |

A 409 means a run is already active; `Run info` takes its `run_id` from the 409 body and the loop waits for that run (D2.18). `partial` (some tickers failed, the rest stored) counts as done; connect it to `Run failed` instead if you want an alert.

**Verify:** run it with `Manual run`: the loop ends in `Done` with `succeeded` within a minute when nothing is new. Start a run from the cheatsheet first and then the workflow: it joins the running one (409 path). Save and activate.

---

## 3. WF-A Intake (step 2.12, D2.17, D2.20–D2.22)

Name: `WF-A Intake`. Settings → Error Workflow: `WF-D Errors`. Two branches with the same shape: watchlist rows and relationship-assessment rows.

### 3.1 Branch A: `watchlist_intake`

| # | Node | Settings |
|---|---|---|
| A1 | **Google Sheets Trigger** `Watchlist changed` | Poll every minute; spreadsheet + tab `watchlist_intake`; Trigger On *Row Added or Updated*; Columns to Watch: the seven user columns (**not** `intake_status`, `intake_message`, `processed_at`, otherwise the write-back triggers the workflow again) |
| A1b | **Manual Trigger** `Manual run` → **Google Sheets** `Read watchlist tab` | *Get Row(s)* from `watchlist_intake` |
| A1c | **Filter** `Unprocessed watchlist rows` | `ticker` is not empty **and** `processed_at` is empty |
| A2 | **Edit Fields (Set)** `Add sheet_row (watchlist)` | `sheet_row` = `{{ $json.row_number }}`, *Include Other Input Fields* on |
| A3 | **Aggregate** `Collect watchlist rows` | *All Item Data* into field `rows` (one request for all rows) |
| A4 | **HTTP Request** `POST /watchlist` | POST `{{ $env.FASTAPI_BASE_URL }}/watchlist`; Header Auth; Body `{{ JSON.stringify({ rows: $json.rows }) }}` |
| A5 | **Split Out** `Watchlist results` | field `results` (one item per sheet row) |
| A6 | **Edit Fields (Set)** `Watchlist write-back fields` | `row_number` = `{{ $json.sheet_row }}`, `intake_status`, `intake_message`, `processed_at` = `{{ $now.toISO() }}` (only these four fields) |
| A7 | **Google Sheets** `Write back watchlist` | *Update Row* on `watchlist_intake`; Map Automatically; Column to match on `row_number` |
| A8 | **Edit Fields (Set)** `New tickers` | from A4: `tickers` (array) = `{{ $json.results.filter(r => r.intake_status === 'added').map(r => r.ticker) }}` |
| A9 | **IF** `Any new ticker?` | `{{ $json.tickers.length }}` > 0 |
| A10 | **HTTP Request** `Run pipeline for new tickers` | POST `/pipeline/run`; Header Auth; Body `{{ JSON.stringify({ trigger: 'intake', tickers: $json.tickers }) }}`; *Never Error* on (a 409 means a run is active; the next daily run picks the tickers up) |

The API ignores the extra sheet columns (`row_number`, `intake_status`, ...) and treats empty cells as missing values.

### 3.2 Branch B: `relationship_assessment`

Same nodes, named `... (assessment)` / `... assessment ...`: trigger `Assessment changed` (Columns to Watch: `ticker, period, payment_timeliness, delivery_quality, incident_count, previous_conditions_met, notes, assessor`), `Read assessment tab` + Filter for the manual run, Set `sheet_row`, Aggregate, **POST `/relationship-assessments`**, Split Out `results`, Set the four write-back fields, Update Row on `relationship_assessment`. No pipeline run after an assessment: FastAPI opens the `relationship_concern` event directly.

**Note on edits:** editing a user column of a processed row triggers the workflow again. For the watchlist this updates the row (idempotent). For assessments it stores a **new** assessment (append-only, D2.20), and a poor row opens another event. Prefer adding a new row over editing an old one.

**Verify (step 2.12):**
1. Add a row `BBCA` (candidate) to `watchlist_intake`: within a minute it reads `added`, and a pipeline run starts.
2. Add a row `XXXX`: `invalid_ticker`.
3. Import the three template rows in `relationship_assessment`: EXCL and JSMR `added` with an event in the message, TLKM `added`; then add a row for `AKRA` (a candidate): `error`.
4. `GET /watchlist`: EXCL suggests `L1,L2,L3`, JSMR `L1,L2`.
5. Save and activate.

---

## 4. Hand-in for review

Export the three workflows (⋯ → Download) to:

- `n8n/workflows/wf_d_errors.json`
- `n8n/workflows/wf_b_daily_pipeline.json`
- `n8n/workflows/wf_a_intake.json`

Credentials are not included in exports; check the files contain no secret before committing. I review the JSON and record the notes in the phase report.
