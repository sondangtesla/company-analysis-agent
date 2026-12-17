# Project Status and Hand-off

**Updated:** 2026-12-17
**Now (2026-12-17):** presentation 18 Dec. Features are frozen, the freeze checks passed (16 Dec) and the project is deployed on a public server (`docs/deployment.md`). The demo video is edited and email from the public server was tested (17 Dec). Branch `l3-upgrade`, not pushed (no remote yet). Current summary: `implementation/roadmap_18dec.md`.
**Current position:** **Phase 5** closing: rehearsal and hand-in. Earlier phases are reported in `docs/implementation-log.md` and `notes/learning-log.md`; the phase plan and its history are in `implementation/fase5.md`.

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

1. Demo script (`docs/demo-script.md`): it still names AKRA, TLKM and `localhost`; update it to the companies and the address used on 18 Dec, then time it (5–7 min).
2. Public server: keep the instance running. Before relying on email for more than 7 days, check that the Google OAuth app is *In production*.
3. Keep the laptop's n8n stopped while the server's n8n runs (only one may run).
4. Push to GitHub and merge `l3-upgrade` into `main` (needs the repository address).
5. Optional: real Gemini prices in `.env`, then rerun `usage_report`.
6. After the presentation: terminate the capstone server instance only.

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

## Open reminders

- **D4.25 / D5.6:** Flash-Lite checksums cleared 2026-12-08 (`backend/clear_l3_checksums.py`). If D5.7 = (a), Flash-Lite results may be reused and this reminder closes.
- **D5.7 closed (2026-12-11):** C2 runs `gemini-3.8-flash`, live and in the repo. Gemini stays on the free tier (2026-12-11); its prices in `.env` are left empty, so the cost figures of the evaluation will lack Gemini.
- **Prices in `.env`:** set `LLM_PRICE_INPUT_PER_1M=2.00`, `LLM_PRICE_OUTPUT_PER_1M=10.00`, `EMBEDDING_PRICE_PER_1M=0.02`, recreate `api`; correct `docs/llm-usage-and-cost.md` (model `gpt-6.1-sol`).

## Backlog (candidate improvements, not scheduled)

- **L3 page selection (noted 2026-12-08; built 2026-12-11, see `l3_upgrade_design.md`):** send Gemini only the pages L3 needs (auditor's opinion, financial position and profit or loss, going-concern notes, risk management, MD&A) as a smaller PDF, found through the table of contents. Could cut L3 input tokens by roughly 70–85%. Plain-text extraction was rejected: Gemini counts a PDF page as about 258 tokens, while dense extracted text costs more, and tables and page numbers get lost. Revisit if Gemini cost is still high after D4.22 (reuse of stored L3 results).
