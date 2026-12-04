# Phase 5 Steps: Hardening, Evaluation & Demo

Open decisions are listed in `fase5.md` §6.

## 5.1 Edge cases
- Add or confirm handling and tests for each case in `fase5.md` §2. API errors return structured messages with a request id; batches never stay `running` without an `error_message`.
- **Verify:** `pytest` (unit + integration) green; manual checks listed in the phase report.

## 5.2 Resilience checks
- Confirm tenacity retries (simulated transient failures), n8n Retry On Fail on HTTP, Tavily, Gemini and OpenAI nodes, the yfinance → `partial` path, and recovery after an `api` container restart (stale `running` runs marked `failed`).
- Confirm tracing and `llm_usage` as verified in Phase 3.
- **Verify:** results recorded in the phase report.

## 5.3 Evaluation
- The author labels ~30 articles; `backend/eval/run_eval.py` per D5.1/D5.2; run it; write `docs/evaluation.md`.
- **Verify:** the results table is reproducible from the script output.
- **Depends on:** D5.1, D5.2.

## 5.4 Documentation
- README rewrite: problem, architecture diagram, workflows, score method and weights, risk rules & thresholds (financial + market), setup (Neon, `docker compose up`, n8n credentials, dashboard), evaluation summary, design decisions & trade-offs (from the rejected-alternatives table), limitations.
- `docs/data-model.md` (D5.5) and `docs/debug-card.md`.
- **Verify:** a clean-checkout walkthrough of the README.
- **Depends on:** D5.4, D5.5.

## 5.5 Demo preparation
- Demo script per D5.3 with timings and fallback lines; data state for the demo (pipeline run before the demo; case studies not yet in the watchlist).
- Rehearsal with the author; the author records the backup video.
- **Depends on:** D5.3.

## 5.6 Final reports
- `docs/implementation-log.md` final entry; `notes/learning-log.md` consolidated into an end-to-end study path (data → pipeline → score → review → n8n → dashboard), with the weaknesses collected across all phases.
