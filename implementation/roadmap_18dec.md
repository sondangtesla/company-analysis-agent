# Roadmap to the Presentation

**Presentation:** 18 Dec 2026, 19:30. **Code freeze and laptop deployment:** 15 Dec. **Public deployment:** 16 Dec (deployment settings only, no feature changes). 17–18 Dec are for rehearsal.

The dates were moved forward on 14 Dec to leave time to practise the presentation. The targets in the table below are the earlier ones.

**How to track:** tick a part only when its "Done when" check passes. Detail steps live in the linked plans.

## Status, 17 Dec

- **Done:** the features, the evaluation (the real Gemini price is the open item), the freeze checks (16 Dec) and the public deployment (16 Dec, `docs/deployment.md`). The demo video (JSMR and SMGR reports) is recorded and edited, and email from the deployed system was tested (17 Dec).
- **Not done:** sending a large report after approval (1b, 2b). It is switched off; a report that cannot be cut is not sent.
- **Open:** update and time the demo script, rehearse, push to GitHub and merge `l3-upgrade` into `main`.

## Status, 14 Dec

- **Working on real data:** page selection (AKRA 453 pages to 100, WIKA 1,115 pages to 193), the analyst checklist (AKRA checked by the author), the approval flow up to **decline** (analyst alert, then the decision email), the flag for shares that stopped trading, and the comparison (facts table and narrative of AKRA, GOTO and WIKA; neutrality check in `docs/evaluation.md`; `SPEC.md` §5.9, §6–§8).
- **Approve has not succeeded.** No approval request reached `done`; the one approved run (11 Dec) failed because Gemini was unavailable. The 13 Dec checkpoint has passed and its fallback is in place (14 Dec): no approval is requested, and a report that cannot be cut is not sent. WF-F and the approval endpoints stay, unused.
- **Demo data:**
  - AKRA: can reuse its stored analysis (same PDF, no Gemini call).
  - GOTO: was `terminated` by a decision on 8 Dec; added again through the intake sheet on 14 Dec as `candidate`; review `02c15bb7` (L1, L2, L3) completed 14 Dec (decision saved as part of the consistency test). Page selection missed four passages (`docs/evaluation.md`).
  - WIKA: the Drive file was replaced by a different file, so no new L3 run (it would call Gemini). The stored analysis stays readable on the report `f2330a01`; the latest WIKA reviews have no document analysis, so its document facts read as not available in the comparison.
- **Branch `l3-upgrade`, not pushed.**

## Progress board

| Done | Part | Target | Done when | Detail |
|---|---|---|---|---|
| [x] | **0. Ready to start** | 12 Dec | Integration tests connect; AKRA, WIKA, GOTO annual reports on this machine (AKRA = `AKR2025.pdf`, present); C2 model chosen (D5.7); pending changes committed | below |
| [x] | **1. Page selection** | 12–13 Dec | Statement pages, note list and chosen pages of GOTO, WIKA and AKRA checked by hand | `plan_l3_upgrade.md` Tasks 1–2 + gate |
| [ ] | **1b. Approval rules and API** | 12 Dec | Route of a file and approval rules tested; request, approve and decline work in Swagger | `plan_l3_approval.md` Tasks 1–2 |
| [x] | **2. Analyst checklist in L3** | 13 Dec | AKRA review shows 7 checklist rows; 3 citations correct in the original PDF | `plan_l3_upgrade.md` Tasks 3–5 |
| [ ] | **2b. Approval in n8n and dashboard** | 13 Dec | The sustainability report declined once and approved once | `plan_l3_approval.md` Tasks 3–4 |
| [x] | **3. Comparison facts** | 14 Dec | `/compare` shows the facts table for 3 companies | `plan_comparison.md` Tasks 1, 2, 4 |
| [x] | **4. Comparison narrative** | 15 Dec | Narrative stored; neutrality check passed | `plan_comparison.md` Tasks 3, 5 |
| [x] | **5. Evaluation** | 16 Dec | `docs/evaluation.md` has the numbers below | below |
| [ ] | **6. Docs and demo** | 17 Dec | README current; demo script timed at 5–7 min; backup video recorded | below |
| [x] | **7. Freeze and laptop deployment** | 15 Dec | All tests pass, the stack starts from a stopped state, final commit | below |
| [x] | **8. Public deployment** | 16 Dec | The dashboard opens from a public address and asks for a password | `docs/deployment.md` |

Part 1: the GOTO pages were checked on 14 Dec by script against the page text, not by hand (`docs/evaluation.md`).

**Checkpoint, 13 Dec night:** if sending after approval does not work, ship without the approve button: a large file the script cannot handle is not sent, and a diligence gap asks for a cut file. No later part moves.

**Checkpoint, 15 Dec night:** if part 4 is not working, ship the comparison with the facts table only and move on to part 5.

## Part 0
- [x] New password in `TEST_DATABASE_URL`; `docker compose run --rm api pytest` passes (11 Dec: 259 passed, 5 skipped; 40 integration).
- [x] Gemini billing decided (11 Dec): stay on the free tier and wait for the quota to refresh. Model prices in `.env` are left empty for now.
- [x] C2 model chosen (D5.7): `gemini-3.8-flash`; page choice on `gemini-3.5-flash-lite`.
- [x] Commit the pending changes by file name (11 Dec); `secret.md` is now ignored.

## Part 5: evaluation
- [x] L3 citations of WIKA and GOTO checked (share correct): 22 of 40 supported by the cited page, 15 partly, 3 wrong. The 17 doubtful claims were checked by the author on 15 Dec; the other 22 rest on the pre-check (`docs/l3_citation_check.md`).
- [x] AKRA: selected pages vs the stored full-report result (12 Dec, `docs/evaluation.md`).
- [x] Page selection fallback (15 Dec): when the rules cannot find the financial statements, Python searches the page tops for the statement titles, then the model points to them; Python checks the pages (`page_selection.method`). Found with the XLSMART report, whose two-column layout broke the cash flow check.
- [x] Consistency: 3 case studies, 3 runs each, agreement of `risk_level` and `recommendation` (14 Dec: 9 of 9; limits in `docs/evaluation.md`). WIKA ran without L3.
- [x] Cost and duration per module (`python -m usage_report`, results in `docs/evaluation.md`). Gemini and embedding cost measured; OpenAI agents not recorded by n8n. **Still open:** the real Gemini price per model in `.env`, then rerun.
- [x] Comparison neutrality results (`docs/evaluation.md`, 12 Dec).

## Part 6: docs and demo
- [x] `SPEC.md` updated (L3, comparison, date 18 Dec).
- [x] README: architecture, L3 page selection, comparison and its limits, evaluation summary.
- [ ] Demo script: watchlist, suggestions, one batch, digest and decision, L3 checklist, comparison.
- [ ] Prepare reviews of AKRA, WIKA, GOTO in advance so the demo does not wait for a model.
- [x] Backup video (recorded 16 Dec with the JSMR and SMGR reports; edited 17 Dec).

## Part 7: freeze and laptop deployment
- [x] `pytest`, `npm run lint`, `npm run build` pass (16 Dec: 339 passed, 7 skipped; 46 integration).
- [x] `docker compose up -d --build` from a stopped state works (16 Dec: API, dashboard pages and n8n answer, the nine workflows in use are active; no new review was run, to save model quota).

## Part 8: public deployment
- [x] Choose where it runs (16 Dec: an AWS EC2 server with DuckDNS domains; `docs/deployment.md`).
- [x] Protect the dashboard and its API (16 Dec: one shared password; n8n behind its own login, webhook and API paths refused from outside). The stack came back after a reboot.
- [x] Email links point to the public address.

This replaces decision D4.11 (`fase4.md`: stay on `localhost`).

## Only if parts 0–5 finish early
- "Changes since the last review" on the report page.
- Score breakdown per metric on the ticker page.

## After the presentation
Automatic citation checking, backtest of the flags, US-market version.

Citation checking, noted 15 Dec:
1. Python: find each cited figure in the text shown on the cited page (not the hidden half of a spread) and on the pages next to it, converting thousands or millions. In the evaluation this would have caught the page that is one off, but not the wrong total or the wrong inference.
2. A second model for claims without figures and for whether the conclusion follows. It can be wrong too, so it flags claims for a person and does not correct them.
3. Scanned pages need OCR.

## Open for the author
The Phase 5 plan (D5.1) also includes about 30 hand-labelled articles for L2. It is **not** in this schedule. Keeping it needs about half a day of the author's time.
