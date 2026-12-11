# Roadmap to the Presentation

**Presentation:** 18 Dec 2026, 19:30. **Code freeze:** 17 Dec, night. 18 Dec is rehearsal only.

**How to track:** tick a part only when its "Done when" check passes. Detail steps live in the linked plans.

## Progress board

| Done | Part | Target | Done when | Detail |
|---|---|---|---|---|
| [ ] | **0. Ready to start** | 12 Dec | Integration tests connect; AKRA, WIKA, GOTO annual reports on this machine (AKRA = `AKR2025.pdf`, present); C2 model chosen (D5.7); pending changes committed | below |
| [ ] | **1. Page selection** | 12–13 Dec | Statement pages, note list and chosen pages of GOTO, WIKA and AKRA checked by hand | `plan_l3_upgrade.md` Tasks 1–2 + gate |
| [ ] | **1b. Approval rules and API** | 12 Dec | Route of a file and approval rules tested; request, approve and decline work in Swagger | `plan_l3_approval.md` Tasks 1–2 |
| [ ] | **2. Analyst checklist in L3** | 13 Dec | AKRA review shows 7 checklist rows; 3 citations correct in the original PDF | `plan_l3_upgrade.md` Tasks 3–5 |
| [ ] | **2b. Approval in n8n and dashboard** | 13 Dec | The sustainability report declined once and approved once | `plan_l3_approval.md` Tasks 3–4 |
| [ ] | **3. Comparison facts** | 14 Dec | `/compare` shows the facts table for 3 companies | `plan_comparison.md` Tasks 1, 2, 4 |
| [ ] | **4. Comparison narrative** | 15 Dec | Narrative stored; neutrality check passed | `plan_comparison.md` Tasks 3, 5 |
| [ ] | **5. Evaluation** | 16 Dec | `docs/evaluation.md` has the numbers below | below |
| [ ] | **6. Docs and demo** | 17 Dec | README current; demo script timed at 5–7 min; backup video recorded | below |
| [ ] | **7. Freeze** | 17 Dec night | All tests pass, final commit, no changes after | below |

**Checkpoint, 13 Dec night:** if sending after approval does not work, ship without the approve button: a large file the script cannot handle is not sent, and a diligence gap asks for a cut file. No later part moves.

**Checkpoint, 15 Dec night:** if part 4 is not working, ship the comparison with the facts table only and move on to part 5.

## Part 0
- [ ] New password in `TEST_DATABASE_URL`; `docker compose run --rm api pytest` passes.
- [ ] Gemini billing decided (the free tier could not take a full report).
- [ ] C2 model chosen (D5.7).
- [ ] Commit the pending changes by file name. `secret.md` is untracked and not ignored: keep it out of the repository.

## Part 5: evaluation
- [ ] L3 citations of WIKA and GOTO checked by hand (share correct).
- [ ] AKRA: selected pages vs the stored full-report result.
- [ ] Consistency: 3 case studies, 3 runs each, agreement of `risk_level` and `recommendation`.
- [ ] Cost and duration per module from `llm_usage` (set the correct prices in `.env` first).
- [ ] Comparison neutrality results.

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
