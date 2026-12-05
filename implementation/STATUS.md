# Project Status and Hand-off

**Updated:** 2026-12-05
**Current position:** **Phase 2 in progress**: decisions D2.1–D2.23 taken 2026-12-05; Python backend (steps 2.1–2.10) done and tested 2026-12-05; waiting for the author's WF-D, WF-B and WF-A (guide: `docs/n8n-guide-phase2.md`). **Phase 1 complete** (2026-12-04/05), including the quantitative additions (Altman Z'', beta, relative volatility/drawdown; D1.20–D1.23) and optional `deal_value`. Migrations 001–004 applied on Neon main. Old code (`agent.py`, `ingestion.py`, `analytics.py`) stays until Phase 2.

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

1. Author: add the Phase 2 variables to `.env`, rebuild, apply migration 005 to Neon main, create the n8n credentials and the intake sheet tabs (`docs/n8n-guide-phase2.md` §0).
2. Author: import the drafts in `n8n/workflows/` (WF-D, WF-B, WF-A), configure, test, activate and export them back.
3. Assistant: review the exported JSON, write the Phase 2 logs, give the Phase 3 hand-off prompt. Phase 4 adds the quant filters (D1.25).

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
