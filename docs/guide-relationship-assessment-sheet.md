# Guide: `relationship_assessment` Sheet Tab

The internal relationship assessment (decisions D2.20–D2.23 in `implementation/fase2.md`) is entered in a second tab of the intake spreadsheet. WF-A reads it and posts unprocessed rows to `POST /relationship-assessments`.

Template: `n8n/templates/relationship_assessment_template.csv` (header + three example rows).

## 1. Import the template

1. Open the intake spreadsheet (the one that holds the `watchlist_intake` tab).
2. Add a tab: click **+** at the bottom left, then rename it to exactly `relationship_assessment` (lower case, underscore).
3. With the new tab selected: **File → Import → Upload**, choose `relationship_assessment_template.csv`.
4. In the import dialog choose:
   - **Import location:** *Replace current sheet*
   - **Separator type:** *Comma*
   - **Convert text to numbers, dates, and formulas:** **unticked** (keeps `2026Q4` and the empty write-back cells as plain text)
5. Click **Import data**. Row 1 must read exactly:

   `ticker | period | payment_timeliness | delivery_quality | incident_count | previous_conditions_met | notes | assessor | intake_status | intake_message | processed_at`

6. Optional: **View → Freeze → 1 row**.

Do not rename or reorder the header cells; WF-A maps columns by these names.

## 2. Columns

| Column | Filled by | Allowed values |
|---|---|---|
| `ticker` | author | IDX code without suffix, e.g. `EXCL`; must be an **active partner** in the watchlist (D2.22) |
| `period` | author | `YYYYQn`, e.g. `2026Q4` |
| `payment_timeliness` | author | integer 1–5 (1 = very late, 5 = always on time) |
| `delivery_quality` | author | integer 1–5 (1 = poor, 5 = excellent) |
| `incident_count` | author | integer ≥ 0 in the period |
| `previous_conditions_met` | author | `yes` / `partial` / `no` / `n/a` (`n/a` when the last decision had no conditions) |
| `notes` | author | free text, optional |
| `assessor` | author | name or team of the person assessing |
| `intake_status` | n8n | `added` or `error` |
| `intake_message` | n8n | result or error message |
| `processed_at` | n8n | timestamp of the last processing |

Recommended data validation (**Data → Data validation**), optional:
- C:D (`payment_timeliness`, `delivery_quality`): *Number between* 1 and 5.
- E (`incident_count`): *Number greater than or equal to* 0.
- F (`previous_conditions_met`): *Dropdown* `yes, partial, no, n/a`.

## 3. What each example row does (D2.21)

| Row | Rule hit | Event |
|---|---|---|
| EXCL | `previous_conditions_met = no` | `relationship_concern`, **HIGH** → suggestion `L1,L2,L3` |
| JSMR | `delivery_quality ≤ 2` | `relationship_concern`, **MEDIUM** → suggestion `L1,L2` |
| TLKM | none | assessment stored, no event |

MEDIUM is opened when `payment_timeliness ≤ 2`, `delivery_quality ≤ 2` or `incident_count ≥ 3`; HIGH when `previous_conditions_met = no`. Each new poor row opens one event.

The example rows are fictitious demo data, not real assessments of these companies.

## 4. Editing and resubmitting

- A row whose `processed_at` is filled is not sent again, even after an edit. To resubmit it, clear `intake_status`, `intake_message` and `processed_at` and run WF-A with **Manual run**; it is stored as a **new** assessment (append-only), and the newest row for a ticker wins.
- To correct a mistake, prefer a new row with the same ticker and period.
- Rows for candidates, terminated or unknown tickers come back with `intake_status = error`.

## 5. After import

Leave `intake_status`, `intake_message` and `processed_at` empty; WF-A fills them within about a minute (Google Sheets Trigger) or at once with **Manual run** (`docs/n8n-guide-phase2.md` §3.2).
