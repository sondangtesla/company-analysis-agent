# Phase 5: Hardening, Evaluation & Demo

**Status:** Planned. The open decisions in §6 are asked at the start of the phase.
**Planned window:** 13–16 Dec 2026 (demo on 16 Dec)
**Sources:** `SPEC.md` §9, §10 · `keputusan_awal_architecture.md` §7 and Change Log (2026-12-02 entries)

## 1. Goal

The capstone version is robust enough for a live demo in front of Indonesian recruiters, measured with evidence (consistency, relevance, citation accuracy, cost), documented, and rehearsed with a backup recording.

## 2. In Scope

- Edge-case handling and tests: unknown or delisted ticker (e.g. WSKT), issuer reporting in USD, yfinance failure/partial data, empty Tavily results, empty `report_location`, Gemini or Gemini Notebook errors, OpenAI errors and validation retries, n8n webhook unreachable, `api` container restart during a run.
- Retry verification (tenacity, n8n Retry On Fail) and the tracing / `llm_usage` check.
- Evaluation run and results table.
- Documentation: README rewrite (architecture, setup with `docker compose up`, score method, risk rules & thresholds, evaluation results, design decisions, limitations including banks, USD reporters and the sector-neutral score), `docs/data-model.md`, debug card.
- Demo script, rehearsal, backup video.
- Final consolidation of `notes/learning-log.md`.

## 3. Out of Scope

New features. The US-market version and the quarterly review schedule come after the bootcamp.

## 4. Approved Items Used in This Phase

- Non-functional requirements in `SPEC.md` §9 (idempotency, retries, tracing, unit tests, secrets only in `.env`).
- Score method, thresholds and limitations documented in the README.
- About 30 manually labelled articles for L2 evaluation.
- Demo is local (`docker compose up` for n8n + api, `npm run dev` for Next.js); the author plays both roles; `DIGEST_RECIPIENT` is the author's email.
- Demo length 5–7 minutes, plus a backup video.

## 5. Inputs Needed from the Author

Labelling of the ~30 articles, rehearsal time, recording of the backup video, final review of the README and demo script.

## 6. Open Decisions

| ID | Question | Recommendation |
|---|---|---|
| D5.1 | Evaluation protocol | (a) Consistency: the 3 case studies × module combinations L1, L1+L2, L1+L2+L3, 5 runs each; agreement of `risk_level` and `recommendation`. (b) L2: ~30 labelled articles (relevant yes/no, main topic) compared with the model's relevance and themes. (c) L3: every page citation in the WIKA and GOTO reports checked by hand (page contains the claim: yes/no). (d) Cost and latency per module from `llm_usage` |
| D5.2 | Where the evaluation lives | `backend/eval/run_eval.py`, labelled data in `backend/eval/labelled_articles.csv`, results in `docs/evaluation.md`, summary table in the README |
| D5.3 | Demo storyline | (1) Watchlist with scores and flags already computed. (2) Add AKRA, WIKA, GOTO in the sheet → intake → pipeline. (3) Suggestions on the dashboard. (4) Run one batch: AKRA L1, GOTO L1+L2, WIKA L1+L2+L3. (5) Digest email in Bahasa Indonesia → decide in the form. (6) Decisions on the dashboard + the WIKA report with an L3 check and the notebook link |
| D5.4 | Recruiter-facing docs vs learning notes | README and `docs/` in English; `notes/` (Indonesian learning log) excluded from the public repo |
| D5.5 | `docs/data-model.md` content | The approved DDL from `fase1.md` §4 plus a table overview and the medallion explanation |

## 7. Acceptance Criteria

1. Every edge case in §2 has a test or a documented manual check, and none crashes the API or leaves a batch stuck without an error message.
2. `pytest` and `pytest -m integration` pass on a clean checkout.
3. The evaluation results exist and are summarised in the README.
4. The README lets someone else set up and run the system end to end with `docker compose up` and `npm run dev`.
5. The demo runs end to end within 7 minutes in rehearsal; the backup video exists.

## 8. Phase Report

`docs/implementation-log.md` (English) and the final `notes/learning-log.md` (Bahasa Indonesia), including an end-to-end study path through the whole system.
