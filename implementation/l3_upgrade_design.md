# L3 Upgrade: Automatic Page Selection and Analyst Checklist

**Status:** approved by the author (2026-12-11), including the analyst-route page selection. Plan: `implementation/plan_l3_upgrade.md`. Nothing here is built yet.

## 1. Intent

Full annual reports make L3 fail: a 27.1 MB report was rejected by Gemini and a report of about 245k input tokens timed out (`implementation/fase5.md` §9). Python will send Gemini only the pages an analyst needs, and L3 will answer a fixed list of items an analyst always looks for.

The production story: the company pays for the Gemini tokens, a report is analysed about once a year, and providing the report is the analyst's responsibility.

## 2. Goals and non-goals

Goals:
- AKRA, WIKA and GOTO reports go through L3 without a manual cut.
- Page citations keep referring to the **original** report.
- Every mandatory item is answered, as found with a page or as not found.
- The report page says which pages were read and which sections were not located.

Non-goals: OCR by our own code, sending extracted text instead of PDF.

Anti-goal: a result that says "the company does not disclose X" when the page was simply not selected.

## 3. Approaches

Checked on the GOTO 2025 (497 pages) and WIKA 2025 (1,115 pages) annual reports:
- Neither PDF has bookmarks. Both have a readable table of contents within the first 10 pages (GOTO page 4, WIKA page 8).
- The financial statements carry a **second** table of contents with their own page numbering (GOTO page 337, WIKA page 909).
- WIKA pages 900-908 have no extractable text (images, between the directors' statement and the statements; most likely the auditor's report).
- Printed numbers of the annual report are a constant offset from PDF pages in the samples read (GOTO +2, WIKA 0).
- Extracted text of a multi-column contents page can pair a number with the wrong title.

| Approach | Trade-off |
|---|---|
| A. Python searches each page for section headings | No model cost; cannot see image pages, so it fails on WIKA; matches the same words in unrelated chapters |
| B. A model reads only the first table of contents | Follows how an analyst starts; does not reach individual notes and nothing checks the answer |
| **C. Navigate like an analyst: model reads the contents, Python verifies** (approved) | One or two cheap model calls; more n8n steps |
| D. Analyst cuts the PDF by hand | No code; stays as the fallback |

## 4. Design

### 4.1 Page selection
The analyst's route: contents, then the financial statements, then the notes that matter. The model only **chooses from what the document lists**; Python turns choices into pages and checks them.

| Step | Who | Input | Output | Check | If it fails |
|---|---|---|---|---|---|
| 1. Main contents | Cheap Gemini model | First 15 pages as a PDF (read as pages, not extracted text) | Printed page ranges of risk management and of the MD&A sub-sections about financial position, results, cash flow and ability to pay | Python converts to PDF pages and finds the title on or near the first page | These chapters are listed as missing; steps 2-3 continue |
| 2. Statements front | Python | The statements' own contents page (searched in the whole file) | Every page from the start of the financial-statements chapter to the page before the notes | The statement titles appear on the expected pages | No trimming (see below) |
| 3. Notes | Python lists, model chooses | Numbered note headings with pages; the checklist | Note numbers per checklist item; a note runs to the next heading | Chosen numbers exist in the list | Heading keywords are used instead |
| 4. Verify and cut | Python | All ranges | Trimmed PDF (`pypdf`) and `page_map` | A cut file holds at most 300 pages; priority: statements front, notes, MD&A, risk management. Reports of at most 120 pages are not cut | A range that fails is reported, never guessed |

Observed in the real reports (step 2 does not depend on step 1):
- GOTO: statements contents on page 337, front pages 334-357, notes from page 358.
- WIKA: statements chapter starts at page 894 (image pages 900-908 are included), statements 910-914, notes from page 915.

**No trimming:** a PDF already within the cap is sent unchanged, so a hand-cut file works.

**When the note headings cannot be read** (`reason` = `no_notes` or `notes_truncated`, added 15 Dec) the statements are known, but no note can be chosen from an unreadable list: the whole notes range follows the statements (up to the cap), and `method` stays `rules` or `title_search`. The first case was UNVR, whose headings mix case on one bilingual line ("1. Informasi umum 1. General information"). The reader of headings was not changed: a failure to read them no longer drops the report.

**When the rules find no statements** (added 15 Dec), a longer report is not dropped and not sent whole. Two more steps follow, in this order:
- **Title search** (Python, `method` = `title_search`, before any model is asked): the first page whose top lines carry a statement of financial position title (Indonesian or English) with a cash flow statement title within the next 30 pages and the notes' first page within 60 pages of it. The notes are then read and chosen as usual. A title mentioned in the management discussion has no such pages after it.
- **Model** (`method` = `model_fallback`): used only when no statements are found (`reason` = `no_statements` in the outline response). Step 1 also asks the model for the chapter of the financial statements (`statements`; 9999 as its last page means "to the end"). Python accepts it only when:
- its title is on or near the first page, and
- a statement of financial position and a cash flow statement, in either language, are near its start.

Python then reads the notes inside that chapter (a notes header in either language), keeps the notes whose titles match the keyword list, and cuts as usual; when no notes header is found, or no note heading can be read inside it, the chapter goes as it is, up to the cap. `page_selection.method` is `model_fallback` (`rules` otherwise). Without an accepted chapter, `select-pages` answers `too_big` and the report becomes an L3 diligence gap, as before. Why: the rules read one layout at a time (the first miss was a two-column bilingual layout where the English twin splits "arus kas dari ... aktivitas"), and each new layout would need a new rule.

The model calls run in n8n, like every other model call in this project. The response keeps `page_map`, `total_pages`, `sections_found`, `sections_missing` (not in the report), `sections_cut` (in the report but over the page limit), `trimmed`.

### 4.2 Analyst checklist
`DocumentAnalysisOut` gains `analyst_checklist`: exactly one entry for each item, each with `status` (`found` | `not_found`), `summary`, `page_number`, `section`. The page rules are the same as for findings.

| Item | Question |
|---|---|
| `operating_cash_flow` | Does the profit turn into cash? |
| `debt_due_12m` | What falls due within 12 months, and can it be paid? |
| `covenant_breach` | Was a loan covenant breached or waived? |
| `contingencies_litigation` | Are there contingent liabilities, court cases or guarantees? |
| `related_party` | What flows to related parties? |
| `concentration` | Does the business depend on a few customers or suppliers? |
| `subsequent_events` | What changed after the reporting date? |

Auditor's opinion, going concern and the three figure checks stay as they are.

### 4.3 Citations and prompt
- `POST document-analysis` receives `page_selection` (`page_map`, `total_pages`, `sections_found`, `sections_missing`, `sections_cut`, `trimmed`). Python converts every page number to the original one before storing; a number outside the map is a 422.
- When `trimmed` is true the prompt says the file is a selection of pages: "not found" means not in the selected pages, never "not disclosed by the company".

### 4.4 n8n (C2)
Start from the current working copy of `c2_document_analysis.json`.
- After `Download PDF`: Python returns the contents pages and note list → Gemini chooses → Python verifies and cuts → native **Convert to File** → Gemini analyses that file.
- The Gemini Notebook still receives the **original** PDF.
- If `Choose pages` fails, the pages are chosen from the note titles. If a document endpoint fails, C2 records an L3 error; it never sends a report whole as a fallback (`l3_approval_design.md`).

### 4.5 Dashboard
Report page, L3 section: a checklist table (item, answer, page) and one line "N of M pages analysed" with the sections not located.

### 4.6 Reuse of stored results
`document-analysis/reuse` copies only analyses that contain `analyst_checklist`, so older results are analysed again. No migration: everything is stored inside `review.items.document_analysis`.

## 5. Testing
- Unit tests: page-number offset, statements and note detection, chapter verification, page cap, fallbacks, page-number conversion, checklist validation.
- Real reports: run the selection on AKRA, WIKA and GOTO and check the page list by hand. Test the model's reading of the contents pages and the note list before changing n8n.
- AKRA: compare the new result with the stored full-report result (figures, auditor's opinion, going concern, main findings).
- Input format: count the tokens of the same AKRA statement and note pages as PDF and as Markdown. PDF stays unless Markdown is clearly cheaper and keeps the tables and page numbers correct.

## 6. SPEC changes on approval
§5.2 and §5.4 (page selection, checklist, citations), §6 (report page), §8 (new endpoint), §10 (presentation date 2026-12-18).

## 7. Inputs needed from the author
The three report PDFs on this machine, for testing the selection before C2 is changed.

## 8. Left to the builder
Details not fixed in the plan, such as how the extracted text is cached.
