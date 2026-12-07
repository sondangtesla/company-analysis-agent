# Project Status and Hand-off

**Updated:** 2026-12-07
**Current position:** **Phase 4 in progress** (2026-12-07): decisions D4.1–D4.14 approved (`implementation/fase4.md` §6); part A done (SPEC §5.7, §6, §9, §10 updated); part B done: response models in `backend/api_models.py` on the five dashboard GET endpoints (JSON unchanged: 38 live responses compared before and after), `CORS_ORIGINS=http://localhost:3000` in `.env.example`, 180 unit tests pass; integration tests could not connect to the Neon test branch (password authentication failed, `TEST_DATABASE_URL` needs a new password). Next: part C (scaffold). **Phase 3 complete** (2026-12-07; report in `docs/implementation-log.md`, acceptance criteria 2 and 3 carried to Phase 4). Decisions D3.18–D3.35 approved 2026-12-07. History (2026-12-05): decisions D3.1–D3.17 approved; part B done (backend adjustments, migration 006 on the test branch, SPEC updated); part C done (prompts in `n8n/prompts/`, examples validated). Part D done (C1). Google OAuth app published (*In production*, D3.16; home page and privacy policy on a personal GitHub Pages site); C1 tested (Return stored on GOTO), export reviewed; model `gpt-6.1-sol` (D3.2 deviation). Part E: decisions D3.18–D3.22 approved; C2 tested on the GOTO 2025 annual report (figure checks matched, page citations verified), export reviewed; Gemini model `gemini-3.5-flash`; notebook address pattern confirmed (D3.19). Part E done. Part F done: C3 tested on the GOTO L3 item (Return stored on the first attempt, 28 s, 3 tool calls; HIGH / DO_NOT_PROCEED with report-page citations; batch moved to `awaiting_decision`), export reviewed. Open for part H: OpenAI token usage of C1/C3 is not recorded yet, prices in `.env` empty. Part G: decisions D3.23–D3.27 approved; WF-C drafted (`n8n/workflows/wf_c_review.json`) and the WF-C branch added to `wf_d_errors.json` (guide §5–§7); end-to-end test passed 2026-12-07 (batch `46bd384d`: GOTO L2+L3 and TLKM L2 reached `awaiting_decision`, digest email received, decisions saved through the form, batch `decided`). Fixes found in the test: the Execute Workflow input mappings were emptied when the sub-workflows were picked from the list (filled again); `DIGEST_RECIPIENT` in `.env` was not an email address. Display fixes D3.28–D3.31 approved: digest HTML changed to per-ticker cards (tests pass), WF-C draft has the short email, form description and form CSS; applied and retested; WF-C and WF-D exports reviewed (credentials, sub-workflow input mappings, no pin data, no secrets). Part G done. Open: a sub-workflow called without a review_id cannot report its failure, so the batch stays `running` (seen in the test; the mapping fix removes the cause). Open: form and report links use localhost (public address needed for the demo). Next: part H. **Phase 2 complete** (2026-12-05): review backend, relationship assessment, MCP server and digest; WF-D, WF-B and WF-A published and exported (review notes in `docs/implementation-log.md`). **Phase 1 complete** (2026-12-04/05). Migrations 001–006 applied on Neon main.

## Where the decisions live

| File | Content |
|---|---|
| `keputusan_awal_architecture.md` | Locked decision record; read the Change Log (2026-11-27, 2026-12-02, 2026-12-04 and 2026-12-05 entries) |
| `SPEC.md` | Build specification (IDX capstone version) |
| `implementation/fase{1..5}.md` | Scope, approved items, open decisions, acceptance criteria per phase |
| `implementation/step_fase{1..5}.md` | Detailed steps per phase |
| `docs/implementation-log.md`, `notes/learning-log.md` | Phase reports (English) and learning notes (Bahasa Indonesia) |
| `docs/cheatsheet.md` | Common commands |

## Next action

1. Author: fill the Gemini prices in `.env` (D3.34).
2. Author: set `CORS_ORIGINS=http://localhost:3000` in `.env`, recreate the `api` container, refresh `TEST_DATABASE_URL`.
3. Assistant: Phase 4 parts C–H per `implementation/step_fase4.md`. Carry-overs are decided: D4.10 (quant filters), D4.11 (stay on localhost), D4.12 (guard nodes), D4.13 (acceptance batch and forced validation error).

## Division of work (confirmed 2026-12-04)

| Owner | Responsibility |
|---|---|
| Assistant | All Python code (backend, migrations, pipeline, MCP server, tests), Docker, Next.js dashboard, prompt texts, n8n node-by-node guides **and importable draft workflow JSON** (changed 2026-12-05 at the author's request), review of exported n8n JSON, draft docs, phase logs |
| Author | All decisions, importing, configuring and testing every n8n workflow (credentials, sheets, activation), everything that needs accounts or credentials, data preparation (sheet, PDFs), review of code and docs, commit approval, end-to-end testing, demo |

| Phase | Assistant | Author |
|---|---|---|
| 1. Foundation & pipeline | Git, Docker `api`, config, migrations, pipeline + scores, watchlist API, seed, tests, real-data run | Decide D1.15–D1.18; create a Neon test branch and set `TEST_DATABASE_URL`; keep Docker Desktop running; review the seed file |
| 2. Review backend | Review endpoints, event study, insights, MCP server, digest, decisions, removal of old code; guides and draft JSON for WF-A/B/D | Import and configure WF-B, WF-A, WF-D; create the intake sheet; connect Sheets/Gmail credentials; export JSON |
| 3. n8n review workflow | Prompts, guides for C1/C2/C3/WF-C, `llm_usage` and tracing check, JSON review | Build WF-C + C1/C2/C3; set `TAVILY_API_KEY` and `GEMINI_API_KEY`; Google Cloud project + Gemini Notebook OAuth (personal account); annual reports of AKRA/WIKA/GOTO in Drive |
| 4. Dashboard | Next.js four pages, API types, CORS | Install Node.js; test dashboard → webhook → WF-C |
| 5. Hardening & demo | Edge cases, evaluation script, README, docs, demo script | Label ~30 articles; n8n retries; rehearsal; backup video; final README review |

Author-only items to prepare early: Neon test branch (Phase 1), API keys, Google credentials in n8n, report PDFs in Drive, pushing to GitHub.

## Schedule (confirmed 2026-12-04)

| Phase | Window |
|---|---|
| 1 | 4–6 Dec |
| 2 | 6–9 Dec |
| 3 | 9–12 Dec |
| 4 | 10–13 Dec |
| 5 | 13–16 Dec (demo on 16 Dec) |

## Working rules (summary)

- Implement only what the decision files say; ask before any schema, API, business-rule, external-service, n8n-flow, dashboard-feature or dependency decision.
- Phase-start rule: show the phase's open decisions first; update `fase{n}.md` / `step_fase{n}.md` and the Status line after decisions.
- Stop after each phase. Phase logs: `docs/implementation-log.md` (English) and `notes/learning-log.md` (Bahasa Indonesia: learning hints and weaknesses).
- Repository content in English; chat in Bahasa Indonesia; user-facing output in Bahasa Indonesia.
- No secrets in chat; no commits without approval; no watermarks or tool attribution in any file or commit.
