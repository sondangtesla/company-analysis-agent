# n8n guide: L3 page selection in C2

C2 no longer sends the whole annual report to Gemini. The API reads the structure of the PDF, a small Gemini call chooses the chapters and notes, and Gemini analyses only those pages and answers the seven analyst questions.

## Import

WF-C calls C2 by its workflow id, so import **into the existing workflow**. A new workflow would get a new id and WF-C would keep calling the old one.

1. Optional safety copy: open **C2 Document analysis**, menu **⋯ → Download**.
2. On that canvas press **Ctrl+A**, then **Delete**.
3. Menu **⋯ → Import from file** → `n8n/workflows/c2_document_analysis.json`.
4. **Save**, then **Publish**.
5. Check that no node shows a warning. The credentials are the ones C2 and the check workflow already use.

The API must be running with this branch (`docker compose up -d --build api`).

## What happens after `Download PDF`

| Route (from `Outline`) | When | Path |
|---|---|---|
| `cut` | Structure recognised and more than 120 pages | `Contents file` → `Choose pages` → `Read selection` → `Select pages` → cut file (at most 300 pages) |
| `whole` | At most 120 pages | `Select pages` with no choices → the original file (an unlocked copy when the PDF is encrypted) |
| `needs_approval` | Structure not recognised and more than 120 pages | `Request approval` → `Return awaiting approval`; nothing is sent until the analyst approves |
| `too_big` | Over 25 MB or 1,000 pages | L3 error |

- The notebook is created only when a file is going to be analysed. `Upload PDF to notebook` still receives the **original** file.
- A failing `Choose pages` does not stop the run: the pages are then chosen from the note titles.
- A failing `Outline` or `Select pages` is recorded as an L3 error. The report is never sent whole as a fallback.
- Cited page numbers are stored, and written to the notebook note, as pages of the original PDF.

## Check after the import

1. Run a review with L3 for a company whose annual report is in Drive.
2. A PDF analysed before the checklist existed is analysed again; this is expected.
3. In the execution of C2:
   - `Outline` shows `route: cut` and the note list;
   - `Select pages` shows `page_map` and `sections_missing`;
   - the run ends at `Return stored`.
4. In the report, open three cited pages in the **original** PDF and check that they show what the finding says.

## Approval and the follow-up workflow (WF-F)

A report that needs approval is analysed later by **WF-F Document follow-up**: it runs C2 again for that review and then C3, so only the document analysis and the conclusion run again. WF-C does not change.

**Two emails.** While a document is open, WF-C sends the **analyst alert** (solid red box) instead of the decision email. WF-F is called when the analyst approves or declines, and sends the email that is then due: the decision email once every document of the batch is answered, or the alert again when the approved analysis failed. The alert goes to `ANALYST_RECIPIENT`; leave it out of `.env` to use `DIGEST_RECIPIENT`.

1. Import C2 again into the existing workflow (see **Import** above), save and publish.
2. Create a new workflow, menu **⋯ → Import from file** → `n8n/workflows/wf_f_document_followup.json`.
3. Check that `Follow-up webhook`, `Get review`, `POST failure`, `Batch` and `POST email-sent` use the credential **FastAPI secret**, that `Send email` uses the **Gmail account** credential of WF-C, and that `Run C2` and `Run C3` point to **C2 Document analysis** and **C3 Synthesis**. If WF-F already exists, import into it (Ctrl+A, delete, import) so the webhook address stays the same.
4. **Save**, then **Publish**.
5. Add this line to `.env`, then recreate the API so it reads it:

```
N8N_FOLLOWUP_WEBHOOK_URL=http://n8n:5678/webhook/document-followup
```

```powershell
docker compose up -d api
```

### Check

Use a report the page selection cannot handle that has more than 120 pages (for example a sustainability report) as the report of one company, and run a review with L3.

1. C2 ends at `Return awaiting approval`; `Analyze report` and `Create notebook` did not run.
2. Only the red email **Perlu persetujuan analis** arrives. The decision page lists the ticker under "Menunggu dokumen" and its decision cannot be saved.
3. Decline once with **Tidak, pakai L1 dan L2 saja**: nothing is analysed, and the decision email arrives with "Dokumen tidak dipakai".
4. Save the decision, run a new review, and approve with **Setujui kirim utuh**: WF-F runs C2 and C3, the card shows the previous risk level, and the decision email arrives afterwards.
