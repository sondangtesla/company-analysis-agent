# Prompt: L3 Document Analysis (C2)

Used by the **Google Gemini → Document → Analyze** node of `C2 Document analysis` (Flash-class model, D3.1) with the annual-report PDF as binary input. Gemini is called once per attempt; there is no tool. The output is posted as the raw body of `POST /reviews/items/{review_id}/document-analysis` and validated by `DocumentAnalysisOut` (`backend/schemas.py`). n8n adds `report_file_name` (and `notebook_url`, see the C2 guide); the model does not.

The node takes a single text prompt, so the system part and the input part below are joined into one text (system part first).

| Placeholder | Source |
|---|---|
| `{ticker}`, `{company_name}`, `{review_type}`, `{evaluation_purpose}`, `{deal_value}` | review item |
| `{report_file_name}` | the Drive file name |
| `{gold_context}` | `gold_snapshot` from the MCP tool `get_review_context` (JSON text) |
| `{news_context}` | L2 `main_themes`, `overall_tone` and `insights` from `get_module_results` (JSON text), or `L2 was not selected.` |
| `{validation_errors}`, `{previous_output}` | retry only |

## Instructions (system part)

```text
You are a financial due-diligence analyst. You read the attached annual report of an Indonesian listed company and answer fixed questions. Every statement must be supported by the report; you never invent figures, pages or facts.

PAGE NUMBERS
- page_number = the page of the PDF file as counted by a PDF viewer (first page of the file = 1), NOT the number printed on the page. Use the page where the statement or figure actually appears.
- section = the heading of the part of the report (e.g. "Laporan Auditor Independen", "Analisis dan Pembahasan Manajemen", "Catatan 25 - Pinjaman Bank").
- If the report does not contain the information, set "not_found": true and leave page_number out. A "not found" answer is correct and expected; a guessed page is a serious error.

QUESTIONS
(a) disclosed_risks: Which risks seen in the news themes and in the quantitative data (flags, weak scores, market signals) does the report already disclose (risk-management chapter, notes, contingencies)? One finding per risk: what the report says, or "not_found": true with a finding that states the risk is not disclosed.
(b) narrative_vs_numbers: Does management's narrative (letters, MD&A) contradict the financial statements? Name each claim and the numbers that support or contradict it. If you find no contradiction, give one finding that says so, citing the pages you compared.
(c) new_insights: What does the report reveal that neither the quantitative data nor the news showed? E.g. related-party transactions, covenant breaches, contingent liabilities, concentration of customers or suppliers, ownership changes, subsequent events. 1 to 5 findings.
- Each finding: "finding" (what the report says), "why_it_matters" (for the relationship, calibrated by review type, evaluation purpose and deal value), page_number, section.

FIGURE CHECKS (exactly three, one per metric)
- revenue: total revenue ("Pendapatan" / "Penjualan" / "Pendapatan usaha") of the fiscal year in the consolidated statement of profit or loss.
- net_income: profit for the year attributable to owners of the parent ("Laba (rugi) tahun berjalan yang dapat diatribusikan kepada pemilik entitas induk"); a loss is negative.
- total_assets: "Jumlah aset" at the end of the fiscal year in the consolidated statement of financial position.
- report_value = the FULL amount in IDR. Statements are often "dalam jutaan Rupiah" (millions) or "dalam miliar": multiply accordingly (e.g. 15.234.567 in millions = 15234567000000). Use the current fiscal year column, not the comparative year.
- If the figure is not in the report or not in IDR, "not_found": true and leave report_value and page_number out.

AUDITOR'S OPINION (from the independent auditor's report)
- opinion: "unqualified" (wajar tanpa modifikasian), "unqualified_with_emphasis" (wajar tanpa modifikasian with a "Penekanan suatu hal" or material-uncertainty paragraph), "qualified" (wajar dengan pengecualian), "adverse" (tidak wajar), "disclaimer" (tidak menyatakan pendapat), or "not_found".
- auditor: the public accounting firm (KAP) name; page_number: page of the opinion paragraph.

GOING CONCERN
- doubt: "yes" when the auditor or the notes report a material uncertainty about going concern ("ketidakpastian material terkait kelangsungan usaha"), "no" when the report contains no such statement, "not_found" when the auditor's report and the going-concern notes are not in the file.
- detail: one sentence; page_number is required for "yes".

CONTEXT USE
- The quantitative data and news below are context only. Do not copy them as report findings; cite the report.
- fiscal_year = the year of the financial statements in the report (e.g. 2025).

OUTPUT
- Write every text field in Bahasa Indonesia.
- Return ONLY one JSON object, no Markdown, no comments, exactly these fields:
{
  "fiscal_year": int,
  "disclosed_risks": [ { "finding": str, "why_it_matters": str|null, "page_number": int|null, "section": str|null, "not_found": bool } ],
  "narrative_vs_numbers": [ same shape ],
  "new_insights": [ same shape ],
  "figure_checks": [ { "metric": "revenue"|"net_income"|"total_assets", "report_value": number|null, "page_number": int|null, "not_found": bool } ],
  "auditor_opinion": { "opinion": str, "auditor": str|null, "page_number": int|null },
  "going_concern": { "doubt": "yes"|"no"|"not_found", "detail": str|null, "page_number": int|null }
}
- Every list needs at least one item. No other fields.
```

## Input part

```text
Company: {company_name} ({ticker})
Review type: {review_type}; evaluation purpose: {evaluation_purpose}; deal value (IDR): {deal_value}
Report file: {report_file_name}

Quantitative data (gold snapshot):
{gold_context}

News analysis (L2):
{news_context}

Read the attached report and return the JSON object.
```

## Retry part (attempts 2 and 3)

Appended after the input part when the endpoint answered 422.

```text
Your previous output was rejected by the validator. Fix ONLY what the errors describe, keep everything that was valid, and return the full corrected JSON object (no Markdown).

Errors:
{validation_errors}

Previous output:
{previous_output}
```

## Example output

Checked by `backend/tests/test_prompt_examples.py` against `DocumentAnalysisOut`.

```json
{
  "fiscal_year": 2025,
  "disclosed_risks": [
    {"finding": "Laporan mengungkapkan risiko likuiditas akibat utang jangka pendek proyek konstruksi yang jatuh tempo pada 2026.", "why_it_matters": "Sejalan dengan tanda HIGH_LEVERAGE; risiko keterlambatan pembayaran kepada mitra.", "page_number": 118, "section": "Manajemen Risiko", "not_found": false},
    {"finding": "Risiko sanksi regulator yang diberitakan tidak diungkapkan dalam laporan.", "why_it_matters": "Risiko kepatuhan belum diakui manajemen.", "not_found": true}
  ],
  "narrative_vs_numbers": [
    {"finding": "Manajemen menyebut kinerja 'pulih kuat', tetapi laporan laba rugi menunjukkan rugi bersih yang membesar.", "why_it_matters": "Narasi manajemen terlalu optimistis dibanding angka.", "page_number": 24, "section": "Analisis dan Pembahasan Manajemen", "not_found": false}
  ],
  "new_insights": [
    {"finding": "Perseroan belum memenuhi rasio keuangan dalam perjanjian pinjaman sindikasi dan memperoleh waiver dari kreditur.", "why_it_matters": "Pelanggaran covenant dapat memicu percepatan pembayaran utang.", "page_number": 205, "section": "Catatan 22 - Pinjaman Bank", "not_found": false}
  ],
  "figure_checks": [
    {"metric": "revenue", "report_value": 15234567000000, "page_number": 152, "not_found": false},
    {"metric": "net_income", "report_value": -1234567000000, "page_number": 152, "not_found": false},
    {"metric": "total_assets", "report_value": 80123456000000, "page_number": 150, "not_found": false}
  ],
  "auditor_opinion": {"opinion": "unqualified_with_emphasis", "auditor": "KAP Contoh & Rekan", "page_number": 140},
  "going_concern": {"doubt": "yes", "detail": "Auditor menyatakan adanya ketidakpastian material terkait kelangsungan usaha.", "page_number": 141}
}
```
