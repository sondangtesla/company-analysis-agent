# Demo Script (5–7 minutes)

On-screen labels are in Indonesian and are written as they appear.

## Prepare (before the presentation)

1. `docker compose up -d`, then open http://localhost:3000, http://localhost:5678 and the mailbox of `DIGEST_RECIPIENT`.
2. **Prepared batch:** on *Watchlist*, run AKRA (L1, L2, L3) and TLKM (L1, L2). Wait for the digest email. **Do not decide it.** AKRA reuses its stored annual-report analysis while the PDF is unchanged, so Gemini is not called.
3. **A suggestion to show:** add one new candidate row to the intake sheet and wait until it has a score. Do not review it.
4. Open the tabs: *Watchlist*, the AKRA report of the prepared batch, the email, *Bandingkan*.
5. Do not run L3 for WIKA: its Drive file is not the report that was analysed, so Gemini would be called.

AKRA and TLKM stay blocked for new batches until the prepared batch is decided.

## Script

| Time | Screen | Say | Do |
|---|---|---|---|
| 0:00 | Watchlist | Before a partnership or investment, someone has to check the other company: numbers, news and a 400-page annual report. This system does the collecting and the first analysis. A person decides. | |
| 0:45 | Watchlist | Python computes prices, ratios, flags and a 0–100 score every day. No model touches these numbers. | Point at a weak and a healthy score, the flags and the suggestion of the new candidate. |
| 1:30 | Watchlist | The analyst chooses what to review: quantitative, web research, annual report. | Select one partner that is not in the prepared batch, tick L1 and L2, *Jalankan review*. It runs while we continue. |
| 2:00 | AKRA report | One verdict per company, with the reasons and the gaps in the due diligence. | Show *Rekomendasi AI*, *Syarat yang disarankan*, *Celah due diligence*. |
| 2:30 | AKRA report, L2 | Every finding has a source and a date; Python measures how the share moved around it. | Show one insight and the article table. |
| 3:00 | AKRA report, L3 | The report has 453 pages. Only the pages that matter are sent, about 100, and page numbers still refer to the original file. | Show *halaman dianalisis*, the three figure checks (all match) and *Checklist analis*: operating cash flow (p. 307), covenants (p. 386). |
| 4:00 | Email | One email per batch, sorted by risk. | Open the prepared digest, press the decision button. |
| 4:15 | Decision page | The AI recommendation is pre-selected. The decision maker can overrule it, and both are stored. | Change nothing or one choice, add a note, save. |
| 4:45 | Bandingkan | For a stated need, the companies are put side by side. It never ranks them. | Pick AKRA, GOTO and WIKA, type one sentence of need, run. About 45 seconds; use the wait for the next line. |
| 5:30 | Bandingkan | Every claim cites a fact of its own company, and numbers must come from those facts. | Show strengths, weaknesses and one "tidak tersedia". |
| 6:00 | Batch review | What it does not do: page citations are not checked by machine, page selection can miss passages, and there is no login yet, so it runs on one machine. | Show the batch started at 1:30, finished or running. |
| 6:30 | | The system prepares the decision. It does not make it. | |

## If something fails

| Problem | Do instead |
|---|---|
| The live review is slow or fails | Carry on; open an earlier report from *Batch review*. |
| The email does not arrive | Open the batch in *Batch review* and press *Ambil keputusan*. |
| The comparison fails | Show the facts table, which needs no model. |
| Anything larger | Play the backup video. |

## Likely questions

- **How do you know the answers are right?** Python checks the structure and the numbers it computed, and three report figures are compared with yfinance. Page citations were checked on 40 claims: 22 supported by the cited page, 15 partly, 3 wrong or not on the page (`evaluation.md`).
- **Is it consistent?** Three companies, three runs each: the same risk level and recommendation in 9 of 9. All three are high risk, so this shows stability, not accuracy.
- **What did page selection miss?** For GOTO, several passages that answer checklist questions, among them customer concentration. "Not found" means not in the pages sent.
