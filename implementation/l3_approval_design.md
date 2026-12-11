# L3 Analyst Approval for Files the Script Cannot Handle

**Status:** approved by the author (2026-12-11). The roadmap dates do not move.

## 1. Intent

Page selection (`l3_upgrade_design.md`) works on the report formats it was tested on and can fail on others. A file it cannot handle must not go to Gemini whole without the analyst knowing: the analyst sees why, how big it is and how much of the monthly allowance is left, then approves or declines.

## 2. Goals, non-goals, anti-goals

- **Goals:** no large unhandled file reaches Gemini without approval; at most 3 approved whole files per month; a declined or unanswered request leaves a review based on the other modules (L1 and L2).
- **Non-goals:** OCR, dashboard login, approval by email, a second digest email.
- **Anti-goals:** a batch that waits for a person; paying for web research twice; a conclusion that changes after the decision was recorded.

## 3. Constraints

- 25 MB per file sent to Gemini (`L3_MAX_FILE_MB=25`), applied to what is actually sent: a 27 MB report whose cut is 6.6 MB passes.
- 1,000 pages per PDF (Gemini limit).
- 3 approved whole files per calendar month (`L3_WHOLE_FILE_QUOTA=3`), month in Asia/Jakarta.
- A completed review item is locked today (`reviews._check_writable`); decisions need batch status `awaiting_decision`.

## 4. Approaches

Where the approval happens:

| Approach | Trade-off |
|---|---|
| A. Check the file before the review starts | Decided before any cost; needs a new workflow and the start page waits while the file is read |
| **B. The review runs, L3 waits for approval (chosen)** | Never blocks the batch; the approval comes after the first conclusion |
| C. The workflow pauses until an email click | No dashboard change; the 60-minute batch timeout fails the batch |

How the document joins after approval:

| Approach | Trade-off |
|---|---|
| Start a new review | Cheapest to build; web research and conclusion are paid again |
| Hold the ticker until answered | Nothing runs twice; needs new batch rules and holds the decision |
| **Add the document afterwards (chosen)** | Only L3 and the conclusion run; a completed item must be writable in this one case |

## 5. Which files need approval

| Case | Sent to Gemini | Approval | Counts toward 3 |
|---|---|---|---|
| Same file already analysed for this ticker | Nothing, stored result is reused | No | No |
| Handled by the script | The cut file | No | No |
| Not handled, up to 120 pages | The whole file | No | No |
| Not handled, over 120 pages | The whole file, after approval | Yes | Yes |
| What would be sent is over 25 MB or 1,000 pages | Nothing; a diligence gap asks for a cut file | Not possible | No |

"Not handled" means one of: `no_statements` (wrong document, scan without text, English-only, unknown format), `no_notes` (note headings not read), `notes_truncated` (a heading numbered 3 to 10 above the last accepted note appears later; on eight real reports it gave no false alarm and caught every simulated break except the one at the very end of the list).

## 6. Behaviour

1. C2 reads the outline before anything leaves for Gemini, the notebook upload included.
2. When approval is needed, C2 records a request (file name, md5, pages, size, reason) and returns `awaiting_approval`. The conclusion is written from the other modules, with the diligence gap "Document analysis is waiting for analyst approval".
3. The report page shows the request: file, reason, pages, MB, estimated tokens (560 per page), allowance left this month, and two buttons: **Setujui kirim utuh** and **Tidak, pakai L1 dan L2 saja**.
4. **Decline:** nothing runs. The gap becomes "The analyst declined; this review does not use the document."
5. **Approve:** a small follow-up workflow runs C2 and then C3 for that review. The report is updated and shows the previous risk level and recommendation.

Rules:
- Approval is possible only while the batch is `awaiting_decision` and the ticker is undecided.
- While the follow-up runs, that ticker cannot be decided. A follow-up running for more than 15 minutes is marked failed.
- A decision recorded while the request is open closes the request.
- A failed follow-up keeps the first conclusion and can be retried; the same file counts once per month.
- The follow-up sends the file whose md5 was approved. If the newest file in the Drive folder changed, a new request is made.
- With the allowance used up, the approve button is disabled and says when it renews.

## 7. What changes

- `page_selection.py`: report the reason, add the truncated-list check; file size and page limits.
- Migration 010 `review.document_approvals` (one row per review item: file, reason, status `pending|running|done|failed|declined|closed`, timestamps, previous risk level and recommendation). The comparison migration becomes 011.
- API: record a request (n8n); approve or decline (dashboard); the report response carries the request and the allowance left. `document-analysis` and `assessment` accept a completed item only while its follow-up is `running`.
- n8n: one branch in C2; one new follow-up workflow (webhook, C2, C3).
- Dashboard: the approval card on the report page.
- SPEC §5.2, §5.4, §6, §7, §8.

## 8. Testing

Python tests for each row of section 5, the monthly count (month boundary, same file twice), the write rules for a completed item, and approval against a recorded decision. One manual run of approve and one of decline with the 340-page sustainability report.

## 9. Calls made in this design, for the author to check

- Unhandled files up to 120 pages go without approval and do not count.
- A cut-short note list is treated like any other unhandled file: declining means no document analysis at all.
- Declining is final for that review; the next review asks again.
- No second digest email: the decision page and report show the updated conclusion.

## 10. Left to the builder

Endpoint paths and payload names, card layout, wording of the gaps in the output language.
