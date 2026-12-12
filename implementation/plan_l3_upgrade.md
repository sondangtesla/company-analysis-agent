# L3 Upgrade Implementation Plan

> Progress is tracked with the checkboxes below and summarised in `implementation/roadmap_18dec.md`.

**Goal:** Send Gemini only the pages an analyst needs, and answer a fixed analyst checklist.

**Architecture:** Python reads the structure of the PDF (page-number offset, financial statements, note list). A cheap Gemini call in n8n chooses chapters and notes. Python verifies the choices, cuts the PDF and returns a page map; cited pages are converted back to original numbers before storing.

**Tech stack:** FastAPI, Pydantic, `pypdf`, n8n native nodes, Gemini, Next.js.

**Spec:** `implementation/l3_upgrade_design.md`

## Global constraints
- New dependency: `pypdf>=5` only.
- `L3_PAGE_CAP` = 120: reports of at most this many pages are not cut. `L3_CUT_PAGE_CAP` = 300: most pages of a cut file (both environment overrides; the second was added on 2026-12-11 after the WIKA run). Contents pages sent to the selection model: the first 15.
- Gemini accepts at most 1,000 pages per PDF.
- Selection model: `gemini-3.5-flash-lite`.
- The model only chooses; Python computes and verifies every page number.
- Page numbers stored in the database are original PDF page numbers (first page = 1).
- The Gemini Notebook receives the original PDF.
- No database migration.
- Repository content in English; user-facing text in Bahasa Indonesia.
- n8n: native nodes only.
- Commit only after the author approves; add files by name, never `git add -A`.

## Review focus
1. Image-only auditor pages: included because the statements front is taken whole (Task 1).
2. A model returning chapters or notes that do not exist: dropped and reported, never guessed (Task 1).
3. A report over 1,000 pages whose statements are not found: clear L3 gap, not a Gemini error (Task 2, Task 4).
4. An encrypted or broken PDF: 422 with a readable message (Task 2).
5. A model citing a page beyond the trimmed file: 422 and retry (Task 3).

---

### Task 1: Document structure and selection (pure Python)

**Files:** create `backend/page_selection.py`, `backend/tests/test_page_selection.py`; modify `backend/schemas.py`, `backend/config.py`.

**Interfaces (produces):**
```python
# schemas.py (StrictModel)
class ChapterChoice:    key: Literal["risk_management", "mda"]; printed_start: int; printed_end: int   # end >= start >= 1
class SelectionChoices: chapters: list[ChapterChoice] = []; notes: list[int] = []

# page_selection.py (frozen dataclasses)
Note(number: int, title: str, page: int)
Statements(start: int, notes_start: int, notes_end: int)
Outline(total_pages: int, offset: int | None, statements: Statements | None, notes: list[Note])
Selection(page_numbers: list[int], total_pages: int, sections_found: list[str],
          sections_missing: list[str], trimmed: bool, too_long: bool, sections_cut: list[dict])

def read_outline(pages: Sequence[str]) -> Outline
def select_pages(pages: Sequence[str], outline: Outline, choices: SelectionChoices, cap: int) -> Selection
```
Section keys: `statements`, `notes`, `risk_management`, `mda`. All page numbers are 1-based PDF pages.

**Rules for `read_outline`** (all text matching ignores case):
- `offset` = most common `pdf_page - printed` over pages with a line that is only a number among their first 4 or last 3 non-empty lines; only `0 <= offset <= 20`, at least 5 supporting pages, else `None`.
- Statements contents page = the first page containing (`daftar isi` or `table of contents`) and `laporan posisi keuangan` and `catatan atas laporan keuangan`.
- `Statements.start` = the nearest page up to 20 pages before it that has fewer than 100 characters and begins with the words `laporan keuangan` or `financial report` (line breaks ignored); otherwise 15 pages before it.
- `notes_start` / `notes_end` = first / last page after the contents page with a line starting `catatan atas laporan keuangan` among its first 10 lines.
- Note headings inside that range: `^(\d{1,2})\.\s+([A-Z][A-Z ,()/&'-]{3,})`. Matched case-sensitively. A number is accepted only when it is the previous one + 1 or + 2. The title stops before the next digit.
- Added after the real-report check: bilingual headings in title case (`4. Kas dan Setara Kas  4. Cash and Cash Equivalents`), the English twin on the same line or after an Indonesian title wrapped onto up to two more lines. Every word of the Indonesian title is capitalised except connectors, which keeps numbered lists inside a note out of the sequence.

**Rules for `select_pages`:**
- `trimmed = False` with every page when `total_pages <= cap` or `statements` is `None`; `too_long` is true when not trimmed and `total_pages > 1000`.
- `statements`: every page from `start` to `notes_start - 1`.
- `notes`: each chosen note from its page to the next note's page inclusive (last note: to `notes_end`). When no chosen number exists, take notes whose title contains `pinjaman|utang|berelasi|komitmen|kontinjensi|peristiwa|kelangsungan|konsentrasi|loan|related|commitment|contingen|subsequent|going concern|concentration`.
- Chapters: PDF page = printed + `offset`. Accepted only when one of the pages `start-2 .. start+2` contains `manajemen risiko|risk management` (risk) or `pembahasan manajemen|management.{0,3}discussion` (mda); without an offset, rejected.
- Pages are added in the order statements, notes, risk_management, mda until `cap`.

- [x] **Step 1: Write the failing tests**

```python
from page_selection import read_outline, select_pages
from schemas import SelectionChoices

FILLER = "uraian kegiatan usaha perseroan " * 10

def report(total: int = 300) -> list[str]:
    pages = [FILLER] * total
    for p in range(3, 200):                      # annual report part: PDF page = printed + 2
        pages[p - 1] = f"PT Contoh Tbk\nLaporan Tahunan 2025\n{p - 2}\n{FILLER}"
    pages[101] += "\nManajemen Risiko"
    pages[199] = "LAPORAN\nKEUANGAN"             # page 200: chapter divider
    pages[200:209] = [""] * 9                    # pages 201-209: scanned auditor report
    pages[209] = "Daftar Isi\nTable of Contents\nLaporan Posisi Keuangan 1\nCatatan atas Laporan Keuangan 6"
    for p in range(211, 216):
        pages[p - 1] = "LAPORAN POSISI KEUANGAN\n" + FILLER
    for p in range(216, 291):
        pages[p - 1] = "CATATAN ATAS LAPORAN KEUANGAN\n" + FILLER
    for p, heading in ((220, "1. UMUM"), (230, "2. PINJAMAN BANK"), (240, "3. PIHAK BERELASI"),
                       (250, "4. PERISTIWA SETELAH PERIODE PELAPORAN")):
        pages[p - 1] += "\n" + heading
    return pages

def choose(**kw):
    return SelectionChoices.model_validate(kw)

def run(choices, cap=120, pages=None):
    pages = pages or report()
    return select_pages(pages, read_outline(pages), choices, cap)

def test_outline_finds_offset_statements_and_notes():
    o = read_outline(report())
    assert o.offset == 2
    assert (o.statements.start, o.statements.notes_start, o.statements.notes_end) == (200, 216, 290)
    assert [(n.number, n.page) for n in o.notes] == [(1, 220), (2, 230), (3, 240), (4, 250)]

def test_takes_whole_front_with_scanned_pages_and_the_chosen_note():
    s = run(choose(notes=[2]))
    assert s.trimmed and s.page_numbers == list(range(200, 216)) + list(range(230, 241))

def test_chapter_is_accepted_only_with_its_title():
    s = run(choose(chapters=[{"key": "risk_management", "printed_start": 100, "printed_end": 104},
                             {"key": "mda", "printed_start": 50, "printed_end": 52}]))
    assert set(range(102, 107)) <= set(s.page_numbers) and 52 not in s.page_numbers
    assert "risk_management" in s.sections_found and "mda" in s.sections_missing

def test_unknown_note_numbers_fall_back_to_titles():
    s = run(choose(notes=[99]))
    assert {230, 240, 250} <= set(s.page_numbers) and 225 not in s.page_numbers

def test_cap_keeps_the_statements_first():
    s = run(choose(notes=[2]), cap=20)
    assert len(s.page_numbers) == 20 and set(range(200, 216)) <= set(s.page_numbers)

def test_small_file_is_not_trimmed():
    s = run(choose(), cap=400)
    assert not s.trimmed and not s.too_long and len(s.page_numbers) == 300

def test_long_file_without_statements_is_too_long():
    s = run(choose(), pages=[FILLER] * 1100)
    assert not s.trimmed and s.too_long and "statements" in s.sections_missing
```

- [x] **Step 2:** `docker compose run --rm api pytest tests/test_page_selection.py -v` → FAIL, module not found.
- [x] **Step 3:** Implement; add `L3_PAGE_CAP` to `config.py`.
- [x] **Step 4:** Same command → 7 passed (9 with the receivables and bilingual-heading tests added during the work). Checked on real reports: GOTO 37 of 37 notes, statements from page 334, notes from 358; WIKA 60 of 60 notes, statements from page 894, notes from 915.
- Second round on seven more files (AKR annual and interim, Astra, BCA, Telkom, UNVR and WIKA interim): eight of the nine reports now read with no gap in the note numbers; UNVR is a scan without text and is sent whole. Rules changed: the notes header may wrap and the statement-page footnote is ignored; no trimming when the cash flow statement is not before the notes or no note heading is read; "kegiatan" counts like "aktivitas"; the statement of financial position stands in for an image-only contents page; wrapped and bracketed note titles are read in full; the fallback also takes `hutang`, `obligasi` and `ikatan`. 17 tests.
- [x] **Step 5:** Commit after approval: `feat: read report structure and select pages`. Committed in `658b894`.

### Task 2: PDF handling, endpoints, selection prompt and command line

**Files:** modify `backend/page_selection.py`, `backend/main.py`, `backend/schemas.py`, `backend/requirements.txt`, `backend/tests/test_page_selection.py`, `backend/tests/test_prompt_examples.py`; create `n8n/prompts/page_selection.md`.

**Interfaces:**
- Consumes: `read_outline`, `select_pages`, `SelectionChoices`.
- Produces: `LazyPages(reader)`, a `Sequence[str]` that extracts a page only when read and caches it; `build_pdf(pdf: bytes, page_numbers: list[int]) -> bytes`.
- `POST /documents/outline` (dependency `N8N`, raw `application/pdf`) → `{total_pages, needs_selection, too_long, contents_pdf_base64, notes: [{number, title, page}]}`; `needs_selection` = longer than the cap and statements found.
- `POST /documents/select-pages?choices=<SelectionChoices JSON>` (same auth and body) → `{pdf_base64 | null, page_map, total_pages, sections_found, sections_missing, sections_cut, trimmed, too_long}`.
- A PDF that cannot be opened, or invalid `choices`, is a 422.
- Both endpoints are plain `def` (CPU work off the event loop) and share the extracted text of the last 2 files, keyed by the md5 of the body.

- [x] **Step 1: Write the failing tests**

```python
import io
from pypdf import PdfReader, PdfWriter
from fastapi.testclient import TestClient
import config, page_selection
from main import app

def blank_pdf(pages: int) -> bytes:
    writer, out = PdfWriter(), io.BytesIO()
    for n in range(1, pages + 1):
        writer.add_blank_page(width=100 + n, height=100)
    writer.write(out)
    return out.getvalue()

def post(monkeypatch, path, body):
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", "s")
    return TestClient(app).post(path, content=body,
                                headers={"X-Webhook-Secret": "s", "Content-Type": "application/pdf"})

def test_build_pdf_keeps_the_chosen_pages_in_order():
    result = PdfReader(io.BytesIO(page_selection.build_pdf(blank_pdf(5), [2, 4])))
    assert [float(p.mediabox.width) for p in result.pages] == [102, 104]

def test_outline_of_a_short_file_needs_no_selection(monkeypatch):
    r = post(monkeypatch, "/documents/outline", blank_pdf(3))
    assert r.status_code == 200 and r.json()["needs_selection"] is False

def test_select_returns_no_file_when_not_trimmed(monkeypatch):
    r = post(monkeypatch, "/documents/select-pages?choices={}", blank_pdf(3))
    assert r.json()["pdf_base64"] is None and r.json()["page_map"] == [1, 2, 3]

def test_broken_file_is_422(monkeypatch):
    assert post(monkeypatch, "/documents/outline", b"not a pdf").status_code == 422
```

- [x] **Step 2:** Add `pypdf>=5` to `requirements.txt`, `docker compose up -d --build api`, run the tests → FAIL.
- [x] **Step 3:** Implement.
- [x] **Step 4:** Write `n8n/prompts/page_selection.md`: attached are the first pages of an annual report; return only JSON `SelectionChoices`: printed page ranges of risk management and of the MD&A parts on financial position, results, cash flow and ability to pay; and the note numbers from `{note_list}` that answer the seven checklist questions. Choose only what is listed; leave out what is not. Add an example output and the `("page_selection.md", SelectionChoices)` case to the prompt-example test.
- [x] **Step 5:** Add `if __name__ == "__main__":` taking a PDF path: print offset, statements range and note list, and write `<name>.contents.pdf` and `<name>.prompt.txt` next to the file; with `--choices '<json>'` also print the selected pages and missing sections.
- [x] **Step 6:** `docker compose run --rm api pytest tests/test_page_selection.py -v` → 41 passed (page selection and route rules together); on the host, `python -m pytest tests/test_prompt_examples.py -v` in `backend/` → pass.
Changed while building (2026-12-11):
- Invalid `choices` are not a 422: they are treated as empty and reported as `choices_ignored`, so a bad model answer never leads to a whole report being sent.
- The outline also returns `route`, `reason`, `file_bytes`; the selection also returns `too_big` and `choices_ignored`, and an unlocked copy when the source is encrypted.
- The contents file is the first 15 pages plus a table of contents found later (AKRA: page 22).
- The command line takes `--choices-file` (PowerShell strips the quotes of inline JSON) and also writes `<name>.selected.pdf`.
- Rebuilding the API image upgraded the unpinned libraries; all tests pass with the new versions.

- [x] **Step 7:** Commit after approval: `feat: page selection endpoints`. Committed in `658b894`.

### Gate between Task 2 and Task 3: real reports

Both untested assumptions are checked here, before any n8n change.

- [x] Copy the GOTO, WIKA and AKRA annual reports into `backend/data/` and add `backend/data/` to `.gitignore`. (`Laporan_Keuangan_WIKA2025.pdf` is the sustainability report; use `WIKA2025.pdf`.)
- [x] `docker compose run --rm api python -m page_selection data/<file>.pdf`. Expected: GOTO statements from 334, notes from 358; WIKA statements from 894, notes from 915. The note list reads like the notes of the report.
- [ ] **(author)** Import `n8n/workflows/l3_page_selection_check.json`, run it with the AKRA, GOTO and WIKA reports, and look through each downloaded `selected.pdf`. The workflow replaces the AI Studio check (2026-12-11); its nodes move into C2 in Task 4.
  - Real model, AKRA statements 30 Sep 2026 (146 pages): 55 pages, every chosen note complete. It left out note 5 (trade receivables), where the credit-loss allowance rose from Rp106 to Rp185 billion. The prompt now asks for that note; the title keywords used when the model fails still skip it. A statements-only file has no risk-management or MD&A chapter, so Task 4 must word these as not part of the document.
  - Real model, AKRA annual report 2025 (453 pages): 101 pages, all four sections found, the chapter ranges match the table of contents. GOTO is not run yet.
  - Real model, WIKA annual report 2025 (1,115 pages): **fails the gate**. The 120-page cap leaves no room for the MD&A (found at 357-392, reported as missing) and drops 6 of 36 risk-management pages; everything fits in 162 pages (7.5 MB). Notes 7-9 (retention, gross amount due, unbilled receivables) were not chosen.
  - Fixed the same day: the 180-page cut limit, MD&A before risk management, `sections_cut` apart from `sections_missing`, every kind of receivable in the prompt and the title keywords. The same WIKA choices plus notes 7-9 give 164 pages with everything included. The real model then chose notes 6-10 and 27, but took a longer MD&A (357-417 instead of 357-392; the extra pages are use of proceeds, related parties and KPIs), so 11 of 36 risk-management pages, including part of the risk profile table, did not fit 180 pages. Everything fits in 191. The author then set the cut limit to 300 and ended the gate testing (2026-12-11).
- [ ] Fix rules until they hold, adding a test for each case found.
- [ ] Count tokens of the same AKRA pages as PDF and as Markdown; PDF stays unless Markdown is clearly cheaper and tables and page numbers stay correct.
- [ ] If a report still cannot be selected correctly by midday 13 Dec, cut that one by hand and continue.

Found while testing real files, to cover in this task: some reports are AES-encrypted (Astra), so require `pypdf[crypto]` and make the cut file readable without a password; warn the analyst when no financial statements are found (wrong document, or a scan without text).

### Task 3: Checklist schema, page conversion and reuse

**Files:** modify `backend/schemas.py`, `backend/reviews.py`, `backend/api_models.py`, `backend/tests/test_review_schemas.py`, `backend/tests/test_reviews_integration.py`.

**Interfaces (produces):**
- `CHECKLIST_ITEMS = ("operating_cash_flow", "debt_due_12m", "covenant_breach", "contingencies_litigation", "related_party", "concentration", "subsequent_events")`
- `ChecklistItemIn {item, status: "found"|"not_found", summary: str|None, page_number: int|None, section: str|None}`; `found` requires `summary` and `page_number`; `not_found` forbids `page_number`.
- `DocumentAnalysisOut.analyst_checklist: list[ChecklistItemIn]` (each item exactly once); `.page_selection: PageSelectionIn | None` with `{page_map, total_pages, sections_found, sections_missing, sections_cut, trimmed}`.
- `reviews.remap_pages(payload: dict, page_map: list[int]) -> None`: rewrites every `page_number` in findings, checklist, figure checks, auditor opinion and going concern; raises `Invalid` for a number outside `1..len(page_map)`.
- `api_models.DocumentAnalysisReport` gains `analyst_checklist: list[ChecklistEntry] = []` and `page_selection: PageSelectionReport | None = None`.

- [x] **Step 1: Write the failing tests** (reuse the valid L3 body already in `test_review_schemas.py`, named here `valid_l3()`; add `analyst_checklist` to it and to the integration test body)

```python
def checklist():
    rows = [{"item": i, "status": "not_found"} for i in CHECKLIST_ITEMS]
    rows[0] = {"item": CHECKLIST_ITEMS[0], "status": "found", "summary": "Arus kas operasi positif.", "page_number": 2}
    return rows

def test_checklist_needs_every_item_once():
    with pytest.raises(ValidationError):
        DocumentAnalysisOut.model_validate({**valid_l3(), "analyst_checklist": checklist()[:-1]})

def test_found_item_needs_a_page():
    rows = checklist()
    del rows[0]["page_number"]
    with pytest.raises(ValidationError):
        DocumentAnalysisOut.model_validate({**valid_l3(), "analyst_checklist": rows})

def test_remap_pages_to_original_numbers():
    payload = {"disclosed_risks": [{"page_number": 2}], "narrative_vs_numbers": [], "new_insights": [],
               "analyst_checklist": [{"page_number": None}], "figure_checks": [{"page_number": 1}],
               "auditor_opinion": {"page_number": 3}, "going_concern": {"page_number": None}}
    reviews.remap_pages(payload, [100, 110, 250])
    assert payload["disclosed_risks"][0]["page_number"] == 110
    assert payload["auditor_opinion"]["page_number"] == 250

def test_remap_rejects_a_page_outside_the_file():
    payload = {"disclosed_risks": [{"page_number": 9}], "narrative_vs_numbers": [], "new_insights": [],
               "analyst_checklist": [], "figure_checks": [], "auditor_opinion": {}, "going_concern": {}}
    with pytest.raises(reviews.Invalid):
        reviews.remap_pages(payload, [100])
```

Integration test `test_reuse_skips_results_without_checklist`: store an item, remove `analyst_checklist` from its `document_analysis` with SQL, call reuse from a second item of the same ticker and md5 → `reused` is false.

- [x] **Step 2:** `docker compose run --rm api pytest tests/test_review_schemas.py -v` → FAIL.
- [x] **Step 3:** Implement. In `store_document_analysis`, remap before the insight rows are built, so `rag.insights.page_number` is original too; keep `page_selection` inside `document_analysis`. In the reuse query add `and document_analysis ? 'analyst_checklist'`.
- [x] **Step 4:** `docker compose run --rm api pytest` → all pass; integration tests need a working `TEST_DATABASE_URL`.
Done on 2026-12-11 (246 tests and 30 database tests pass). Changed while building:
- `page_selection` accepts the `select-pages` response as it is (extra fields are ignored) and rejects a page map that is not increasing or leaves `1..total_pages`.
- Pages are converted before the embedding call, so a wrong page costs nothing; the 422 names every field outside the file.
- The checklist section, output shape and example of `document_analysis.md` were added here (part of Task 4 Step 1), because the prompt example is a test of this endpoint.
- Until Task 4 is imported, the current C2 sends no checklist and its L3 result is rejected with 422.

- [x] **Step 5:** Commit after approval: `feat: analyst checklist and original page citations`. Committed in `7a8af57`.

### Task 4: Prompt and C2 workflow

**Files:** modify `n8n/prompts/document_analysis.md`, `n8n/workflows/c2_document_analysis.json`; create `docs/n8n-guide-l3-upgrade.md`.

- [x] **Step 1:** In the prompt add placeholder `{page_note}`: when trimmed, "The attached file is a selection of pages from the report. 'not found' means not in these pages; never state that the company does not disclose something."; otherwise empty. Add a CHECKLIST section with the seven questions from the spec, add `analyst_checklist` to the output shape, and add the seven entries to the example output. (The CHECKLIST section, output shape and example are done; `{page_note}` is still to do.)
- [x] **Step 2:** In `backend/`, run `python -m pytest tests/test_prompt_examples.py -v` on the host (skipped inside Docker) → 4 passed.
Interim reports (added 2026-12-11): most quarterly files are unaudited and cover only part of a year. The analysis must state the period and audit status it read from the file, and must not read interim figures as full-year figures (this includes the comparison with the yfinance figures). Add this rule to the prompt in Step 1.

- [x] **Step 3:** Draft the nodes after `Download PDF` (`Upload PDF to notebook` stays on the original):
  `Outline` (HTTP Request, binary body `data`, header credential, timeout 600000, On Error: Continue) → `Route` (Switch on `route`, see `plan_l3_approval.md` Task 3).
  True: `Contents file` (Convert to File, `contents_pdf_base64`) → `Choose pages` (Gemini, document, `gemini-3.5-flash-lite`, prompt from `page_selection.md`) → `Restore PDF` (Merge with the `Download PDF` output) → `Select pages` (HTTP Request, query `choices` = the model text, fence removed; `{}` when `Choose pages` failed) → `Trimmed?` → `Trimmed file` (Convert to File) → `First attempt`.
  `whole`, or an approved file: `Select pages` with `{}` and use its `pdf_base64` when present (unlocked copy), else the downloaded file. `too_big` or `too_long`: `Input error` asking for a cut file. When `Outline` or `Select pages` itself fails: L3 error as a diligence gap; a file is never sent whole as a fallback.
  `Build prompt` carries the new prompt. `Build body` adds `page_selection` = the `Select pages` response without `pdf_base64` and `too_long` (omitted when nothing was trimmed) and a second `llm_usage` entry with step `page_selection`.
Done on 2026-12-11. Checked with a copy of C2 in a throwaway n8n, with stand-ins for Drive, Gemini, the notebook and the two database endpoints: cut, whole, needs approval and unreadable files, one 422 retry, and notebook page numbers. Changed while building:
- `Restore PDF` is not used in C2; `Selection input` (Set) attaches the downloaded file for both the cut and the whole route, and `Analysis file` is the one node the prompt reads the PDF from.
- The notebook note converts page numbers to the original ones.
- The analysis model chosen in n8n (Gemini 3.8 Flash) is kept.
- Interim reports are handled in the prompt only. An interim report of a past year would still be compared with the full-year yfinance figures.
- `needs_approval` records an L3 error until the approval step exists.

- [x] **Step 4 (author):** Decide the C2 model (D5.7), import, connect credentials.
- [x] **Step 5 (author):** Run the AKRA review. Expected: `Return stored`; checklist has 7 rows; three checked page citations are correct in the **original** PDF.
Real run on 2026-12-11 (AKRA, review ea5c4f9d): stored, 100 of 453 pages, 7 of 7 checklist items found, three figures match yfinance, no section missing. The author checked the cited pages. The export of the running C2 matches the file in the repository.

- [x] **Step 6:** Review the export, commit after approval: `feat: C2 analyses selected pages`. Committed in `7a8af57`.

### Task 5: Report page

**Files:** modify `frontend/src/components/report/report-sections.tsx`, `frontend/src/lib/i18n/id.ts`, `frontend/src/lib/api-types.ts` (generated).

- [x] **Step 1:** `npm run gen:api` in `frontend/`.
- [x] **Step 2:** In `DocumentBlock`, add a checklist table (item label, answer or "Tidak ditemukan", page) above the three finding lists, and one line "N dari M halaman dianalisis" with the missing sections. Replace `citationNote` text with: page numbers refer to the original report and are produced by the model without automatic verification. Old reports without a checklist render as before.
- [x] **Step 3:** `npm run lint` and `npm run build` → no errors.
- [x] **Step 4:** `docker compose up -d --build dashboard`; check one new and one old report in the browser.
Done on 2026-12-11. The note also lists sections that did not fit the page limit. An old report was checked on the real dashboard; the checklist and page note were checked with a temporary dashboard copy reading sample data, because no review with a checklist is stored yet.

- [x] **Step 5:** Commit after approval: `feat: show analyst checklist on the report page`. Committed in `7a8af57`.
