# n8n Guide, Phase 4: Guard Nodes, Forced Validation Error, Acceptance Batch

Covers step 4.7 of `implementation/step_fase4.md` (Phase 3 carry-overs, decisions D4.12 and D4.13). Order: §1 guard nodes, §2 preparation, §3 forced validation error, §4 acceptance batch from the dashboard, §5 export.

## 1. Guard nodes in C1, C2 and C3 (D4.12)

**Why:** a sub-workflow called without a `review_id` cannot report its failure (`POST /reviews/items/{review_id}/failure` needs the id), so the batch stayed `running` until the 60-minute timeout. With the guard the sub-workflow throws an error instead; `Run C1/C2/C3` in WF-C has no *On Error* setting, so the WF-C execution fails and WF-D marks the batch `failed` by execution ID (existing branch, D3.11).

The drafts in `n8n/workflows/c1_web_research.json`, `c2_document_analysis.json` and `c3_synthesis.json` already contain the two nodes. Adding them by hand is safer than re-importing (a re-import refills the Header Auth slots and can empty mappings, see the Phase 3 review notes). In **each** of C1, C2 and C3:

1. Drag the connection from `When called by WF-C` away from its current target (C1/C3: `First attempt`; C2: `get_review_context`).
2. Add an **If** node named `Has review_id?` between them:
   - Condition: value 1 = expression `{{ $json.review_id }}`, type **String**, operation **is not empty**.
   - Options: leave *Convert types where required* (loose type validation) on.
   - **true** output → the former target (`First attempt` or `get_review_context`).
3. Add a **Stop and Error** node named `no review_id` on the **false** output:
   - Error Type: **Error Message**.
   - Error Message (expression):
     ```
     No review_id received from WF-C (check the Execute Workflow input mapping of this sub-workflow). Inputs: {{ JSON.stringify($json).slice(0, 500) }}
     ```
4. **Save** and **Publish**.

**Verify (no batch, no LLM cost):** open C1 and click **Execute workflow** (manual run: the trigger sends empty inputs). The run must stop at `no review_id` with the message above; nothing after the If runs. Repeat for C2 and C3. A manual run does not start WF-D.

## 2. Preparation for the acceptance batch

1. **Report folders for AKRA and WIKA:** `GET /watchlist` shows `report_location = null` for both, so L3 would only record a diligence gap. In the intake sheet, fill `report_location` of AKRA and WIKA with the Google Drive folder links of their latest annual reports (same form as GOTO), then run WF-A (or wait for its schedule). Check in Swagger: `GET /watchlist` → both rows have a `report_location`.
2. **BBCA** is on the watchlist as a candidate. Banks are out of scope (Finding F1.1); if the row was not intended, remove or terminate it in the sheet so it does not appear in the demo.
3. No unfinished batch may contain AKRA, GOTO or WIKA (the dashboard shows a conflict message otherwise). Page *Batch review* in the dashboard: all batches `Diputuskan` or `Gagal`.

## 3. Forced validation error in C1 (D4.13)

Goal: observe the retry path once: first answer rejected with 422 → second attempt with the validator errors → `stored`. The test line only applies to attempt 1; attempt 2 receives the 422 errors and the previous output, as in a real retry.

`overall_tone` is free text, so an "invalid tone" cannot be forced; the test uses an empty `main_themes` list instead (the validator requires at least one theme).

1. Open C1 → node `Build prompt` → field `prompt`. Replace the expression with the **test version** below (the original plus one conditional line at the end):

   ```
={{ `Company: ${$('When called by WF-C').first().json.company_name} (${$('When called by WF-C').first().json.ticker})\nReview type: ${$('When called by WF-C').first().json.review_type} (candidate = potential partner or investment; partner = existing partner)\nEvaluation purpose: ${$('When called by WF-C').first().json.evaluation_purpose}\nDeal value (IDR): ${$('When called by WF-C').first().json.deal_value ?? 'not set'}\nTrigger: ${$('When called by WF-C').first().json.trigger_reason}\nToday: ${$now.setZone('Asia/Jakarta').toISODate()}\n\nResearch the news of the last 60 days about this company and return the JSON object.` + ($json.attempt > 1 ? `\n\nYour previous output was rejected by the validator. Fix ONLY what the errors describe, keep everything that was valid, and return the full corrected JSON object (no Markdown).\n\nErrors:\n${$json.validation_errors}\n\nPrevious output:\n${$json.previous_output}` : '')+ ($json.attempt === 1 ? '\n\nVALIDATION TEST (temporary): in this first answer return "main_themes" as an empty list [].' : '') }}
   ```

2. Save and Publish C1.
3. Run the acceptance batch (§4); the forced error happens in the C1 run of the first ticker.
4. In **Executions** of C1 for that ticker check: `POST web-research` → status 422 with a `main_themes` error → `Attempts left?` true → `Next attempt` (attempt 2) → agent again → `POST web-research` 200 → `Return stored`.
5. **Restore** the original expression right after the batch (or restore the previous version from the workflow history), Save, Publish:

   ```
={{ `Company: ${$('When called by WF-C').first().json.company_name} (${$('When called by WF-C').first().json.ticker})\nReview type: ${$('When called by WF-C').first().json.review_type} (candidate = potential partner or investment; partner = existing partner)\nEvaluation purpose: ${$('When called by WF-C').first().json.evaluation_purpose}\nDeal value (IDR): ${$('When called by WF-C').first().json.deal_value ?? 'not set'}\nTrigger: ${$('When called by WF-C').first().json.trigger_reason}\nToday: ${$now.setZone('Asia/Jakarta').toISODate()}\n\nResearch the news of the last 60 days about this company and return the JSON object.` + ($json.attempt > 1 ? `\n\nYour previous output was rejected by the validator. Fix ONLY what the errors describe, keep everything that was valid, and return the full corrected JSON object (no Markdown).\n\nErrors:\n${$json.validation_errors}\n\nPrevious output:\n${$json.previous_output}` : '') }}
   ```

## 4. Acceptance batch from the dashboard (Phase 3 criteria 2–3, Phase 4 criteria 3–4)

1. `npm run dev` in `frontend/`, open `http://localhost:3000`.
2. Select **AKRA**, **GOTO** and **WIKA**. AKRA and WIKA have L1 + L2 + L3 pre-selected; GOTO has no suggestion and starts with L1: tick L2 and L3 as well. Click **Jalankan review (3 ticker)**.
3. The dashboard opens the batch page. Expected: status `Mengumpulkan bukti` → `Berjalan` → `Menunggu keputusan`, refreshed every 10 seconds; the items turn `Selesai` one by one (C1 → C2 → C3 per ticker; several minutes per ticker).
4. **Email:** open the digest, click a report link (`http://localhost:3000/reports/<review_id>`): the report page of that ticker must open.
5. Open the form, keep or change the decisions, add a note, submit. The batch page turns `Diputuskan` and polling stops; the watchlist shows the decisions under *Keputusan terakhir*.

**Things to report back:** the batch ID, total time, whether the C1 retry path appeared (§3.4), whether the report links in the email opened, the decisions, and any error.

## 5. Export

Export C1, C2, C3 (and WF-C only if it was changed) to `n8n/workflows/` with the same file names. Before saving the files, check: Header Auth slots on the FastAPI calls still `FastAPI secret`, Execute Workflow mappings in WF-C still filled, no pin data. The C1 export must contain the **original** `Build prompt` expression.

## 6. Retry on a temporary Gemini error in C2 (D4.15)

**Why:** in batch `ed665457` the C2 node `Analyze report` failed with *Service unavailable* (503) and *connection closed*. Its Retry On Fail (5 tries, 5 s apart; n8n allows at most 5 s) is used up in about 25 seconds, while an overloaded Gemini usually needs a minute or more. The loop below waits 60 s and runs the node again, at most 3 rounds. Other errors (for example 400 *Bad request*) still fail the item at once.

In C2 (all native nodes):

1. Remove the connection from the **error** output of `Analyze report` to `Gemini error`.
2. Add an **If** node `Transient Gemini error?` on that error output:
   - Condition 1: value 1 expression `{{ String($json.error?.message ?? $json.error ?? '') + ' ' + String($json.error?.description ?? '') }}`, type **String**, operation **matches regex**, value 2 `service unavailable|overloaded|not able to process|connection|timed out|timeout|ECONNRESET|socket hang up|too many requests|429|503|500`.
   - Condition 2: value 1 expression `{{ $('Build prompt').item.json.gemini_round ?? 1 }}`, type **Number**, operation **is less than**, value 2 `3`.
   - Combine with **AND**; Options → **Ignore Case** on; *Convert types where required* on.
   - **false** output → `Gemini error`.
3. On the **true** output add a **Wait** node `Wait 60 s`: Resume *After Time Interval*, Wait Amount `60`, Wait Unit *Seconds*.
4. After it add an **Edit Fields (Set)** node `Next Gemini round` (Include Other Input Fields off) with four fields:
   - `attempt` (Number) = `{{ $('Build prompt').item.json.attempt }}`
   - `validation_errors` (String) = `{{ $('Build prompt').item.json.validation_errors }}`
   - `previous_output` (String) = `{{ $('Build prompt').item.json.previous_output }}`
   - `gemini_round` (Number) = `{{ ($('Build prompt').item.json.gemini_round ?? 1) + 1 }}`
5. Connect `Next Gemini round` → `Build prompt` (the same input that `First attempt` and `Next attempt` use). `Build prompt` keeps *Include Other Input Fields* on, so `gemini_round` passes through; `First attempt` and `Next attempt` do not set it, so every validation attempt starts at round 1.
6. In `Gemini error`, field `error_message`, replace the expression with:
   ```
   {{ ('Gemini error: ' + ($json.error?.message ?? JSON.stringify($json.error ?? $json)) + ' (Gemini round ' + ($('Build prompt').item.json.gemini_round ?? 1) + ' of 3)').slice(0, 3500) }}
   ```
7. Save and Publish.

**Verify:** the next batch. A C2 execution that met a 503 shows `Transient Gemini error?` true → `Wait 60 s` → `Analyze report` again. A 400 goes straight to `Gemini error`.

## 7. No alert email for a cancelled batch (D4.20)

**Why:** the dashboard button *Batalkan batch* stops the WF-C execution through the n8n API. n8n then starts WF-D for the stopped executions (WF-C and the running sub-workflow), and `Send alert` would send two alert emails for a cancel the analyst chose. `Fail WF-C batch` stays: FastAPI answers `changed: false` because the batch is already `cancelled`.

In WF-D:

1. Remove the connection from `Error Trigger` to `Send alert` (keep the one to `From WF-C?`).
2. Add an **If** node `Cancelled?` on that output of `Error Trigger`:
   - Condition: value 1 expression `{{ String($json.execution?.error?.description ?? '') + ' ' + String($json.execution?.error?.message ?? '') }}`, type **String**, operation **contains**, value 2 `cancelled manually`.
   - Options → **Ignore Case** on.
   - **true** output: leave empty (no alert).
   - **false** output → `Send alert`.
3. Save and Publish.

**Verify:** start a small batch (one ticker, L1), press *Batalkan batch* on its batch page: the batch shows *Dibatalkan*, WF-D runs twice without `Send alert`, and no alert email arrives. A stop by hand in n8n is treated the same way.

## 8. Digest as an HTML email, decisions on the dashboard (D4.19)

**Why:** the Gmail *Send and Wait* node wraps the message in n8n's own email template (plain text only), so the digest could not be designed. FastAPI now renders the whole email (`digest_html` of `GET /reviews/{batch_id}`); its button opens the dashboard page `/batches/{batch_id}/decide`, which saves through `POST /reviews/{batch_id}/decide`. WF-C ends once the email is sent: no execution waits 7 days any more.

In WF-C:

1. Delete the nodes `Send digest and wait`, `Form answered?` and `POST decisions`.
2. Node `Digest email` (Edit Fields): remove the fields `message` and `form`; keep `subject` = `{{ $json.digest.subject }}`; add `html` (String) = `{{ $json.digest_html }}`. Turn **Include Other Input Fields** off.
3. After `POST email-sent` add a **Gmail** node `Send digest`: Resource *Message*, Operation **Send**, credential `Gmail`.
   - To: `{{ $('Final batch').first().json.digest_recipient }}`
   - Subject: `{{ $('Digest email').first().json.subject }}`
   - Email Type: **HTML**
   - Message: `{{ $('Digest email').first().json.html }}`
   - Options → **Append n8n Attribution** off.
4. Update the sticky note (item 4) if you like, then Save and **Publish**.

**Verify (next acceptance batch):** the email arrives with the new layout (one slip per ticker, risk colour on the left, *Buka halaman keputusan* button); the button opens `http://localhost:3000/batches/<batch_id>/decide`; saving there sets the batch to *Diputuskan* and the WF-C execution has already ended (`Send digest` is its last node).

## 9. A failed L3 no longer stops the review (D4.21)

**Why:** when C2 (annual report analysis) failed, the whole item failed and C3 never ran, so the decision maker got no verdict even though L1 and L2 were fine. Now FastAPI stores the C2 error in `document_analysis_error` and keeps the item running; C3 writes the verdict with the gap *Annual report analysis failed: …*. C2 itself does not change.

In WF-C:

1. Drag the **true** output of `C2 failed?` away from `Loop Over Items` and connect it to `Status running` (the false output already goes there). Both outputs now lead to `Status running`.
2. Save and **Publish**.

In C3:

1. Node `AI Agent` → **System Message**: replace it with the system message from `n8n/workflows/c3_synthesis.json` (two sentences changed: `get_module_results` now mentions `document_analysis_error`, and a rule says what to do when it is set). The same text is in `n8n/prompts/synthesis.md`.
2. Save and **Publish**.

**Verify (next acceptance batch):** if C2 fails for a ticker (for example Gemini 429 after 3 rounds), the item still ends *Selesai* with a recommendation, its report lists *Annual report analysis failed: …* under diligence gaps, and the L1 numbers are shown. No WF-D alert is sent for that C2 failure.

## 10. Reuse the stored L3 result for the same PDF (D4.22)

**Why:** every L3 review sent the whole annual report to Gemini again, even when the PDF had not changed. C2 now reads the Drive `md5Checksum` (a fingerprint of the file's content) and asks FastAPI first; when the same ticker already has an analysis of a PDF with the same checksum, the stored result is copied and neither the Gemini Notebook nor Gemini is called. A new or replaced PDF has a new checksum and is analysed as before.

In C2 (the draft `n8n/workflows/c2_document_analysis.json` has all of this):

1. Node `Newest PDF in folder` → Query Parameters → `fields`: `files(id,name,modifiedTime,md5Checksum)`.
2. Node `File metadata` → Query Parameters → `fields`: `id,name,mimeType,md5Checksum`.
3. Node `Report file` (Edit Fields): add a String field `file_md5` = `{{ $json.files ? ($json.files[0].md5Checksum ?? '') : ($json.md5Checksum ?? '') }}`.
4. Between `Report file` and `Create notebook` add:
   - **If** `Has checksum?`: condition String `{{ $json.file_md5 }}` *is not empty*. **true** → next node; **false** → `Create notebook`.
   - **HTTP Request** `Reuse stored analysis`: POST `{{ $env.FASTAPI_BASE_URL }}/reviews/items/{{ $('When called by WF-C').first().json.review_id }}/document-analysis/reuse`, Authentication *Generic → Header Auth*, credential `FastAPI secret`, Send Body JSON = `{{ JSON.stringify({ report_file_md5: $('Report file').first().json.file_md5, report_file_name: $('Report file').first().json.file_name }) }}`. Settings → **On Error: Continue** (if FastAPI is unreachable C2 simply analyses the PDF).
   - **If** `Reused?`: condition Boolean `{{ $json.reused }}` *is true*. **true** → `Return reused`; **false** → `Create notebook`.
   - **Edit Fields** `Return reused`: `status` = `reused`, `review_id` = `{{ $('When called by WF-C').first().json.review_id }}`, `reused_from` = `{{ $json.reused_from }}`, `report_file_name` = `{{ $('Report file').first().json.file_name }}`, `notebook_url` = `{{ $json.notebook_url }}`. Nothing after it.
5. Node `Build body` → field `body`: after `report_file_name: $('Report file').first().json.file_name,` add `report_file_md5: $('Report file').first().json.file_md5 || null,` (so the checksum is stored with a fresh analysis).
6. Save and **Publish**. WF-C needs no change: `reused` is not `failed`, so `C2 failed?` goes on to C3.

**Verify:** run a review with L3 for a ticker twice without touching its PDF. The first C2 execution runs Gemini; the second ends at `Return reused` within seconds, and its report shows *Berkas laporan tahunan ini sama …* with a link to the first review. Upload a new version of the PDF and the next run calls Gemini again.

## 11. A sub-workflow with no result fails its item instead of stopping WF-C (D4.24)

**Why:** when C1, C2 or C3 ended without reaching a `Return …` node, `Run C1/C2/C3` produced no item, WF-C stopped quietly with *success*, the other tickers were never processed and the batch only failed at the 60-minute timeout. Now an empty result fails that item with a clear message and the loop goes on.

In WF-C (the draft `n8n/workflows/wf_c_review.json` has all of this):

1. Nodes `Run C1`, `Run C2`, `Run C3` → **Settings** → turn on **Always Output Data**.
2. After `Run C1` add an **If** `C1 returned?`: condition String `{{ $json.status }}` *is not empty*. **true** → `C1 failed?` (the old connection); **false** → `POST no result`.
3. After `Run C2` add an **If** `C2 returned?` (same condition). **true** → `C2 failed?`; **false** → `POST no C2 result`.
4. After `Run C3` add an **If** `C3 returned?` (same condition). **true** → `Loop Over Items`; **false** → `POST no result`.
5. **HTTP Request** `POST no result`: POST `{{ $env.FASTAPI_BASE_URL }}/reviews/items/{{ $('Current item').first().json.review_id }}/failure`, Header Auth credential `FastAPI secret`, JSON body `{{ JSON.stringify({ error_message: $prevNode.name.slice(0, 2) + ' returned no result (the sub-workflow ended without a Return node)' }) }}`, Settings → **On Error: Continue**. Output → `Loop Over Items`.
6. **HTTP Request** `POST no C2 result`: same URL and credential, JSON body `{{ JSON.stringify({ error_message: 'C2 returned no result (the sub-workflow ended without a Return node)', step: 'document_analysis' }) }}`, **On Error: Continue**. Output → `Status running` (like any L3 failure, D4.21, the item goes on to C3 with an L3 gap).
7. Save and **Publish**.

**Verify:** no test needed in daily use; the path only runs when a sub-workflow is broken. To see it once, disconnect `Return stored` in C1 temporarily, run a one-ticker L2 batch: the item fails with *C1 returned no result …* within a minute and the batch goes on to the digest. Reconnect `Return stored` afterwards.
