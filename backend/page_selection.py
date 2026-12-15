"""Chooses the pages of an annual report that L3 sends to Gemini (implementation/l3_upgrade_design.md §4.1).

The route is the analyst's: the contents pages, then the financial statements, then the notes that matter. A model
only chooses from what the document lists (`SelectionChoices`); this module finds the pages and checks them. All page
numbers here are 1-based PDF pages unless a name says `printed`.
"""
from __future__ import annotations

import argparse
import base64
import io
import logging
import re
import threading
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import ValidationError
from pypdf import PdfReader, PdfWriter

from json_fence import strip_json_fence
from schemas import SelectionChoices

logger = logging.getLogger(__name__)
# In the repository, or in the container when n8n/ is mounted at /n8n for the manual check.
PROMPT_FILE = Path(__file__).resolve().parents[1] / "n8n" / "prompts" / "page_selection.md"

GEMINI_MAX_PAGES = 1000
CONTENTS_PAGES = 15           # what the model reads to find the chapters
CONTENTS_SEARCH_PAGES = 40    # a table of contents behind a long opening is still looked for here
CONTENTS_TITLE = re.compile(r"daftar isi|table of contents")
OFFSET_SAMPLE_PAGES = 60      # the annual report's own numbering is read from its first pages
OFFSET_MIN_SUPPORT = 5
DIVIDER_SEARCH_PAGES = 20
FRONT_FALLBACK_PAGES = 15
SECTION_ORDER = ("statements", "notes", "mda", "risk_management")   # also the priority under the page cap

NOTES_HEADER = "catatan atas laporan keuangan"
# Statement pages carry the sentence "Catatan atas laporan keuangan ... merupakan bagian yang tidak terpisahkan".
FOOTNOTE = re.compile(r"terlampir|merupakan bagian|tidak terpisahkan")
HEADER_LINES = 10             # a page header is looked for in these first lines
# A body line of the last statement. A two-column layout puts the English twin between the words:
# "ARUS KAS DARI CASH FLOWS FROM / AKTIVITAS OPERASI OPERATING ACTIVITIES".
CASH_FLOW = re.compile(r"arus kas dari .{0,40}?(?:aktivitas|kegiatan)")
POSITION_HEADER = "laporan posisi keuangan"
FRONT_SEARCH_PAGES = 40       # how far before the notes the first statement can be
# The model has pointed to the financial statements (the rules could not): the chapter is kept only when its
# first pages hold a statement of financial position and a cash flow statement, in either language.
POSITION_TITLE = re.compile(r"laporan posisi keuangan|statements? of financial position|balance sheets?")
CASH_FLOW_TITLE = re.compile(r"laporan arus kas|statements? of cash flows?")
NOTES_HEADERS = (NOTES_HEADER, "notes to the consolidated financial statements", "notes to the financial statements")
MODEL_SEARCH_PAGES = 60       # how far into the chapter the two statements are looked for
TITLE_LINES = 15              # a statement title is looked for in these first lines of a page
TITLE_CASH_FLOW_PAGES = 30    # the cash flow statement follows the statement of financial position this closely
TITLE_NOTES_PAGES = 60        # and the notes follow within this many pages of it
DIVIDERS = ("laporan keuangan", "financial report")               # a chapter divider the rules have always known
ANY_DIVIDERS = (*DIVIDERS, "financial statements", "consolidated financial statements")
TRUNCATION_REACH = 10         # a heading this far above the last accepted note still points to a break
NOTE_HEADING = re.compile(r"^[ \t]*(\d{1,2})\.[ \t]+(\(?[A-Z][A-Z ,()/&'-]{3,})", re.MULTILINE)
# "Kas dan Setara Kas  4. Cash and Cash Equivalents": the English twin follows on the same line, or after the
# Indonesian title, which may wrap onto up to three more lines.
BILINGUAL_HEADING = re.compile(
    r"^[ \t]*(\d{1,2})\.[ \t]+(\(?[A-Z][^\n]*?(?:\n[^\n]*?){0,3}?)(?:[ \t]{2,}|[ \t]*\n[ \t]*)\1\.[ \t]", re.MULTILINE)
TITLE_CONNECTORS = frozenset("dan atau di ke dari yang untuk dalam atas pada per dengan serta".split())
# Used when no chosen note number matches. Receivables of every kind show whether sales became cash.
NOTE_FALLBACK = re.compile(r"\b(piutang|tagihan bruto|aset kontrak|receivable|contract asset|pinjaman|h?utang|obligasi|berelasi|komitmen|(?:per)?ikatan|kontinjensi|peristiwa|kelangsungan|konsentrasi|loan|"
                           r"related|commitment|contingen|subsequent|going concern|concentration)", re.IGNORECASE)
CHAPTER_TITLES = {
    "risk_management": re.compile(r"manajemen risiko|risk management"),
    "mda": re.compile(r"pembahasan manajemen|management.{0,3}discussion"),
    "statements": re.compile(r"laporan keuangan|financial statements|financial report"),
}


@dataclass(frozen=True)
class Note:
    number: int
    title: str
    page: int


@dataclass(frozen=True)
class Statements:
    start: int
    notes_start: int
    notes_end: int


@dataclass(frozen=True)
class Outline:
    total_pages: int
    offset: Optional[int]                 # PDF page = printed page number + offset
    statements: Optional[Statements]
    notes: list[Note]
    method: str = "rules"                 # "title_search": the statement titles were searched in the page tops


@dataclass(frozen=True)
class Selection:
    page_numbers: list[int]
    total_pages: int
    sections_found: list[str]
    sections_missing: list[str]
    trimmed: bool
    too_long: bool                        # not trimmed and over Gemini's page limit
    sections_cut: list[dict]              # in the report but over the page limit: {section, included, pages}
    method: str = "rules"                 # "model_fallback": the model, not the rules, located the statements
    failed: bool = False                  # a long report whose statements nobody could locate: it is not sent


def _flat(text: str) -> str:
    return " ".join(text.lower().split())


def _lines(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _has_header(text: str, header: str) -> bool:
    """The header at the top of a page; it may wrap over up to three lines."""
    lines = [line.lower() for line in _lines(text)[:HEADER_LINES]]
    windows = (" ".join(lines[i:i + 3]) for i in range(len(lines)))
    return any(w.startswith(header) and not FOOTNOTE.search(w) for w in windows)


def _page_offset(pages: Sequence[str]) -> Optional[int]:
    counts: Counter[int] = Counter()
    for page in range(1, min(len(pages), OFFSET_SAMPLE_PAGES) + 1):
        lines = _lines(pages[page - 1])
        numbers = {int(line) for line in lines[:4] + lines[-3:] if re.fullmatch(r"\d{1,4}", line)}
        counts.update(page - n for n in numbers if 0 <= page - n <= 20)
    if not counts:
        return None
    offset, support = counts.most_common(1)[0]
    return offset if support >= OFFSET_MIN_SUPPORT else None


def _statements_contents_page(pages: Sequence[str]) -> Optional[int]:
    for page in range(1, len(pages) + 1):
        text = _flat(pages[page - 1])
        if (("daftar isi" in text or "table of contents" in text)
                and "laporan posisi keuangan" in text and NOTES_HEADER in text):
            return page
    return None


def _position_page(pages: Sequence[str]) -> Optional[int]:
    """Stands in for the contents page when that page is an image: the first statement of financial position."""
    notes = next((p for p in range(1, len(pages) + 1) if _has_header(pages[p - 1], NOTES_HEADER)), None)
    if notes is None:
        return None
    return next((p for p in range(max(1, notes - FRONT_SEARCH_PAGES), notes)
                 if _has_header(pages[p - 1], POSITION_HEADER)), None)


def _statements(pages: Sequence[str]) -> Optional[Statements]:
    contents = _statements_contents_page(pages) or _position_page(pages)
    if contents is None:
        return None
    notes = [page for page in range(contents + 1, len(pages) + 1) if _has_header(pages[page - 1], NOTES_HEADER)]
    if not notes:
        return None
    start = _front_start(pages, contents, DIVIDERS)
    # A front without the cash flow statement was cut short (or is only images): better not to trim at all.
    if not any(CASH_FLOW.search(_flat(pages[page - 1])) for page in range(start, notes[0])):
        return None
    return Statements(start=start, notes_start=notes[0], notes_end=notes[-1])


def _front_start(pages: Sequence[str], anchor: int, dividers: tuple[str, ...]) -> int:
    """The chapter divider before the statements, because the auditor's report may sit before them."""
    for page in range(anchor - 1, max(0, anchor - DIVIDER_SEARCH_PAGES - 1), -1):
        text = pages[page - 1]
        if len(text.strip()) < 100 and _flat(text).startswith(dividers):
            return page
    return max(1, anchor - FRONT_FALLBACK_PAGES)


def _top(text: str) -> str:
    return _flat(" ".join(_lines(text)[:TITLE_LINES]))


def _statements_by_title(pages: Sequence[str]) -> Optional[Statements]:
    """The statements found by their own titles, in either language, when the rules' layout is not the report's.

    A statement of financial position title at the top of a page, a cash flow statement title within the next
    pages and the first page of the notes soon after; a title mentioned in the management discussion has no
    cash flow statement and notes after it.
    """
    total = len(pages)
    for position in range(1, total + 1):
        if not POSITION_TITLE.search(_top(pages[position - 1])):
            continue
        cash = next((p for p in range(position, min(total, position + TITLE_CASH_FLOW_PAGES) + 1)
                     if CASH_FLOW_TITLE.search(_top(pages[p - 1]))), None)
        if cash is None:
            continue
        notes = [p for p in range(cash + 1, total + 1)
                 if any(_has_header(pages[p - 1], header) for header in NOTES_HEADERS)]
        if notes and notes[0] <= position + TITLE_NOTES_PAGES:
            return Statements(_front_start(pages, position, ANY_DIVIDERS), notes[0], notes[-1])
    return None


def _is_title(text: str) -> bool:
    """Every word capitalised except connectors; a numbered list item inside a note reads as a sentence."""
    words = (word.lstrip("(") for word in text.split())
    return all(word in TITLE_CONNECTORS or word[0].isupper() for word in words if word[:1].isalpha())


def _headings(text: str) -> list[re.Match]:
    bilingual = [m for m in BILINGUAL_HEADING.finditer(text) if _is_title(m.group(2))]
    # Bilingual first: both patterns start at the same place, and only this one holds a wrapped title in full.
    return sorted([*bilingual, *NOTE_HEADING.finditer(text)], key=lambda m: m.start())


def _notes(pages: Sequence[str], statements: Statements) -> list[Note]:
    notes: list[Note] = []
    last = 0
    for page in range(statements.notes_start, statements.notes_end + 1):
        for match in _headings(pages[page - 1]):
            number = int(match.group(1))
            if number in (last + 1, last + 2):      # numbered lists inside a note do not continue the sequence
                title = " ".join(match.group(2).split()).rstrip(" ,(&-/'")
                notes.append(Note(number, title, page))
                last = number
    return notes


def read_outline(pages: Sequence[str]) -> Outline:
    statements, method = _statements(pages), "rules"
    if statements is None:                         # before any model is asked: the titles themselves
        statements = _statements_by_title(pages)
        method = "title_search" if statements else "rules"
    return Outline(total_pages=len(pages), offset=_page_offset(pages), statements=statements,
                   notes=_notes(pages, statements) if statements else [], method=method)


def unhandled_reason(pages: Sequence[str], outline: Outline) -> Optional[str]:
    """Why the report cannot be cut reliably, or None."""
    if outline.statements is None:
        return "no_statements"
    if not outline.notes:
        return "no_notes"
    last = outline.notes[-1]
    ahead = range(last.number + 3, last.number + TRUNCATION_REACH + 1)
    for page in range(last.page, outline.statements.notes_end + 1):
        if any(int(m.group(1)) in ahead for m in _headings(pages[page - 1])):
            return "notes_truncated"       # two headings in a row were not read and the list stopped there
    return None


def route_for(total_pages: int, reason: Optional[str], file_bytes: int, cap: int, max_bytes: int) -> str:
    """What happens to a report: "cut", sent as it is ("whole"), or not sent ("too_big").

    A long report is always cut. When the rules could not read it (`reason`), the model points to the financial
    statements instead (`select_pages`), and the report is not sent only if that fails too: the review then
    records a diligence gap. The approval route ("needs_approval") is switched off because an approved run never
    completed; its endpoints stay for the old rows.
    """
    if total_pages > cap:
        return "cut"
    if file_bytes > max_bytes or total_pages > GEMINI_MAX_PAGES:
        return "too_big"
    return "whole"


def _note_pages(outline: Outline, chosen: list[int]) -> list[int]:
    """Each chosen note from its heading to the next heading's page; titles are used when no number matches."""
    picked = [n for n in outline.notes if n.number in chosen] or \
             [n for n in outline.notes if NOTE_FALLBACK.search(n.title)]
    pages: set[int] = set()
    for index, note in enumerate(outline.notes):
        if note in picked:
            last = index + 1 == len(outline.notes)
            end = outline.statements.notes_end if last else outline.notes[index + 1].page
            pages.update(range(note.page, end + 1))
    return sorted(pages)


def _chapter_pages(pages: Sequence[str], outline: Outline, choices: SelectionChoices, key: str) -> list[int]:
    """Printed ranges -> PDF pages, accepted only when the chapter title is on or near the first page."""
    selected: set[int] = set()
    total = outline.total_pages
    for chapter in choices.chapters:
        if chapter.key != key or outline.offset is None:
            continue
        start = chapter.printed_start + outline.offset
        near = range(max(1, start - 2), min(total, start + 2) + 1)
        if start <= total and any(CHAPTER_TITLES[key].search(_flat(pages[p - 1])) for p in near):
            selected.update(range(start, min(total, chapter.printed_end + outline.offset) + 1))
    return sorted(selected)


def _model_outline(pages: Sequence[str], outline: Outline, choices: SelectionChoices) -> Optional[Outline]:
    """The statements where the model says they are, when the first pages show it was right; else None.

    The model reads the contents pages, so its numbers are printed ones. The chapter title must be on or near its
    first page, and a statement of financial position and a cash flow statement must be near its start. The notes
    are then read from the chapter the way the rules read them, without the checks the rules failed on.
    """
    chapter = next((c for c in choices.chapters if c.key == "statements"), None)
    if chapter is None or outline.offset is None:
        return None
    total = outline.total_pages
    start, end = chapter.printed_start + outline.offset, min(total, chapter.printed_end + outline.offset)
    if start > total:
        return None
    near = range(max(1, start - 2), min(total, start + 2) + 1)
    if not any(CHAPTER_TITLES["statements"].search(_flat(pages[p - 1])) for p in near):
        return None
    front = [_flat(pages[p - 1]) for p in range(start, min(end, start + MODEL_SEARCH_PAGES) + 1)]
    if not (any(POSITION_TITLE.search(t) for t in front) and any(CASH_FLOW_TITLE.search(t) for t in front)):
        return None
    notes_start = next((p for p in range(start, end + 1)
                        if any(_has_header(pages[p - 1], header) for header in NOTES_HEADERS)), None)
    if notes_start is None:                       # the notes cannot be told apart: the chapter goes as it is
        return Outline(total, outline.offset, Statements(start, end + 1, end), [])
    statements = Statements(start, notes_start, end)
    return Outline(total, outline.offset, statements, _notes(pages, statements))


def select_pages(pages: Sequence[str], outline: Outline, choices: SelectionChoices, cap: int,
                 cut_cap: Optional[int] = None) -> Selection:
    """Reports of at most `cap` pages are not cut; a cut file holds at most `cut_cap` pages (default: `cap`)."""
    total = outline.total_pages
    reason = unhandled_reason(pages, outline)
    if total <= cap:
        missing = [] if reason is None else ["statements" if reason == "no_statements" else "notes"]
        return Selection(list(range(1, total + 1)), total, [], missing, trimmed=False,
                         too_long=total > GEMINI_MAX_PAGES, sections_cut=[])
    method, whole_notes = outline.method, False
    if reason == "no_statements":                 # the rules gave up: the model says where the statements are
        method, located = "model_fallback", _model_outline(pages, outline, choices)
        if located is None:
            return Selection(list(range(1, total + 1)), total, [], ["statements"], trimmed=False,
                             too_long=total > GEMINI_MAX_PAGES, sections_cut=[], method=method, failed=True)
        outline, whole_notes = located, not located.notes
    elif reason:                                  # the statements are known, the note headings could not be read
        whole_notes = True

    # Without a readable note list nobody can choose notes: the whole notes range goes after the statements.
    notes = (list(range(outline.statements.notes_start, outline.statements.notes_end + 1)) if whole_notes
             else _note_pages(outline, choices.notes))
    candidates = {
        "statements": list(range(outline.statements.start, outline.statements.notes_start)),
        "notes": notes,
        "risk_management": _chapter_pages(pages, outline, choices, "risk_management"),
        "mda": _chapter_pages(pages, outline, choices, "mda"),
    }
    limit = cut_cap or cap
    selected: set[int] = set()
    for key in SECTION_ORDER:
        for page in candidates[key]:
            if page not in selected and len(selected) >= limit:
                break
            selected.add(page)
    included = {key: len(selected.intersection(candidates[key])) for key in SECTION_ORDER}
    return Selection(sorted(selected), total,
                     sections_found=[k for k in SECTION_ORDER if included[k]],
                     sections_missing=[k for k in SECTION_ORDER if not candidates[k]],
                     trimmed=True, too_long=False,
                     sections_cut=[{"section": k, "included": included[k], "pages": len(candidates[k])}
                                   for k in SECTION_ORDER if included[k] < len(candidates[k])],
                     method=method)


# --- the PDF itself -------------------------------------------------------------------------------------------------

class UnreadablePdf(ValueError):
    """The bytes are not a PDF that opens without a password."""


def open_pdf(pdf: bytes) -> PdfReader:
    """Some reports are AES-encrypted with an empty password; those are unlocked here."""
    try:
        reader = PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnreadablePdf("The PDF needs a password")
        len(reader.pages)
    except UnreadablePdf:
        raise
    except Exception as exc:                       # pypdf raises many types on damaged files
        raise UnreadablePdf(f"The file cannot be read as a PDF ({type(exc).__name__})") from exc
    return reader


class LazyPages(Sequence):
    """Page texts, extracted only when read and then kept: a long report takes half a minute to read."""

    def __init__(self, reader: PdfReader):
        self._reader = reader
        self._texts: dict[int, str] = {}
        self._lock = threading.Lock()              # a PdfReader is not safe to share between requests

    def __len__(self) -> int:
        return len(self._reader.pages)

    def __getitem__(self, index: int) -> str:
        if not 0 <= index < len(self):
            raise IndexError(index)
        with self._lock:
            if index not in self._texts:
                try:
                    self._texts[index] = self._reader.pages[index].extract_text() or ""
                except Exception:                  # one broken page is treated like an image page
                    logger.warning("No text from PDF page %s", index + 1, exc_info=True)
                    self._texts[index] = ""
            return self._texts[index]


@lru_cache(maxsize=2)                              # n8n sends the same file to both endpoints
def load_pages(pdf: bytes) -> LazyPages:
    return LazyPages(open_pdf(pdf))


def build_pdf(pdf: bytes, page_numbers: list[int]) -> bytes:
    """The given pages, in order, as a new unencrypted PDF."""
    reader, writer, out = open_pdf(pdf), PdfWriter(), io.BytesIO()
    for number in page_numbers:
        writer.add_page(reader.pages[number - 1])
    writer.write(out)
    return out.getvalue()


def contents_page_numbers(pages: Sequence[str]) -> list[int]:
    """The first pages, plus the table of contents and its next two pages when it sits further back."""
    total = len(pages)
    numbers = set(range(1, min(CONTENTS_PAGES, total) + 1))
    named = next((p for p in range(1, min(CONTENTS_SEARCH_PAGES, total) + 1)
                  if CONTENTS_TITLE.search(_flat(pages[p - 1]))), None)
    if named and named + 2 > CONTENTS_PAGES:
        numbers.update(range(named, min(total, named + 2) + 1))
    return sorted(numbers)


def outline_report(pdf: bytes, cap: int, max_bytes: int) -> dict:
    """What n8n needs before anything is sent to a model: the route of the file and, to cut it, its contents."""
    pages = load_pages(pdf)
    outline = read_outline(pages)
    reason = unhandled_reason(pages, outline)
    route = route_for(outline.total_pages, reason, len(pdf), cap, max_bytes)
    contents = None
    if route == "cut":
        first = build_pdf(pdf, contents_page_numbers(pages))
        contents = base64.b64encode(first).decode()
    return {"total_pages": outline.total_pages, "file_bytes": len(pdf), "route": route, "reason": reason,
            "needs_selection": route == "cut", "too_long": route != "cut" and outline.total_pages > GEMINI_MAX_PAGES,
            "contents_pdf_base64": contents, "notes": [asdict(note) for note in outline.notes]}


def cut_report(pdf: bytes, choices_json: str, cap: int, max_bytes: int, cut_cap: Optional[int] = None) -> dict:
    """The file to send. `pdf_base64` is null when the original is the file to send, or when it is too big."""
    try:
        choices, ignored = SelectionChoices.model_validate_json(choices_json), False
    except ValidationError:                        # never fail here: a failure would send the whole report
        choices, ignored = SelectionChoices(), True
    pages = load_pages(pdf)
    selection = select_pages(pages, read_outline(pages), choices, cap, cut_cap)
    new_file = None
    if not selection.failed and (selection.trimmed or open_pdf(pdf).is_encrypted):
        new_file = build_pdf(pdf, selection.page_numbers)
    too_big = selection.failed or len(new_file or pdf) > max_bytes     # a failed selection is never sent whole
    return {"pdf_base64": base64.b64encode(new_file).decode() if new_file and not too_big else None,
            "page_map": selection.page_numbers, "total_pages": selection.total_pages,
            "sections_found": selection.sections_found, "sections_missing": selection.sections_missing,
            "sections_cut": selection.sections_cut, "method": selection.method,
            "trimmed": selection.trimmed, "too_long": selection.too_long, "too_big": too_big,
            "choices_ignored": ignored}


# --- command line: the manual check on a real report ----------------------------------------------------------------

def _ranges(numbers: list[int]) -> str:
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _prompt(notes: list[Note]) -> str:
    """The instructions and input of the prompt file with the note list filled in, as n8n will send them."""
    note_list = "\n".join(f"{note.number}. {note.title}" for note in notes)
    if not PROMPT_FILE.is_file():
        print(f"Prompt file not found ({PROMPT_FILE}); only the note list is written.")
        return note_list
    blocks = re.findall(r"```text\n(.*?)\n```", PROMPT_FILE.read_text(encoding="utf-8"), re.DOTALL)
    return "\n\n".join(blocks[:2]).replace("{note_list}", note_list)


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Show how L3 would cut a report, without sending anything.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--choices-file", type=Path, help="a text file holding the model's JSON answer")
    parser.add_argument("--cap", type=int, default=120, help="reports of at most this many pages are not cut")
    parser.add_argument("--cut-cap", type=int, default=300, help="most pages of a cut file")
    args = parser.parse_args(argv)

    pdf = args.pdf.read_bytes()
    pages = load_pages(pdf)
    outline = read_outline(pages)
    reason = unhandled_reason(pages, outline)
    print(f"{args.pdf.name}: {outline.total_pages} pages, {len(pdf) / 1e6:.1f} MB")
    print(f"printed page + {outline.offset} = PDF page | statements: {outline.statements} | reason: {reason}")
    for note in outline.notes:
        print(f"  note {note.number:>2}  page {note.page:>4}  {note.title}")

    contents = args.pdf.with_suffix(".contents.pdf")
    contents.write_bytes(build_pdf(pdf, contents_page_numbers(pages)))
    prompt = args.pdf.with_suffix(".prompt.txt")
    prompt.write_text(_prompt(outline.notes), encoding="utf-8")
    print(f"For AI Studio: {contents.name} and {prompt.name}")

    if args.choices_file:
        answer = strip_json_fence(args.choices_file.read_bytes()).decode("utf-8-sig")
        result = cut_report(pdf, answer, args.cap, 10 ** 12, args.cut_cap)
        print(f"Selected {len(result['page_map'])} pages: {_ranges(result['page_map'])}")
        print(f"Found: {result['sections_found']} | missing: {result['sections_missing']}")
        for cut in result["sections_cut"]:
            print(f"Did not fit: {cut['section']}, {cut['included']} of {cut['pages']} pages included")
        if result["choices_ignored"]:
            print("The answer is not valid JSON for the selection; the note titles were used instead.")
        if result["pdf_base64"]:
            selected = args.pdf.with_suffix(".selected.pdf")
            selected.write_bytes(base64.b64decode(result["pdf_base64"]))
            print(f"Cut file to check by eye: {selected.name} ({selected.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()

