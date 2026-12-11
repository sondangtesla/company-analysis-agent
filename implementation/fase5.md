# Phase 5: Hardening, Evaluation & Demo

**Status:** In progress (started 2026-12-08). Part A (Phase 4 carry-overs) first; D5.6 approved.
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
| D5.6 | How to clear the L3 checksums made with `gemini-3.5-flash-lite` (D4.25) | **Approved 2026-12-08: (a)** one-off script `backend/clear_l3_checksums.py`: a dry run lists the rows (ticker, review_id, Gemini model, reuse origin); `--apply` sets `report_file_md5` to null on rows whose Gemini model in `llm_usage` contains `flash-lite` and on rows reused from them. The analysis results stay for history |
| D5.7 | Gemini model for C2 at the demo | **Resolved 2026-12-11: (b)**, `gemini-3.8-flash`; with page selection AKRA sends about 57k input tokens. Options considered: (a) back to `gemini-3.5-flash-lite` (proven: about 2.5 min for AKRA; official price 0.30 / 2.50 per 1M); (b) `gemini-3.8-flash` with billing; (c) `gemini-3.8-flash` through an HTTP Request node with a low thinking level (the Gemini node has no thinking or timeout option). Recommendation: (a), with an AI Studio test of 3.8 Flash at a low thinking level as a comparison |

## 7. Acceptance Criteria

1. Every edge case in §2 has a test or a documented manual check, and none crashes the API or leaves a batch stuck without an error message.
2. `pytest` and `pytest -m integration` pass on a clean checkout.
3. The evaluation results exist and are summarised in the README.
4. The README lets someone else set up and run the system end to end with `docker compose up` and `npm run dev`.
5. The demo runs end to end within 7 minutes in rehearsal; the backup video exists.

## 8. Phase Report

`docs/implementation-log.md` (English) and the final `notes/learning-log.md` (Bahasa Indonesia), including an end-to-end study path through the whole system.

## 9. Progress

### Part A: Phase 4 carry-overs (started 2026-12-08)

| Item | State |
|---|---|
| A1 Gemini billing, C2 model, Flash-Lite checksums, C2 export | Billing **postponed** by the author. Checksums cleared with `clear_l3_checksums.py --apply` (2 AKRA rows; dry run afterwards: 0 left). C2 export of 2026-12-08 reviewed (only the model changed to `gemini-3.5-flash`). The live C2 now runs `gemini-3.8-flash`; the repo export still says `gemini-3.5-flash`, export again after D5.7 |
| A1 tests | WIKA batch `1bcdb214` (`gemini-3.5-flash`): Gemini 400 in round 1, the 27.1 MB PDF (A2), not the model. AKRA batch `a09344ba` (`gemini-3.8-flash`, C2 execution 171): three rounds of 13 min 23 s, 6 min 19 s and 16 min 26 s, then "connection aborted"; no tokens recorded. Both items completed with the L3 gap (D4.21). Likely cause (not proven): thinking time on about 245k input tokens, and a silent connection dropped after more than 10 min |
| A2 smaller WIKA PDF | Open (author) |
| A3 GOTO back in the intake sheet | Open (author, if needed for the demo) |
| A4 prices | Checked 2026-12-08 against the official pages. `gpt-6.1-sol` 2.00 / 10.00 (4.00 / 15.00 above 272k input tokens); `text-embedding-3-small` 0.02; `.env` has 0.75 / 3.75 and 0.15 (wrong). `gemini-3.5-flash` is no longer on Google's price page (aggregators: 1.50 / 9.00); `gemini-3.8-flash` 0.75 / 3.75 until 2026-12-31, then 1.50 / 7.50; `gemini-3.5-flash-lite` 0.30 / 2.50. `.env` Gemini values follow D5.7. `docs/llm-usage-and-cost.md` still names `gpt-4.1-mini` and must be corrected |
