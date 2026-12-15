"""L3 page selection: reading the structure of an annual report and choosing the pages Gemini will see."""
from __future__ import annotations

import base64
import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

import config
import page_selection
from main import app
from page_selection import read_outline, route_for, select_pages, unhandled_reason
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
    pages[214] += "\nARUS KAS DARI AKTIVITAS OPERASI"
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


def test_reads_bilingual_headings_and_skips_numbered_lists_inside_a_note():
    pages = report()
    for p in range(216, 291):
        pages[p - 1] = "CATATAN ATAS LAPORAN KEUANGAN\n" + FILLER
    pages[219] += "\n1. Umum   1. General"
    pages[229] += "\n2. Kebijakan Akuntansi Material  2. Material Accounting Policies"
    pages[234] += "\n3. Menentukan harga transaksi, setelah\n 3. Determine the transaction price, net of"  # a list item
    pages[239] += ("\n3. Sumber Ketidakpastian Estimasi dan  \nPertimbangan Akuntansi yang Penting "     # wrapped
                   "\n 3. Sources of Estimation Uncertainty and \nCritical Accounting Judgments")
    pages[249] += "\n4. Aset Takberwujud – Neto   4. Intangible Assets – Net"
    pages[259] += "\n5. Modal Saham yang Diperoleh Kembali  5. Treasury Stock"
    notes = read_outline(pages).notes
    assert [(n.number, n.page) for n in notes] == [(1, 220), (2, 230), (3, 240), (4, 250), (5, 260)]
    assert notes[2].title == "Sumber Ketidakpastian Estimasi dan Pertimbangan Akuntansi yang Penting"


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


def test_title_fallback_takes_every_kind_of_receivable():
    pages = report()
    for p, heading in ((260, "5. PIUTANG USAHA"), (270, "6. TAGIHAN BRUTO KEPADA PEMBERI KERJA"), (280, "7. PERSEDIAAN")):
        pages[p - 1] += "\n" + heading
    s = run(choose(), pages=pages)
    assert {265, 275} <= set(s.page_numbers) and 285 not in s.page_numbers


TWO_CHAPTERS = [{"key": "risk_management", "printed_start": 100, "printed_end": 104},
                {"key": "mda", "printed_start": 48, "printed_end": 52}]


def with_mda():
    pages = report()
    pages[49] += "\nAnalisis dan Pembahasan Manajemen"      # PDF page 50 = printed page 48
    return pages


def test_mda_goes_before_risk_management_and_what_did_not_fit_is_not_called_missing():
    pages = with_mda()                                       # statements 16 + note 11 + MD&A 5 = 32
    s = select_pages(pages, read_outline(pages), choose(notes=[2], chapters=TWO_CHAPTERS), 120, cut_cap=34)
    assert set(range(50, 55)) <= set(s.page_numbers) and len(s.page_numbers) == 34
    assert s.sections_cut == [{"section": "risk_management", "included": 2, "pages": 5}]
    assert s.sections_missing == [] and "risk_management" in s.sections_found


def test_a_chapter_with_no_room_left_is_cut_not_found_and_not_missing():
    pages = with_mda()
    s = select_pages(pages, read_outline(pages), choose(notes=[2], chapters=TWO_CHAPTERS), 120, cut_cap=32)
    assert s.sections_cut == [{"section": "risk_management", "included": 0, "pages": 5}]
    assert s.sections_missing == [] and "risk_management" not in s.sections_found


def test_cut_files_have_their_own_page_limit(post, readable, monkeypatch):
    monkeypatch.setattr(config, "L3_CUT_PAGE_CAP", 20)
    out = post("/documents/select-pages", readable, choices='{"notes": [2]}').json()
    assert len(out["page_map"]) == 20
    assert out["sections_cut"] == [{"section": "notes", "included": 4, "pages": 11}]
    assert post("/documents/outline", readable).json()["route"] == "cut"


def test_cap_keeps_the_statements_first():
    s = run(choose(notes=[2]), cap=20)
    assert len(s.page_numbers) == 20 and set(range(200, 216)) <= set(s.page_numbers)


def test_small_file_is_not_trimmed():
    s = run(choose(), cap=400)
    assert not s.trimmed and not s.too_long and len(s.page_numbers) == 300


def test_long_file_without_statements_is_too_long():
    s = run(choose(), pages=[FILLER] * 1100)
    assert not s.trimmed and s.too_long and "statements" in s.sections_missing


def test_notes_header_may_wrap_and_statement_footnotes_are_not_notes():
    pages = report()
    pages[210] = "Catatan atas laporan keuangan konsolidasian terlampir merupakan\nbagian yang tidak terpisahkan\n" \
                 + pages[210]
    pages[211] = "Catatan atas laporan keuangan konsolidasian merupakan bagian yang tidak terpisahkan\n" + pages[211]
    for p in range(216, 291):
        pages[p - 1] = pages[p - 1].replace("CATATAN ATAS LAPORAN KEUANGAN", "CATATAN ATAS LAPORAN\nKEUANGAN KONSOLIDASIAN")
    o = read_outline(pages)
    assert (o.statements.notes_start, o.statements.notes_end) == (216, 290)
    assert [n.number for n in o.notes] == [1, 2, 3, 4]


def test_all_notes_go_with_the_statements_when_no_note_heading_is_read():
    pages = [page.replace("\n1. UMUM", "") for page in report()]   # without note 1 the sequence never starts
    pages[229] = pages[229].replace("\n2. PINJAMAN BANK", "")
    s = run(choose(notes=[2]), pages=pages)
    assert s.trimmed and not s.failed and s.method == "rules"
    assert s.page_numbers == list(range(200, 291))                  # the statements and the whole notes range
    assert s.sections_found == ["statements", "notes"] and s.sections_missing == ["mda", "risk_management"]


def test_no_trimming_when_the_cash_flow_statement_is_not_in_front():
    pages = report()
    pages[214] = pages[214].replace("ARUS KAS DARI AKTIVITAS OPERASI", "")
    s = run(choose(notes=[2]), pages=pages)
    assert not s.trimmed and len(s.page_numbers) == 300 and "statements" in s.sections_missing


def test_wrapped_capital_titles_are_read_in_full():
    pages = report()
    pages[239] = pages[239].replace("3. PIHAK BERELASI", "3. TRANSAKSI DENGAN PIHAK-PIHAK\nBERELASI\n3. RELATED PARTIES")
    pages[249] = pages[249].replace(
        "4. PERISTIWA SETELAH PERIODE PELAPORAN",
        "4. GOODWILL, TRANSAKSI DENGAN \nKEPENTINGAN NONPENGENDALI DAN \nKEHILANGAN PENGENDALIAN PADA ENTITAS \n"
        "ANAK \n4. GOODWILL, TRANSACTIONS")
    titles = [n.title for n in read_outline(pages).notes]
    assert titles[2] == "TRANSAKSI DENGAN PIHAK-PIHAK BERELASI" and titles[3].endswith("PADA ENTITAS ANAK")


def test_fallback_covers_other_spellings_of_debt_and_commitments():
    pages = report()
    for p, heading in ((260, "5. HUTANG BANK"), (270, "6. PERJANJIAN PENTING DAN IKATAN"), (280, "7. OBLIGASI")):
        pages[p - 1] += "\n" + heading
    assert {265, 275, 285} <= set(run(choose(), pages=pages).page_numbers)


def test_cash_flow_statement_may_say_kegiatan():
    pages = report()
    pages[214] = pages[214].replace("ARUS KAS DARI AKTIVITAS", "ARUS KAS DARI KEGIATAN")
    assert read_outline(pages).statements.start == 200


def test_position_statement_is_used_when_the_contents_page_has_no_text():
    pages = report()
    pages[209] = ""                              # the statements' contents page is an image
    st = read_outline(pages).statements
    assert (st.start, st.notes_start, st.notes_end) == (200, 216, 290)


def test_note_title_may_start_with_a_bracket():
    pages = report()
    pages[239] = pages[239].replace("3. PIHAK BERELASI", "3. (BEBAN)/PENGHASILAN LAIN-LAIN 3. OTHER (EXPENSES)/INCOME")
    assert [n.number for n in read_outline(pages).notes] == [1, 2, 3, 4]


def reason(pages):
    return unhandled_reason(pages, read_outline(pages))


def test_reason_is_empty_for_a_readable_report():
    assert reason(report()) is None


def test_reason_says_what_could_not_be_read():
    no_headings = [page.replace("\n1. UMUM", "").replace("\n2. PINJAMAN BANK", "") for page in report()]
    assert reason([FILLER] * 340) == "no_statements"
    assert reason(no_headings) == "no_notes"


def test_a_truncated_note_list_is_noticed_and_all_notes_go():
    pages = report()
    pages[269] += "\n7. SEGMEN OPERASI"            # headings 5 and 6 unreadable
    assert reason(pages) == "notes_truncated"
    s = run(choose(notes=[2]), pages=pages)
    assert s.trimmed and s.page_numbers == list(range(200, 291))      # a half-read list is not trusted to choose


@pytest.mark.parametrize("pages,why,size,expected", [
    (300, None, 40_000_000, "cut"),                 # only what is sent counts
    (82, "no_statements", 5_800_000, "whole"),
    (82, None, 5_800_000, "whole"),
    (82, None, 25_000_001, "too_big"),
    (340, "no_statements", 7_200_000, "cut"),           # the rules gave up: the model is asked where the statements are
    (340, "no_statements", 25_000_001, "cut"),          # only what is sent counts
    (1001, "no_notes", 1_000_000, "cut"),
])
def test_route(pages, why, size, expected):
    assert route_for(pages, why, size, 120, 25_000_000) == expected


# --- the rules give up: the model says where the financial statements are -----------------------------------------

def english_report(cash_flow_title_on_top: bool = False) -> list[str]:
    """The same report with English-only statement titles: the strict rules find no statements.

    The cash flow title sits at the bottom of its page unless asked otherwise: only a model that points to the
    chapter finds the statements then; a search of the page tops finds them when the title is on top.
    """
    pages = report()
    pages[199] = "CONSOLIDATED\nFINANCIAL STATEMENTS"             # page 200 = printed 198: chapter divider
    pages[209] = ""
    for p in range(211, 216):
        pages[p - 1] = "CONSOLIDATED STATEMENT OF FINANCIAL POSITION\n" + FILLER
    if cash_flow_title_on_top:
        pages[213] = "CONSOLIDATED STATEMENTS OF CASH FLOWS\n" + pages[213]
    else:
        pages[213] += "\nline" * 20 + "\nCONSOLIDATED STATEMENTS OF CASH FLOWS"
    for p in range(216, 291):
        pages[p - 1] = "NOTES TO THE CONSOLIDATED FINANCIAL STATEMENTS\n" + FILLER
    for p, heading in ((220, "1. GENERAL"), (230, "2. BANK LOANS"), (240, "3. RELATED PARTIES"),
                       (250, "4. EVENTS AFTER THE REPORTING PERIOD")):
        pages[p - 1] += "\n" + heading
    return pages


STATEMENTS = {"key": "statements", "printed_start": 198, "printed_end": 9999}     # 9999: runs to the end


def fallback(pages=None, **kw):
    pages = pages or english_report()
    return select_pages(pages, read_outline(pages), choose(**{"chapters": [STATEMENTS], **kw}), 120)


def test_cash_flow_title_may_be_split_by_its_english_twin():
    pages = report()            # a two-column layout reads "ARUS KAS DARI CASH FLOWS FROM / AKTIVITAS OPERASI ..."
    pages[214] = pages[214].replace("ARUS KAS DARI AKTIVITAS OPERASI",
                                    "ARUS KAS DARI CASH FLOWS FROM\nAKTIVITAS OPERASI OPERATING ACTIVITIES")
    assert read_outline(pages).statements.start == 200 and reason(pages) is None


def test_the_rules_find_nothing_in_an_english_only_report():
    assert reason(english_report()) == "no_statements"


# --- the rules give up: a search of the page tops for the statement titles comes before the model ------------------

def test_the_statement_titles_are_searched_in_the_page_tops_before_the_model_is_needed():
    pages = english_report(cash_flow_title_on_top=True)
    o = read_outline(pages)
    assert (o.statements.start, o.statements.notes_start, o.statements.notes_end) == (200, 216, 290)
    assert [(n.number, n.page) for n in o.notes] == [(1, 220), (2, 230), (3, 240), (4, 250)]
    assert o.method == "title_search" and reason(pages) is None


def test_a_title_search_report_is_cut_like_any_other_with_the_models_notes():
    pages = english_report(cash_flow_title_on_top=True)
    s = select_pages(pages, read_outline(pages), choose(notes=[2]), 120)
    assert s.method == "title_search" and s.trimmed and not s.failed
    assert s.page_numbers == list(range(200, 216)) + list(range(230, 241))


def test_the_title_search_is_not_used_when_the_rules_read_the_report():
    assert read_outline(report()).method == "rules"


def test_the_title_search_needs_the_cash_flow_statement_and_the_notes_after_the_position_statement():
    no_cash_flow = english_report()                                  # its cash flow title is not on a page top
    assert read_outline(no_cash_flow).statements is None
    no_notes = [page.replace("NOTES TO THE CONSOLIDATED FINANCIAL STATEMENTS\n", "")
                for page in english_report(cash_flow_title_on_top=True)]
    assert read_outline(no_notes).statements is None


def test_a_title_mentioned_far_from_the_statements_is_not_their_start():
    pages = english_report(cash_flow_title_on_top=True)
    pages[99] = "ANALYSIS OF THE STATEMENT OF FINANCIAL POSITION\n" + FILLER     # management discussion, page 100
    assert read_outline(pages).statements.start == 200


def test_the_chapter_the_model_points_to_is_cut_down_with_the_note_titles():
    s = fallback()
    assert s.method == "model_fallback" and s.trimmed and not s.failed
    assert s.page_numbers == list(range(200, 216)) + list(range(230, 251))     # statements, loans, related parties
    assert s.sections_found == ["statements", "notes"] and s.sections_missing == ["mda", "risk_management"]


def test_the_whole_chapter_is_sent_when_its_notes_cannot_be_told_apart():
    pages = [page.replace("NOTES TO THE CONSOLIDATED FINANCIAL STATEMENTS\n", "") for page in english_report()]
    s = fallback(pages)
    assert s.method == "model_fallback" and s.page_numbers == list(range(200, 301)) and not s.failed


def test_the_whole_chapter_is_sent_when_its_note_headings_cannot_be_read():
    pages = [page.replace("\n1. GENERAL", "").replace("\n2. BANK LOANS", "") for page in english_report()]
    s = fallback(pages)
    assert s.method == "model_fallback" and s.page_numbers == list(range(200, 301)) and not s.failed


def test_a_cut_chapter_still_fits_the_page_limit():
    pages = english_report()
    s = select_pages(pages, read_outline(pages), choose(chapters=[STATEMENTS]), 120, cut_cap=30)
    assert len(s.page_numbers) == 30 and s.page_numbers[:16] == list(range(200, 216))


def test_no_chapter_from_the_model_means_the_report_is_not_sent():
    s = fallback(chapters=[])
    assert s.failed and not s.trimmed and "statements" in s.sections_missing


def test_a_chapter_without_its_title_on_the_first_page_is_not_trusted():
    s = select_pages(english_report(), read_outline(english_report()),
                     choose(chapters=[{"key": "statements", "printed_start": 100, "printed_end": 9999}]), 120)
    assert s.failed


def test_a_chapter_without_the_statements_in_it_is_not_trusted():
    pages = english_report()
    pages[213] = pages[213].replace("CONSOLIDATED STATEMENTS OF CASH FLOWS", "")
    assert fallback(pages).failed


def test_the_chapter_is_not_used_when_the_rules_found_the_statements():
    with_chapter = run(choose(notes=[2], chapters=[STATEMENTS]))
    assert with_chapter.method == "rules" and with_chapter.page_numbers == run(choose(notes=[2])).page_numbers


def test_a_report_within_the_cap_is_sent_whole_even_when_its_statements_are_not_found():
    s = select_pages(english_report(), read_outline(english_report()), choose(chapters=[STATEMENTS]), 400)
    assert not s.trimmed and not s.failed and s.method == "rules"


# --- the PDF itself and the two endpoints n8n calls ---------------------------------------------------------------

def blank_pdf(pages: int, password: str | None = None) -> bytes:
    """Page n is 100 + n wide, so a cut file shows which pages it holds."""
    writer, out = PdfWriter(), io.BytesIO()
    for n in range(1, pages + 1):
        writer.add_blank_page(width=100 + n, height=100)
    if password is not None:
        writer.encrypt(user_password=password, owner_password="owner", algorithm="AES-256")
    writer.write(out)
    return out.getvalue()


def widths(pdf: bytes) -> list[float]:
    return [float(page.mediabox.width) for page in PdfReader(io.BytesIO(pdf)).pages]


@pytest.fixture()
def post(monkeypatch):
    monkeypatch.setattr(config, "WEBHOOK_SHARED_SECRET", "s")
    client = TestClient(app)

    def send(path, body, **params):
        return client.post(path, content=body, params=params,
                           headers={"X-Webhook-Secret": "s", "Content-Type": "application/pdf"})

    return send


@pytest.fixture()
def readable(monkeypatch):
    """A 300-page file whose text is the synthetic report: only the text extraction is replaced."""
    monkeypatch.setattr(page_selection, "load_pages", lambda pdf: report())
    return blank_pdf(300)


def test_build_pdf_keeps_the_chosen_pages_in_order():
    assert widths(page_selection.build_pdf(blank_pdf(5), [2, 4])) == [102, 104]


def test_a_pdf_locked_with_an_empty_password_is_read_and_cut_unlocked():
    cut = page_selection.build_pdf(blank_pdf(3, password=""), [2])
    assert not PdfReader(io.BytesIO(cut)).is_encrypted and widths(cut) == [102]


def test_outline_of_a_short_file_needs_no_selection(post):
    body = blank_pdf(3)
    out = post("/documents/outline", body).json()
    assert (out["needs_selection"], out["route"], out["reason"]) == (False, "whole", "no_statements")
    assert out["file_bytes"] == len(body) and out["contents_pdf_base64"] is None


def test_outline_of_a_long_unreadable_file_goes_to_the_model_and_is_not_sent_without_its_answer(post):
    body = blank_pdf(130)
    out = post("/documents/outline", body).json()
    assert (out["route"], out["needs_selection"], out["reason"]) == ("cut", True, "no_statements")
    assert out["notes"] == [] and len(widths(base64.b64decode(out["contents_pdf_base64"]))) == 15
    sent = post("/documents/select-pages", body, choices="{}").json()
    assert sent["too_big"] and sent["pdf_base64"] is None and sent["method"] == "model_fallback"


@pytest.fixture()
def english(monkeypatch):
    """A 300-page file whose text is the English-only report: the rules find no statements."""
    monkeypatch.setattr(page_selection, "load_pages", lambda pdf: english_report())
    return blank_pdf(300)


def test_the_statements_the_model_points_to_are_cut_out_of_the_file(post, english):
    answer = '{"chapters": [{"key": "statements", "printed_start": 198, "printed_end": 9999}]}'
    out = post("/documents/select-pages", english, choices=answer).json()
    assert out["method"] == "model_fallback" and out["trimmed"] and not out["too_big"]
    assert out["page_map"] == list(range(200, 216)) + list(range(230, 251))
    assert widths(base64.b64decode(out["pdf_base64"])) == [100 + n for n in out["page_map"]]


def test_a_report_with_unreadable_note_headings_is_cut_to_statements_and_notes(post, monkeypatch):
    unreadable = [page.replace("\n1. UMUM", "").replace("\n2. PINJAMAN BANK", "") for page in report()]
    monkeypatch.setattr(page_selection, "load_pages", lambda pdf: unreadable)
    body = blank_pdf(300)
    out = post("/documents/outline", body).json()
    assert (out["route"], out["reason"], out["notes"]) == ("cut", "no_notes", [])
    cut = post("/documents/select-pages", body, choices="{}").json()
    assert cut["method"] == "rules" and cut["trimmed"] and not cut["too_big"]
    assert cut["page_map"] == list(range(200, 291)) and cut["sections_found"] == ["statements", "notes"]


def test_a_report_the_rules_read_says_so(post, readable):
    assert post("/documents/select-pages", readable, choices='{"notes": [2]}').json()["method"] == "rules"


def test_a_report_found_by_its_titles_gives_the_models_its_notes_and_says_so(post, monkeypatch):
    monkeypatch.setattr(page_selection, "load_pages", lambda pdf: english_report(cash_flow_title_on_top=True))
    body = blank_pdf(300)
    out = post("/documents/outline", body).json()
    assert (out["route"], out["reason"], out["notes"][1]["title"]) == ("cut", None, "BANK LOANS")
    cut = post("/documents/select-pages", body, choices='{"notes": [2]}').json()
    assert cut["method"] == "title_search" and cut["page_map"] == list(range(200, 216)) + list(range(230, 241))


def test_outline_of_a_readable_report_gives_contents_pages_and_notes(post, readable):
    out = post("/documents/outline", readable).json()
    assert (out["route"], out["needs_selection"], out["reason"]) == ("cut", True, None)
    assert len(widths(base64.b64decode(out["contents_pdf_base64"]))) == 15
    assert out["notes"][1] == {"number": 2, "title": "PINJAMAN BANK", "page": 230}


def test_select_returns_the_cut_file_and_where_each_page_came_from(post, readable):
    out = post("/documents/select-pages", readable, choices='{"notes": [2]}').json()
    assert out["trimmed"] and not out["too_big"] and out["page_map"] == list(range(200, 216)) + list(range(230, 241))
    assert widths(base64.b64decode(out["pdf_base64"])) == [100 + n for n in out["page_map"]]


def test_select_says_when_the_cut_file_is_still_too_big(post, readable, monkeypatch):
    monkeypatch.setattr(config, "L3_MAX_FILE_BYTES", 100)
    out = post("/documents/select-pages", readable, choices="{}").json()
    assert out["too_big"] and out["pdf_base64"] is None


def test_an_unusable_model_answer_still_cuts_the_file(post, readable):
    out = post("/documents/select-pages", readable, choices="not json").json()
    assert out["trimmed"] and out["choices_ignored"]


def test_select_returns_no_file_when_not_trimmed(post):
    out = post("/documents/select-pages", blank_pdf(3), choices="{}").json()
    assert out["pdf_base64"] is None and out["page_map"] == [1, 2, 3] and not out["choices_ignored"]


def test_select_returns_an_unlocked_copy_of_a_locked_file(post):
    out = post("/documents/select-pages", blank_pdf(3, password=""), choices="{}").json()
    assert not out["trimmed"] and not PdfReader(io.BytesIO(base64.b64decode(out["pdf_base64"]))).is_encrypted


@pytest.mark.parametrize("body", [b"not a pdf", blank_pdf(2, password="secret")])
def test_a_file_that_cannot_be_opened_is_422(post, body):
    assert post("/documents/outline", body).status_code == 422


def test_document_endpoints_need_the_secret():
    assert TestClient(app).post("/documents/outline", content=blank_pdf(1)).status_code == 401


def test_command_line_writes_the_files_for_the_manual_check(readable, tmp_path, monkeypatch, capsys):
    prompt = tmp_path / "prompt.md"
    prompt.write_text("```text\nSYSTEM PART\n```\n```text\nNotes:\n{note_list}\n```\n", encoding="utf-8")
    monkeypatch.setattr(page_selection, "PROMPT_FILE", prompt)
    report_file, answer = tmp_path / "r.pdf", tmp_path / "answer.txt"
    report_file.write_bytes(readable)
    answer.write_text('```json\n{"notes": [2]}\n```\n', encoding="utf-8")      # as copied from AI Studio

    page_selection.main([str(report_file), "--choices-file", str(answer)])

    assert len(widths((tmp_path / "r.contents.pdf").read_bytes())) == 15
    text = (tmp_path / "r.prompt.txt").read_text(encoding="utf-8")
    assert "SYSTEM PART" in text and "2. PINJAMAN BANK" in text
    assert len(widths((tmp_path / "r.selected.pdf").read_bytes())) == 27
    assert "200-215, 230-240" in capsys.readouterr().out


def test_a_contents_page_further_back_is_also_given_to_the_model():
    pages = report()
    pages[21] = "Table of Contents\nFinancial Review 122\nRisk Management 246"     # as in the AKRA report: page 22
    assert page_selection.contents_page_numbers(pages) == list(range(1, 16)) + [22, 23, 24]
    assert page_selection.contents_page_numbers(report()) == list(range(1, 16))

