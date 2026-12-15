# Prompt: L3 Page Selection (C2)

Used by the **Google Gemini → Document → Analyze** node `Choose pages` of `C2 Document analysis` (`gemini-3.5-flash-lite`) with the **first 15 pages** of the report (`contents_pdf_base64` from `POST /documents/outline`) as binary input. It runs only when the outline answers `route = "cut"`. The answer is sent as the `choices` query value of `POST /documents/select-pages` and validated by `SelectionChoices` (`backend/schemas.py`). The model only chooses; Python computes and checks every page. An unusable answer does not fail the run: when Python read the financial statements itself, the pages are then chosen from the note titles.

The `statements` chapter is the fallback for a report whose financial statements the rules could not find (`reason` = `no_statements` in the outline response, for example a layout or a language they do not know). Python has already tried a search of the page tops for the statement titles. It then has no note list (`{note_list}` is empty) and uses the model's `statements` chapter instead, after checking that its title is on its first page and that a statement of financial position and a cash flow statement are near its start. Without a usable `statements` chapter such a report is not sent to Gemini. When the rules read the report, the `statements` chapter is ignored.

| Placeholder | Source |
|---|---|
| `{note_list}` | `notes` of the outline response, one line per note: `number. title` |

## Instructions (system part)

```text
You are a credit analyst opening the annual report or financial statements of an Indonesian listed company. Attached are only the first pages of the file. You do not analyse anything yet: you choose which parts of the report are worth reading.

CHAPTERS
- Find the table of contents in the attached pages.
- statements: the chapter with the audited consolidated financial statements (statement of financial position, profit or loss, changes in equity, cash flows and the notes), often titled "Laporan Keuangan Konsolidasian" or "Consolidated Financial Statements". printed_start is the first page of that chapter, including its divider page. printed_end is the last page of that chapter; if it runs to the end of the report, write 9999.
- risk_management: the chapter about risk management.
- mda: only the parts of the Management Discussion and Analysis ("Analisis dan Pembahasan Manajemen") about financial position, financial performance, cash flows and the ability to pay debt. Leave out industry overviews and operational reviews.
- printed_start and printed_end are the page numbers as printed in the table of contents.
- If the attached pages have no table of contents, or it does not list a chapter, leave that chapter out. Never guess a page number.

NOTES TO THE FINANCIAL STATEMENTS
From the list of notes below, choose the numbers of the notes that answer these questions:
1. Does the profit turn into cash? Include every receivables note: trade receivables (ageing and allowance for credit losses) and, where listed, retention receivables, unbilled receivables, gross amounts due from customers and contract assets.
2. What falls due within 12 months, and can it be paid?
3. Was a loan covenant breached or waived?
4. Are there contingent liabilities, court cases or guarantees?
5. What flows to related parties?
6. Does the business depend on a few customers or suppliers?
7. What changed after the reporting date?
- Choose only numbers that are in the list. Typical choices: every receivables note, loans, bonds, leases and other borrowings, related parties, commitments and contingencies, going concern, financial risk management, events after the reporting period.
- Do not choose general information or the accounting-policy notes: they are long and answer none of the questions.
- If the list is empty, return "notes": [].

OUTPUT
- Return ONLY one JSON object, no Markdown, no comments, exactly these fields:
{
  "chapters": [ { "key": "statements"|"risk_management"|"mda", "printed_start": int, "printed_end": int } ],
  "notes": [ int ]
}
- "chapters" may be an empty list. No other fields.
```

## Input part

```text
Notes to the financial statements:
{note_list}

Read the attached pages and return the JSON object.
```

## Example output

Checked by `backend/tests/test_prompt_examples.py` against `SelectionChoices`.

```json
{
  "chapters": [
    {"key": "statements", "printed_start": 312, "printed_end": 9999},
    {"key": "mda", "printed_start": 112, "printed_end": 131},
    {"key": "risk_management", "printed_start": 246, "printed_end": 259}
  ],
  "notes": [17, 18, 31, 33, 34, 37]
}
```
