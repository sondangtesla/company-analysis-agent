# Phase 3: n8n Review Workflow (Workflow 2, orchestration and agents)

**Status:** Complete (2026-12-07; criteria 2 and 3 carried to Phase 4). Decisions D3.1–D3.17 approved 2026-12-05, D3.18–D3.35 approved 2026-12-07 (§6).
**Planned window:** 9–12 Dec 2026 (as in `STATUS.md`)
**Sources:** `SPEC.md` §3, §5 · `keputusan_awal_architecture.md` §4 and Change Log (2026-11-27 n8n-first entry, 2026-12-02 entries)

## 1. Goal

A review batch started through `POST /reviews` runs end to end in n8n: web research (L2), document analysis with a Gemini Notebook link (L3), the synthesis agent using the Python MCP tools, validation with retries, one digest email with the decision form, and the decisions stored through FastAPI.

## 2. In Scope

**Built by the author in n8n (node guides from me, JSON reviewed afterwards)**

| Workflow | Does |
|---|---|
| WF-C Review | Webhook (secret check) → `GET /reviews/{batch_id}` → status → per item: C1/C2 as selected → C3 → after all items: digest from `GET /reviews/{batch_id}` → Gmail send-and-wait form → `POST /reviews/{batch_id}/decisions` |
| C1 Web research | AI Agent (OpenAI) + Tavily Search tool, company-specific prompt → `POST /reviews/items/{review_id}/web-research`; 422 → feed errors back, max 3 attempts |
| C2 Document analysis | Resolve `report_location` → Drive download → Gemini with the L3 prompt → `POST /reviews/items/{review_id}/document-analysis` → Gemini Notebook (create notebook, upload PDF, add insights) → notebook URL |
| C3 Synthesis | AI Agent (OpenAI) + MCP Client Tool (`http://api:8000/mcp`) → `POST /reviews/items/{review_id}/assessment`; 422 → retry max 3 → `failure` |

**Prepared by me**
- Prompt texts in `n8n/prompts/` (Bahasa Indonesia output): `web_research.md`, `document_analysis.md`, `synthesis.md`, including the L2 price–news correlation, the relevance check, the L3 questions (a)/(b)/(c), the figure / auditor's opinion / going-concern checks and the "not found" rule.
- Node-by-node guides per workflow, credential checklist (OpenAI, Tavily, Gemini API, Gemini Notebook OAuth, Google Drive, Gmail).
- Verification of `llm_usage` capture from the n8n AI Agent and of LangSmith tracing; Python adjustments if needed.
- Review of the exported JSON in `n8n/workflows/`.

## 3. Out of Scope

The dashboard (Phase 4); evaluation runs (Phase 5).

## 4. Approved Items Used in This Phase

- Agent runs in n8n; MCP only inside the agent; validation in Python; max 3 attempts.
- Gemini API reads the PDF; the Gemini Notebook API (official, OAuth, personal account, Public Preview) only creates the notebook; notebook failure does not fail the review.
- Gold numbers always passed as context; output language Bahasa Indonesia.
- One digest email per batch; decision form pre-filled with the AI recommendation plus "approve all as recommended".

## 5. Inputs Needed from the Author

`TAVILY_API_KEY` and `GEMINI_API_KEY`; a Google Cloud project with the Gemini Notebook API enabled and an OAuth credential in n8n (notebook scope, personal account that has opened notebook.google.com once); report PDFs in Google Drive for the case studies; time to build the workflows.

## 6. Decisions (approved 2026-12-05)

| ID | Question | Decision |
|---|---|---|
| D3.1 | Gemini model for L3 | A Flash-class model for cost and speed; switch to a Pro-class model if page citations fail the spot check on the case studies. Used: `gemini-3.5-flash` (2026-12-07; `gemini-3.8-flash` answered 503 to every request with this API key; page citations passed the spot check on the GOTO 2025 annual report; every production run reports `modelVersion: gemini-3.6-flash`, so Google serves the 3.5 name with 3.6) |
| D3.2 | OpenAI model for C1 and C3 | `gpt-4.1-mini`. **Deviation 2026-12-07:** `gpt-4.1-mini` is not available to the project API key; C1 and C3 use `gpt-6.1-sol` without a temperature setting (the model rejects it). `LLM_PRICE_*` in `.env` must hold its prices |
| D3.3 | Item execution | Sequentially, one ticker at a time (Loop Over Items); a failed item does not stop the batch |
| D3.4 | Decision form mechanism | Gmail "Send and Wait for Response" with a custom form defined as JSON from an expression (one dropdown per ticker); fall back to an n8n Form Trigger page linked from the email if the dynamic form proves unreliable |
| D3.5 | Newest PDF in a Drive folder | The PDF with the latest `modifiedTime` |
| D3.6 | Tavily search settings | News topic, last 60 days, up to 10 results per query; the agent may run up to 4 searches |
| D3.7 | How Gemini Notebook sources are added | PDF via the REST upload, insights as one Markdown text source; notebook title `<ticker> review <date>` |
| D3.8 | Review timeout | 60 minutes for the processing part only (`collecting_evidence` / `running`, counted from the first `collecting_evidence` report), not the whole n8n execution, which also waits for the decision form. FastAPI marks an overdue batch `failed` when batches are read, when a batch is created and when a pipeline run starts (WF-B) |
| D3.9 | Writer of `price_news_correlation` | C3 Synthesis: it reads the event study through `get_module_results`. The field moves from the web-research output to the assessment output and is required when L2 is selected |
| D3.10 | `email_sent_at` | WF-C calls `POST /reviews/{batch_id}/email-sent` right before the Gmail node, so the column records when n8n started sending the digest. A Gmail failure only alerts through WF-D; the batch stays `awaiting_decision` |
| D3.11 | WF-C branch in WF-D | WF-C sends `n8n_execution_id` with its first status report. `POST /reviews/executions/{execution_id}/failed` (shared secret) finds the batch and marks it `failed` while it is still processing. WF-D: IF workflow name is WF-C → that call → the usual alert |
| D3.12 | Tavily tool | Native HTTP Request Tool to `https://api.tavily.com/search` with a Header Auth credential `Tavily` (Bearer); no community node |
| D3.13 | Agent output format | No Structured Output Parser: the prompt asks for raw JSON, Pydantic validates, a 422 feeds the errors back to the agent (max 3 attempts). FastAPI strips a surrounding Markdown code fence from module outputs before parsing |
| D3.14 | C1 or C2 failing after 3 attempts | The item is reported through `POST /reviews/items/{review_id}/failure` (step `web_research` / `document_analysis`) and C3 is skipped. A notebook failure is still tolerated |
| D3.15 | Wait limit of the decision form | 7 days; afterwards WF-C ends without decisions and the batch stays `awaiting_decision` (decisions can then be sent from the dashboard, Phase 4) |
| D3.16 | Google OAuth app in *Testing* | Publish the app as *In production* without verification now (personal use; click through the "unverified app" warning), so refresh tokens no longer expire after ~7 days |
| D3.17 | Where API keys live | OpenAI, Gemini, Tavily and the Gemini Notebook OAuth are **n8n credentials**; `.env` keeps `OPENAI_API_KEY` for the FastAPI embeddings |
| D3.18 | Order of the notebook and `POST document-analysis` | C2 creates the notebook and uploads the PDF once, before the Gemini attempts; `notebook_url` is sent with `POST document-analysis`; after a 200 the validated findings are added as one Markdown source. Every notebook step may fail without failing the review. No backend change |
| D3.19 | Value of `notebook_url` | The API returns only `name` (`notebooks/<uuid>`) and documents no browser URL: the URL is built from the UUID following the pattern observed in notebook.google.com; if the pattern holds no UUID, `https://notebook.google.com` and the notebook title `<ticker> review <date>`. Confirmed 2026-12-07: `https://notebook.google.com/notebook/<uuid>` |
| D3.20 | Context for the L3 prompt | MCP Client node (non-tool) calls `get_review_context` and `get_module_results`; the first call freezes the gold snapshot that C3 reuses |
| D3.21 | Waiting for notebook sources to become `ACTIVE` | Not polled |
| D3.22 | Newest PDF in a Drive folder (D3.5) | HTTP Request with the `Google Drive` credential to `files.list` (`orderBy=modifiedTime desc`, PDF only, `pageSize=1`), then Google Drive → Download |
| D3.23 | Digest email | One Gmail send-and-wait email (the node escapes HTML in the message): the email holds a text summary per ticker (risk, recommendation, headline, report link), the failed items and the automation note, built from the `digest` JSON; the form page shows the full HTML digest (`html` element), one dropdown per ticker pre-filled with the AI recommendation, an "approve all as recommended" checkbox and optional notes. `decided_by` falls back to `DIGEST_RECIPIENT` (the form gives no responder address) |
| D3.24 | Webhook answer to FastAPI | Respond to Webhook returns `{executionId}` at once, so `n8n_execution_id` is stored from the start (D3.11) |
| D3.25 | C1 failed: run C2? | No; the item is already failed, WF-C moves to the next item |
| D3.26 | Items WF-C processes | Only items not yet `completed` or `failed` (safe on a re-dispatch) |
| D3.27 | Every item failed (batch `failed`) | No digest email; the batch shows as failed on the dashboard |
| D3.28 | Digest layout on the form page | One stacked card per ticker (heading: ticker, risk, recommendation; then company, type, score, headline, key changes, conditions, report link). Plain tags only, because the n8n form sanitizer drops `style` and `class` |
| D3.29 | Form styling | Gmail send-and-wait option Custom Form CSS: 720 px card (94vw on small screens), left-aligned text, bordered ticker cards |
| D3.30 | Form description | One sentence instead of the email text, so the summary is not shown twice |
| D3.31 | Email body | Short: subject, one line per ticker (ticker, risk, recommendation), FYI and failed tickers, pointer to the form. send-and-wait centres the text and escapes HTML |
| D3.32 | Token usage of the OpenAI agents (C1, C3) | Not recorded per item: the AI Agent node does not expose token counts (only its model sub-node does), and reading them would need a Code node. OpenAI cost is read from the OpenAI usage dashboard. Gemini usage (C2) is recorded |
| D3.33 | LangSmith tracing | Stays off (`LANGSMITH_TRACING=false`); n8n execution data is enough for debugging. Can be switched on later without code changes |
| D3.34 | Prices in `.env` | Gemini prices are filled by the author from the official price list, so C2 cost is recorded; OpenAI prices stay empty (D3.32) |
| D3.35 | Phase close | Phase logs, STATUS update and the Phase 4 hand-off prompt (dashboard, public address for the demo links, the silent-stuck batch case) |

## 7. Acceptance Criteria

1. All WF-C workflows import cleanly from `n8n/workflows/`.
2. A batch with the three case studies (AKRA L1, GOTO L1+L2, WIKA L1+L2+L3) produces valid stored outputs, a digest email and stored decisions.
3. A forced validation error is retried and then succeeds or ends as a reported failure.
4. The L3 report contains the figure check, auditor's opinion and going-concern answers with page numbers or "not found", and a notebook link (or a recorded notebook failure).
5. `llm_usage` capture and LangSmith tracing are verified or their limitation is documented.

## 8. Phase Report

`docs/implementation-log.md` (English) and `notes/learning-log.md` (Bahasa Indonesia: learning hints, weaknesses), including review notes on the author's workflows.
