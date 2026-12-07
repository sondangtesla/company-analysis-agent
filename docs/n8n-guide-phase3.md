# n8n Guide, Phase 3: Review Workflow (C1, C2, C3, WF-C)

Node-by-node guide for the review workflow of `implementation/step_fase3.md` (steps 3.3–3.6). Each sub-workflow is delivered as an importable draft in `n8n/workflows/`; the prompt texts are in `n8n/prompts/` (the drafts already contain them). Build order: **C1 → C2 → C3 → WF-C** (WF-C calls the other three), then the WF-C branch of WF-D.

Sections are added part by part: §1 credentials and §2 C1 now; C2, C3 and WF-C follow in parts E–G.

## 0. Preparation

1. Migration 006 applied to Neon main and the `api` container rebuilt (`docker compose up -d --build`, then `docker compose run --rm api python -m migrate`).
2. `.env`: `OPENAI_API_KEY` filled (FastAPI embeds every L2/L3 insight; without it `web-research` answers 503). `TAVILY_API_KEY` and `GEMINI_API_KEY` are no longer read from `.env` (D3.17): remove them if they are still there, then `docker compose up -d` so n8n picks up the changed environment.
3. Google OAuth app (D3.16): Google Cloud Console → *Google Auth Platform → Audience* → **Publish app** (*In production*). Publishing an External app with Gmail/Drive scopes requires on the *Branding* page: app name, support email, developer contact, **application home page** and **privacy policy link**, whose domain is listed under *Authorized domains*. Both pages are hosted on a personal GitHub Pages site (`<username>.github.io`, outside this repository). No verification is needed for your own account; at sign-in click *Advanced → Go to … (unsafe)*. Then reconnect the existing Google credentials in n8n once, so they receive a non-expiring refresh token.

## 1. Credentials (Settings → Credentials → Add credential)

| Credential | Type | Fields | Used in |
|---|---|---|---|
| `OpenAI` | OpenAI API | API key (platform.openai.com) | C1 and C3 chat models |
| `Tavily` | **Header Auth** | Name `Authorization` (the header name, exactly this word; the credential's title is set at the top left), Value `Bearer tvly-...` (app.tavily.com) | C1 `tavily_search` |
| `Gemini` | Google Gemini (PaLM) API | API key (aistudio.google.com) | C2 (part E) |
| `Gemini Notebook` | OAuth2 API | defined in part E | C2 notebook (part E) |
| `Google Drive` | Google Drive OAuth2 API | your Google account | C2 (part E) |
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
