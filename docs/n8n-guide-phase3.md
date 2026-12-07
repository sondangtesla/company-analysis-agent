# n8n Guide, Phase 3: Review Workflow (C1, C2, C3, WF-C)

Node-by-node guide for the review workflow of `implementation/step_fase3.md` (steps 3.3–3.6). Each sub-workflow is delivered as an importable draft in `n8n/workflows/`; the prompt texts are in `n8n/prompts/` (the drafts already contain them). Build order: **C1 → C2 → C3 → WF-C** (WF-C calls the other three), then the WF-C branch of WF-D.

Sections: §1 credentials, §2 C1, §3 C2, §4 C3, §5 WF-C, §6 the WF-C branch of WF-D, §7 the end-to-end test.

## 0. Preparation

1. Migration 006 applied to Neon main and the `api` container rebuilt (`docker compose up -d --build`, then `docker compose run --rm api python -m migrate`).
2. `.env`: `OPENAI_API_KEY` filled (FastAPI embeds every L2/L3 insight; without it `web-research` answers 503). `TAVILY_API_KEY` and `GEMINI_API_KEY` are no longer read from `.env` (D3.17): remove them if they are still there, then `docker compose up -d` so n8n picks up the changed environment.
3. Google OAuth app (D3.16): Google Cloud Console → *Google Auth Platform → Audience* → **Publish app** (*In production*). Publishing an External app with Gmail/Drive scopes requires on the *Branding* page: app name, support email, developer contact, **application home page** and **privacy policy link**, whose domain is listed under *Authorized domains*. Both pages are hosted on a personal GitHub Pages site (`<username>.github.io`, outside this repository). No verification is needed for your own account; at sign-in click *Advanced → Go to … (unsafe)*. Then reconnect the existing Google credentials in n8n once, so they receive a non-expiring refresh token.

## 1. Credentials (Settings → Credentials → Add credential)

| Credential | Type | Fields | Used in |
|---|---|---|---|
| `OpenAI` | OpenAI API | API key (platform.openai.com) | C1 and C3 chat models |
| `Tavily` | **Header Auth** | Name `Authorization` (the header name, exactly this word; the credential's title is set at the top left), Value `Bearer tvly-...` (app.tavily.com) | C1 `tavily_search` |
| `Gemini` | Google Gemini (PaLM) API | API key (aistudio.google.com) | C2 `Analyze report` |
| `Gemini Notebook` | **OAuth2 API** (generic) | see §3.1 | C2 notebook nodes |
| `Google Drive` | Google Drive OAuth2 API | Client ID and secret of the Google OAuth client, then *Sign in with Google* | C2 Drive nodes |
| `FastAPI secret` | Header Auth | exists since Phase 2 | every write call to FastAPI, MCP |
| `Gmail` | Gmail OAuth2 API | exists since Phase 2 | WF-C digest (part G) |

Exports keep only the credential names and IDs, never the values.

---

## 2. C1 Web research (step 3.3, D3.2, D3.6, D3.12–D3.14)

File: `n8n/workflows/c1_web_research.json`. Name: `C1 Web research`. Called by WF-C once per item that has L2.

### 2.1 Import

1. **Workflows → Create Workflow → ⋯ → Import from File** → `c1_web_research.json`.
2. Select the credentials as in the yellow note: `OpenAI` (OpenAI Chat Model), `Tavily` (tavily_search), `FastAPI secret` (POST web-research, POST failure). **Check `tavily_search`:** on import n8n fills every Header Auth slot with the first existing Header Auth credential, usually `FastAPI secret`. Running the tool with it would send the FastAPI secret to api.tavily.com; switch it to `Tavily` before the first run.
3. **Settings → Error Workflow** = `WF-D Errors`. Save. A sub-workflow needs no Publish; WF-C calls the saved version.

### 2.2 Nodes

| # | Node | Settings |
|---|---|---|
| 1 | **Execute Workflow Trigger** `When called by WF-C` | Input data mode *Define using fields*: `review_id`, `ticker`, `company_name`, `review_type`, `evaluation_purpose`, `deal_value` (any), `trigger_reason` |
| 2 | **Edit Fields (Set)** `First attempt` | `attempt` = 1, `validation_errors` = "", `previous_output` = "" |
| 3 | **Edit Fields (Set)** `Build prompt` | `prompt` = user message of `n8n/prompts/web_research.md`, plus the retry block when `attempt > 1`; *Include Other Input Fields* on |
| 4 | **AI Agent** `Web research agent` (v3.1) | Source for prompt *Define below*: `{{ $json.prompt }}`; Options → System Message = system message of the prompt file; Max Iterations 10. Settings → *Retry On Fail* (2 tries, 5 s) and *On Error: Continue (using error output)* |
| 4a | **OpenAI Chat Model** | `gpt-6.1-sol` (D3.2 deviation: `gpt-4.1-mini` is not available to the API key), no Sampling Temperature (the model rejects it), timeout 120 s, max retries 2 |
| 4b | **HTTP Request Tool** `tavily_search` | POST `https://api.tavily.com/search`, Header Auth `Tavily`; JSON body: `query` from `$fromAI('query', ...)`, `topic` news, `days` 60, `max_results` 10, `search_depth` basic (D3.6); *Optimize Response* on: JSON, field `results`, only `url,title,content,published_date,score`; tool description set manually. The agent sees the tool by its node name, which the system message uses |
| 5 | **HTTP Request** `POST web-research` | POST `{{ $env.FASTAPI_BASE_URL }}/reviews/items/{{ review_id }}/web-research`; Header Auth `FastAPI secret`; Body *Raw*, content type `application/json`, body `{{ $json.output }}` (the agent text as is; FastAPI strips a code fence, D3.13); Response: *Include Response Headers and Status* and *Never Error* on; timeout 120 s |
| 6 | **Switch** `Result` | `statusCode` = 200 → `stored`; = 422 → `invalid`; fallback `other error` |
| 7 | **Edit Fields (Set)** `Return stored` | `status` = stored, `review_id`, `attempts`, `insights_stored`, `articles_stored` (the item returned to WF-C) |
| 8 | **IF** `Attempts left?` | `$('Build prompt').item.json.attempt` < 3 |
| 9 | **Edit Fields (Set)** `Next attempt` | `attempt` + 1, `validation_errors` = the 422 `detail` as JSON text, `previous_output` = the rejected agent output → back to `Build prompt` |
| 10 | **Edit Fields (Set)** `Validation failed` | from `Attempts left?` false and from `other error`: `error_message` = HTTP status + detail (max 3500 chars), `attempts` |
| 10b | **Edit Fields (Set)** `Agent error` | from the agent's error output: `error_message`, `attempts` |
| 11 | **HTTP Request** `POST failure` | POST `.../reviews/items/{{ review_id }}/failure`; JSON `{error_message, step: "web_research", attempts}`; *Never Error* on (D3.14) |
| 12 | **Edit Fields (Set)** `Return failed` | `status` = failed, `review_id`, `failure_response`, `failure_recorded` (true when FastAPI answered 200) |

WF-C reads `status` from the returned item: `stored` → continue with C2/C3; `failed` → skip the item's C3 (D3.14). C1 does not post `llm_usage` yet; that is checked in part H.

### 2.3 Verify (step 3.3)

1. Have GOTO on the watchlist (WF-A, or `POST /watchlist`) with price history.
2. Create a batch with L2 only. WF-C does not exist yet, so the webhook call fails and the batch stays `queued`, which is fine: queued items accept module outputs. Note the `review_id`:

   ```powershell
   Invoke-RestMethod -Method Post http://localhost:8000/reviews -ContentType "application/json" -Body '{"items": [{"ticker": "GOTO", "modules": ["L2"]}]}' | ConvertTo-Json -Depth 5
   ```

3. In C1 open `When called by WF-C` → **Pin data** (or *Edit Output*) and paste, with your `review_id`:

   ```json
   [{"review_id": "<review_id>", "ticker": "GOTO.JK", "company_name": "PT GoTo Gojek Tokopedia Tbk", "review_type": "candidate", "evaluation_purpose": "Strategic Partnership", "deal_value": 50000000000, "trigger_reason": "new_candidate"}]
   ```

   Use the `review_type`, `trigger_reason` and company data of the created item (`GET /reviews/<batch_id>`).
4. **Execute workflow**. Expected: 2–4 `tavily_search` calls, `POST web-research` 200, `Return stored` with `insights_stored` ≥ 3. A 422 on the first attempt that succeeds on the second is also a pass (acceptance criterion 3); note it.
5. Check the stored result: `Invoke-RestMethod http://localhost:8000/reviews/items/<review_id> | ConvertTo-Json -Depth 6`: `articles` with `return_t1` / `abnormal_return_t1` filled for dated articles, `insights` with module `L2`.
6. Forced failure (optional now, required for criterion 3 later): in `Build prompt` temporarily append `Return an empty JSON object {}.` to the prompt and run again with a **new** batch: three 422 answers, then `POST failure` 200 and the item `failed`. Remove the line afterwards.
7. Keep the GOTO batch of step 2 open; it is reused for C3 in part F (or close it with `POST /reviews/<batch_id>/status` `{"status": "failed"}` from the cheatsheet).
8. Export the workflow (⋯ → Download) to `n8n/workflows/c1_web_research.json`.

**Things to report back:** the number of searches, any 422 and its message, the execution time, and whether the agent output needed the code-fence stripping (visible when the output in the agent node starts with ```` ``` ````).

---

## 3. C2 Document analysis (step 3.4, D3.1, D3.5, D3.7, D3.14, D3.18–D3.22)

File: `n8n/workflows/c2_document_analysis.json`. Name: `C2 Document analysis`. Called by WF-C once per item that has L3.

### 3.1 Preparation (once)

1. **Google account.** The Gemini Notebook API (Public Preview) works only for a **personal** Google account (`@gmail.com`); a Workspace account gets `403 WORKSPACE_ACCOUNT_NOT_SUPPORTED`. Sign in once at notebook.google.com with that account, otherwise the API answers `404 Account not found`. With a Workspace account C2 still runs, without a notebook (D3.18).
2. **Google Cloud Console**, same project as the OAuth app:
   - *APIs & Services → Library*: enable **Google Drive API** and **Gemini Notebook API** (`notebook.googleapis.com`).
   - *Google Auth Platform → Data Access → Add or remove scopes*: add `https://www.googleapis.com/auth/drive.readonly` (or `.../auth/drive`) and `https://www.googleapis.com/auth/notebook`; Save.
3. **`.env`**: `GOOGLE_CLOUD_PROJECT=<project ID>` (the ID shown in the console project picker, not a secret), then `docker compose up -d`. The notebook calls send it as `x-goog-user-project`.
4. **Credentials** (§1), all with the Client ID and Client secret of the existing Google OAuth client; the redirect URL shown by n8n is the same as for the Gmail credential:
   - `Google Drive`: type *Google Drive OAuth2 API* → *Sign in with Google*.
   - `Gemini`: type *Google Gemini (PaLM) API*, API key from aistudio.google.com.
   - `Gemini Notebook`: type **OAuth2 API**: Grant Type *Authorization Code*; Authorization URL `https://accounts.google.com/o/oauth2/v2/auth`; Access Token URL `https://oauth2.googleapis.com/token`; Scope `https://www.googleapis.com/auth/notebook`; Auth URI Query Parameters `access_type=offline&prompt=consent`; Authentication *Body*. Save → *Connect my account* (*Advanced → Go to … (unsafe)*).

### 3.2 Import

1. **Import from File** → `c2_document_analysis.json`.
2. Credentials (check each node; n8n fills Header Auth slots with the first match):

   | Node | Credential |
   |---|---|
   | `get_review_context`, `get_module_results`, `POST document-analysis`, `POST failure` | `FastAPI secret` |
   | `Newest PDF in folder`, `File metadata`, `Download PDF` | `Google Drive` |
   | `Analyze report` | `Gemini`; then pick the **Model** from the list (Flash class, D3.1) |
   | `Create notebook`, `Upload PDF to notebook`, `Add findings to notebook` | `Gemini Notebook` |

3. **Settings → Error Workflow** = `WF-D Errors`. Save.

### 3.3 Nodes

| # | Node | Settings |
|---|---|---|
| 1 | **Execute Workflow Trigger** `When called by WF-C` | same fields as C1 |
| 2–3 | **MCP Client** `get_review_context`, `get_module_results` | `{{ $env.FASTAPI_BASE_URL }}/mcp`, HTTP Streamable, Header Auth; tool by ID; JSON input `{review_id}` (D3.20). The first call freezes the gold snapshot that C3 reuses. Error output → `Input error` |
| 4 | **Edit Fields** `Context` | `report_location`, `folder_id` / `file_id` parsed from the Drive link (`/folders/<id>`, `/d/<id>`, `?id=<id>` or a bare ID), `gold_context`, `news_context` (L2 themes, tone, insights or `L2 was not selected.`), `notebook_title` = `<ticker> review <date>` (D3.7) |
| 5 | **Switch** `Location type` | empty → `no report`; folder → `folder`; file → `file`; other text → `unreadable link` |
| 6 | **Edit Fields** `Return no report` | `status` = `no_report`; C3 records the diligence gap |
| 7 | **HTTP Request** `Newest PDF in folder` | GET Drive `files` with `q` = folder, PDF, not trashed; `orderBy=modifiedTime desc`, `pageSize=1` (D3.5, D3.22) → **IF** `PDF found?` |
| 8 | **HTTP Request** `File metadata` | GET Drive `files/<id>` (`id,name,mimeType`) |
| 9 | **Edit Fields** `Report file` | `file_id`, `file_name` |
| 10 | **HTTP Request** `Create notebook` | POST `notebook.googleapis.com/v1/notebooks` `{display_name}`; *On Error: Continue* (D3.18) |
| 11 | **Edit Fields** `Notebook link` | `notebook_name` (`notebooks/<uuid>`), `notebook_error`, `notebook_url` (D3.19, see §3.4 step 5) |
| 12 | **Google Drive** `Download PDF` | File → Download, ID from `Report file`; binary field `data` |
| 13 | **HTTP Request** `Upload PDF to notebook` | POST `.../upload/v1/<notebook>/sources:upload?uploadType=media&source.displayName=<file>`; body *n8n Binary File* `data`, `Content-Type: application/pdf`; *On Error: Continue*. Runs before the analysis branch; the source is not polled (D3.21) |
| 14 | **Edit Fields** `First attempt` | `attempt` = 1 |
| 15 | **Edit Fields** `Build prompt` | `prompt` = instructions + input part of `n8n/prompts/document_analysis.md` (+ retry part when `attempt > 1`); binary field `data` = `{{ $('Download PDF').first().binary.data }}` so retries still carry the PDF |
| 16 | **Google Gemini** `Analyze report` | Document → Analyze, input *Binary* `data`, text `{{ $json.prompt }}`, **Simplify off** (keeps `usageMetadata`), Max Output Tokens 16384; Retry On Fail 5×, 30 s apart (Gemini answers 503 when overloaded); error output → `Gemini error` |
| 17 | **Edit Fields** `Read output` | `output_text` = text parts (thought parts skipped), code fence removed |
| 18 | **Edit Fields** `Build body` | the model JSON with `report_file_name`, `notebook_url` and `llm_usage` (Gemini tokens) put in front |
| 19 | **HTTP Request** `POST document-analysis` | raw body `{{ $json.body }}`; full response, never error |
| 20 | **Switch** `Result` | 200 → `Notebook created?`; 422 → `Attempts left?` (< 3) → `Next attempt` → `Build prompt`; other → `Validation failed` |
| 21 | **IF** `Notebook created?` → **HTTP Request** `Add findings to notebook` | POST `v1/<notebook>/sources` with one `text/markdown` source of the validated findings (D3.7); *On Error: Continue* |
| 22 | **Edit Fields** `Return stored` | `status` = stored, `attempts`, `insights_stored`, `report_file_name`, `notebook_url`, `notebook_error` |
| 23 | `Input error`, `Gemini error`, `Validation failed` → **HTTP Request** `POST failure` (step `document_analysis`) → `Return failed` | as in C1 (D3.14) |

WF-C reads `status`: `stored` or `no_report` → C3; `failed` → skip C3.

### 3.4 Verify (step 3.4)

1. Put an annual-report PDF of a test ticker in Drive (a folder with two PDFs tests D3.5). Put the folder or file link in the `report_location` column of the intake sheet and let WF-A sync it (or `POST /watchlist`, an upsert).
2. Create a batch with L3 (add L2 to also feed the news context; run C1 for it first), and copy the pin data as in §2.3, with the ticker you use:

   ```powershell
   $batch = Invoke-RestMethod -Method Post http://localhost:8000/reviews -ContentType "application/json" -Body '{"items": [{"ticker": "GOTO", "modules": ["L3"]}]}'
   $item = (Invoke-RestMethod "http://localhost:8000/reviews/$($batch.batch_id)").items[0]
   $pin = @(@{review_id = $item.review_id; ticker = $item.ticker; company_name = $item.company_name; review_type = $item.review_type; evaluation_purpose = $item.evaluation_purpose; deal_value = $item.deal_value; trigger_reason = $item.trigger_reason})
   ConvertTo-Json -InputObject $pin -Depth 3 | Set-Clipboard
   ```

3. Pin it on `When called by WF-C` and **Execute workflow** (a large PDF takes a few minutes). Expected: `Return stored`, `notebook_error` empty.
4. Check: `Invoke-RestMethod "http://localhost:8000/reviews/items/$($item.review_id)" | ConvertTo-Json -Depth 8`: `document_analysis` with three `figure_checks` (each with the yfinance comparison), `auditor_opinion`, `going_concern`, page numbers; `report_file_name`; `notebook_url`. Open two or three cited pages in the PDF to confirm the page numbers (the PDF viewer's page count).
5. **Notebook link (D3.19):** open notebook.google.com, open the new notebook `<ticker> review <date>` and compare the address bar with `notebook_url`. If it differs, change the expression in `Notebook link` to the pattern you see (tell me the pattern, without the ID). Check that the notebook has the PDF and the `L3 findings` source.
6. Without a report location: a batch for a ticker with an empty `report_location` → `Return no report`, nothing posted.
7. Export to `n8n/workflows/c2_document_analysis.json` (remove the pin data first).

**Things to report back:** execution time, `attempts`, any 422 message, whether the three figures matched, two checked page numbers, the notebook address pattern and any `notebook_error`.

---

## 4. C3 Synthesis (step 3.5, D3.2, D3.9, D3.13, D3.14)

File: `n8n/workflows/c3_synthesis.json`. Name: `C3 Synthesis`. Called by WF-C once per item, after C1/C2 (skipped when C1 or C2 returned `failed`).

### 4.1 Import

1. **Import from File** → `c3_synthesis.json`.
2. Credentials: `OpenAI` (OpenAI Chat Model, model `gpt-6.1-sol`, no Sampling Temperature); `FastAPI secret` (Python MCP tools, POST assessment, POST failure). Check `Python MCP tools`: it is a Header Auth slot.
3. **Settings → Error Workflow** = `WF-D Errors`. Save.

### 4.2 Nodes

Same shape as C1 (§2.2); the differences:

| # | Node | Settings |
|---|---|---|
| 3 | **Edit Fields** `Build prompt` | user message of `n8n/prompts/synthesis.md` (`review_id`, `ticker`), plus the retry block (which allows calling the tools again) |
| 4 | **AI Agent** `Synthesis agent` (v3.1) | System message of `synthesis.md`; Max Iterations 15 (four tools, `search_past_insights` once or twice); Retry On Fail 2×; error output |
| 4a | **OpenAI Chat Model** | `gpt-6.1-sol`, timeout 180 s, max retries 2 |
| 4b | **MCP Client Tool** `Python MCP tools` (v1.4) | `{{ $env.FASTAPI_BASE_URL }}/mcp`, HTTP Streamable, Header Auth `FastAPI secret`, Tools to include *All*: `get_review_context`, `get_module_results`, `search_past_insights`, `get_relationship_assessment` |
| 5 | **HTTP Request** `POST assessment` | raw body `{{ $json.output }}` to `/reviews/items/<review_id>/assessment`; FastAPI checks ticker, review type, modules and trigger reason against the item and requires `price_news_correlation` when L2 is selected (D3.9) |
| 7 | **Edit Fields** `Return stored` | `status` = stored, `attempts`, `batch_status` (the batch moves on once all items are finished), `report_url` |
| 11 | `POST failure` | step `synthesis` |

### 4.3 Verify (step 3.5)

1. Use the GOTO L3 item of the C2 test (§3.4): it holds the document analysis and is still open. Copy its pin data again if the PowerShell window was closed:

   ```powershell
   $b = (Invoke-RestMethod http://localhost:8000/reviews) | ForEach-Object { $_ } | Where-Object { $_.tickers -contains "GOTO.JK" -and $_.status -in "queued","collecting_evidence","running" } | Select-Object -First 1
   $item = (Invoke-RestMethod "http://localhost:8000/reviews/$($b.batch_id)").items[0]
   $pin = @(@{review_id = $item.review_id; ticker = $item.ticker; company_name = $item.company_name; review_type = $item.review_type; evaluation_purpose = $item.evaluation_purpose; deal_value = $item.deal_value; trigger_reason = $item.trigger_reason})
   ConvertTo-Json -InputObject $pin -Depth 3 | Set-Clipboard
   "review_id = $($item.review_id) | modules = $($item.modules -join ',') | item status = $($item.status)"
   ```

2. Pin it on `When called by WF-C` in C3 and **Execute workflow**. Expected: the agent calls `get_review_context` and `get_module_results` (visible in the agent's *Logs*), `POST assessment` 200, `Return stored`.
3. Check the report: `Invoke-RestMethod "http://localhost:8000/reviews/items/$($item.review_id)" | ConvertTo-Json -Depth 8`: `report` with `risk_level`, `recommendation` (candidate: PROCEED / PROCEED_WITH_CONDITIONS / DO_NOT_PROCEED), `headline`, `risk_summary_reason` citing report pages, `quant_analysis` null (L1 not selected), `gold`, `diligence_gaps`; item `completed`. Open `report_url` in the browser.
4. Optional, for D3.9: a batch with L2 (run C1 for it first), then C3: `price_news_correlation` names articles and abnormal returns.
5. Export to `n8n/workflows/c3_synthesis.json` (pin data removed).

**Things to report back:** the tools the agent called (and how often), any 422 message, execution time, `risk_level` and `recommendation` with one line on whether they fit the evidence, and whether the text cites report pages.

---

## 5. WF-C Review (step 3.6, D3.3, D3.4, D3.8, D3.10, D3.15, D3.23–D3.27)

File: `n8n/workflows/wf_c_review.json`. Name: **`WF-C Review`** (WF-D matches this exact name). Started by FastAPI (`POST /reviews` → `N8N_REVIEW_WEBHOOK_URL` = `http://n8n:5678/webhook/review`).

### 5.1 Import

1. **Import from File** → `wf_c_review.json`.
2. Credentials: `Review webhook` and every HTTP node → `FastAPI secret`; `Send digest and wait` → `Gmail` (the credential reconnected after publishing the OAuth app). **Check `Review webhook` in particular:** on import n8n filled it with `Tavily` (the first Header Auth credential), so FastAPI's call got `403 Forbidden` and `dispatched: false`. After changing a credential, Save **and Publish** again; the production webhook uses the published version.
3. `Run C1`, `Run C2`, `Run C3`: **Workflow** → pick `C1 Web research` / `C2 Document analysis` / `C3 Synthesis` from the list; under *Workflow Inputs* click **Refresh** if the fields do not show; each field keeps its expression `{{ $('Current item').first().json.<field> }}`.
4. **Settings → Error Workflow** = `WF-D Errors`. Save, then **Publish** (the production webhook only listens when the workflow is published).

### 5.2 Nodes

| # | Node | Settings |
|---|---|---|
| 1 | **Webhook** `Review webhook` | POST, path `review`, Header Auth `FastAPI secret`, Respond *Using 'Respond to Webhook' Node* |
| 2 | **Respond to Webhook** `Answer FastAPI` | JSON `{ executionId: $execution.id }` (D3.24); FastAPI stores it as `n8n_execution_id` |
| 3 | **HTTP Request** `Status collecting` | POST `/reviews/<batch_id>/status` `{status: collecting_evidence, n8n_execution_id}`; starts the 60-minute timeout (D3.8) |
| 4 | **HTTP Request** `Get batch` → **Split Out** `Split items` (`items`) → **Filter** `Open items` | only items not `completed` / `failed` (D3.26) |
| 5 | **Loop Over Items** | batch size 1: one item at a time (D3.3); output *done* → `Final batch`, output *loop* → `Current item` |
| 6 | **Edit Fields** `Current item` | passes the item through; the sub-workflow inputs read it |
| 7 | **IF** `Needs L2?` → **Execute Workflow** `Run C1` → **IF** `C1 failed?` | failed → back to the loop (no C2, no C3: D3.14, D3.25) |
| 8 | **IF** `Needs L3?` → `Run C2` → **IF** `C2 failed?` | `no_report` and `stored` continue; failed → back to the loop |
| 9 | **HTTP Request** `Status running` → `Run C3` → back to the loop | the status call is repeated per item; FastAPI ignores repeats |
| 10 | **HTTP Request** `Final batch` (*Execute Once*) → **IF** `Awaiting decision?` | `awaiting_decision` when at least one item completed; otherwise the workflow ends (D3.27) |
| 11 | **Edit Fields** `Digest email` | `subject`, `message` (text summary: needs decision, FYI, failed, automation note), `form` (JSON fields: the HTML digest as an `html` element, the checkbox *Setujui semua sesuai rekomendasi AI*, one required dropdown `<TICKER> keputusan` per item pre-filled with the AI recommendation and limited to the options of its review type, `Catatan`) (D3.23) |
| 12 | **HTTP Request** `POST email-sent` | right before sending (D3.10) |
| 13 | **Gmail** `Send digest and wait` | Send and Wait for Response, *Custom Form*, *Define Form* **Using JSON** = `{{ $('Digest email').first().json.form }}`; Limit Wait Time 7 days (D3.15); attribution off |
| 14 | **IF** `Form answered?` → **HTTP Request** `POST decisions` | `decisions` for every item: the dropdown value, or the AI recommendation when the checkbox is ticked; `decision_notes` = `Catatan`; `decided_by` left empty → `DIGEST_RECIPIENT`. No answer within 7 days → the workflow ends and the batch stays `awaiting_decision` (decisions from the dashboard) |

A failing node (a sub-workflow error, a FastAPI 4xx/5xx on a status call) fails the execution; WF-D then marks the batch failed (§6).

---

## 6. WF-D: WF-C branch (D3.11)

File: `n8n/workflows/wf_d_errors.json` (updated: two nodes added; the existing nodes keep their IDs and credentials).

1. Open the existing **WF-D Errors** → **⋯ → Import from File** → `wf_d_errors.json` (this replaces the canvas), or add the two nodes by hand:
   - **IF** `From WF-C?`: `{{ $json.workflow.name }}` equals `WF-C Review`, connected from `Error Trigger` next to `Send alert`.
   - **HTTP Request** `Fail WF-C batch` (true branch): POST `{{ $env.FASTAPI_BASE_URL }}/reviews/executions/{{ $('Error Trigger').first().json.execution.id }}/failed`, JSON `{error_message}`, Header Auth `FastAPI secret`, *Never Error* on.
2. Check `Send alert` still has the `Gmail` credential and `Fail WF-C batch` has `FastAPI secret`. Save and **Publish**.

---

## 7. End-to-end test (step 3.7)

1. **Close the open GOTO batch** of the C3 test (it waits for a decision), with the secret header from the cheatsheet (`$h`):

   ```powershell
   Invoke-RestMethod -Method Post http://localhost:8000/reviews/7239f2cc-1d80-48cf-ac42-c2601a9b6c42/decisions -Headers $h -ContentType "application/json" -Body '{"decisions": [{"ticker": "GOTO", "final_decision": "DO_NOT_PROCEED", "decision_notes": "Closed after the C3 test"}]}'
   ```

2. **Start a real batch** through FastAPI (this calls the WF-C webhook): GOTO with L2 and L3, plus a second ticker with L2 only, for example:

   ```powershell
   Invoke-RestMethod -Method Post http://localhost:8000/reviews -ContentType "application/json" -Body '{"items": [{"ticker": "GOTO", "modules": ["L2", "L3"]}, {"ticker": "TLKM", "modules": ["L2"]}]}' | ConvertTo-Json -Depth 5
   ```

   Expected answer: `"dispatched": true`, no warning.
3. Watch **Executions** of WF-C: items one after the other, C1 → C2 → C3 for GOTO, C1 → C3 for TLKM. `GET /reviews/<batch_id>` moves `collecting_evidence` → `running` → `awaiting_decision`, with `n8n_execution_id` and `email_sent_at` filled.
4. **Email:** one email with the text summary and the button *Buka form keputusan*. On the form page: the HTML digest, the checkbox, one dropdown per ticker with the AI recommendation pre-selected. Change one dropdown, add a note, submit.
5. Check `GET /reviews/<batch_id>`: `decided`, `final_decision` per item as submitted, `decided_by` = `DIGEST_RECIPIENT`; the watchlist status follows SPEC §5.7.
6. **Failure branch (optional):** temporarily set a wrong URL in `Get batch`, start a batch: WF-C fails, WF-D sends the alert and the batch turns `failed` with the execution error. Restore the URL.
7. Export WF-C and WF-D to their files.

**Things to report back:** total execution time, the status sequence of the batch, how the email and the form page look (a screenshot), the stored decisions, and any error.
