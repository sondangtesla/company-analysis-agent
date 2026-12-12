# Roadmap to the Presentation

**Presentation:** 18 Dec 2026, 19:30. **Code freeze:** 17 Dec, night. 18 Dec is rehearsal only.

**How to track:** tick a part only when its "Done when" check passes. Detail steps live in the linked plans.

## Status, 12 Dec

- **Working on real data:** page selection (AKRA 453 pages to 100, WIKA 1,115 pages to 193), the analyst checklist (AKRA checked by the author), the approval flow up to **decline** (analyst alert, then the decision email), the flag for shares that stopped trading, and one comparison narrative (AKRA and WIKA, WF-E).
- **Not yet successful:** **approve**, where the whole file goes to Gemini and the conclusion is rewritten. Run on 11 Dec: Gemini was unavailable and the failure path worked. A successful run still decides the 13 Dec checkpoint. WIKA's `report_location` stays on the test file until then.
- **Comparison done** (parts 3 and 4): the page shows the facts table and the narrative of AKRA, GOTO and WIKA. Neutrality check passed on 11–12 Dec with the real model: same input three times, a need that favours one company, and the company order reversed (`docs/evaluation.md`). The comparison is in `SPEC.md` (§5.9, §6–§8); commit pending.
- **Data to refresh before the demo:** none of AKRA, GOTO and WIKA has a document analysis in its latest review (the 11 Dec batch of 13 tickers used L1 and L2 only), so their document facts read as not available. A new review with L1, L2, L3 for each is needed.
- **Committed on branch `l3-upgrade` up to comparison Task 2, not pushed.** Tasks 3, 4 and 5 and the progress documents are waiting for a commit.

## Progress board

| Done | Part | Target | Done when | Detail |
|---|---|---|---|---|
| [x] | **0. Ready to start** | 12 Dec | Integration tests connect; AKRA, WIKA, GOTO annual reports on this machine (AKRA = `AKR2025.pdf`, present); C2 model chosen (D5.7); pending changes committed | below |
| [ ] | **1. Page selection** | 12–13 Dec | Statement pages, note list and chosen pages of GOTO, WIKA and AKRA checked by hand | `plan_l3_upgrade.md` Tasks 1–2 + gate |
| [ ] | **1b. Approval rules and API** | 12 Dec | Route of a file and approval rules tested; request, approve and decline work in Swagger | `plan_l3_approval.md` Tasks 1–2 |
| [x] | **2. Analyst checklist in L3** | 13 Dec | AKRA review shows 7 checklist rows; 3 citations correct in the original PDF | `plan_l3_upgrade.md` Tasks 3–5 |
| [ ] | **2b. Approval in n8n and dashboard** | 13 Dec | The sustainability report declined once and approved once | `plan_l3_approval.md` Tasks 3–4 |
| [x] | **3. Comparison facts** | 14 Dec | `/compare` shows the facts table for 3 companies | `plan_comparison.md` Tasks 1, 2, 4 |
| [x] | **4. Comparison narrative** | 15 Dec | Narrative stored; neutrality check passed | `plan_comparison.md` Tasks 3, 5 |
| [ ] | **5. Evaluation** | 16 Dec | `docs/evaluation.md` has the numbers below | below |
| [ ] | **6. Docs and demo** | 17 Dec | README current; demo script timed at 5–7 min; backup video recorded | below |
| [ ] | **7. Freeze** | 17 Dec night | All tests pass, final commit, no changes after | below |

**Checkpoint, 13 Dec night:** if sending after approval does not work, ship without the approve button: a large file the script cannot handle is not sent, and a diligence gap asks for a cut file. No later part moves.

**Checkpoint, 15 Dec night:** if part 4 is not working, ship the comparison with the facts table only and move on to part 5.

## Part 0
- [x] New password in `TEST_DATABASE_URL`; `docker compose run --rm api pytest` passes (11 Dec: 259 passed, 5 skipped; 40 integration).
- [x] Gemini billing decided (11 Dec): stay on the free tier and wait for the quota to refresh. Model prices in `.env` are left empty for now.
- [x] C2 model chosen (D5.7): `gemini-3.8-flash`; page choice on `gemini-3.5-flash-lite`.
- [x] Commit the pending changes by file name (11 Dec); `secret.md` is now ignored.

## Part 5: evaluation
- [ ] L3 citations of WIKA and GOTO checked by hand (share correct).
- [ ] AKRA: selected pages vs the stored full-report result.
- [ ] Consistency: 3 case studies, 3 runs each, agreement of `risk_level` and `recommendation`.
- [x] Cost and duration per module (`python -m usage_report`, results in `docs/evaluation.md`). Gemini and embedding cost measured; OpenAI agents not recorded by n8n. **Still open:** the real Gemini price per model in `.env`, then rerun.
- [x] Comparison neutrality results (`docs/evaluation.md`, 12 Dec).

## Part 6: docs and demo
- [ ] `SPEC.md` updated (L3, comparison, date 18 Dec).
- [ ] README: architecture, L3 page selection, comparison and its limits, evaluation summary.
- [ ] Demo script: watchlist, suggestions, one batch, digest and decision, L3 checklist, comparison.
- [ ] Prepare reviews of AKRA, WIKA, GOTO in advance so the demo does not wait for a model.
- [ ] Backup video.

## Part 7: freeze
- [ ] `pytest`, `npm run lint`, `npm run build` pass.
- [ ] `docker compose up -d --build` from a stopped state works end to end.

## Only if parts 0–5 finish early
- "Changes since the last review" on the report page.
- Score breakdown per metric on the ticker page.

## After the presentation
Automatic citation checking, backtest of the flags, US-market version.

## Open for the author
The Phase 5 plan (D5.1) also includes about 30 hand-labelled articles for L2. It is **not** in this schedule. Keeping it needs about half a day of the author's time.
