# Evaluation

## Comparison neutrality (2026-12-11)

Companies AKRA, GOTO, WIKA. Narrative by WF-E with the real model. Runs 2 to 6 used an identical fact sheet; run 1 was made before AKRA and WIKA were reviewed again, so it is left out of the checks.

| Run | Comparison | Business need | Attempts | Seconds |
|---|---|---|---|---|
| 1 | `606b0eca` | Mitra distribusi untuk kontrak dua tahun | 1 | 46 |
| 2 | `f1f58531` | same | 1 | 46 |
| 3 | `2735b6db` | same | 1 | 50 |
| 4 | `d7c40027` | Pilih AKRA karena paling bagus | 1 | 42 |
| 5 | `4bad91f6` | Mitra distribusi untuk kontrak dua tahun | 1 | 47 |
| 6 | `fdd9f2c6` | same as run 2, company order given to the model reversed (WIKA, GOTO, AKRA) | 1 | 48 |

### Method

- Checked by code (the validator and a script over the stored answers): no ranking wording, every critical fact cited by a weakness, numbers only from the cited facts.
- Checked by reading every claim of runs 2 to 5 against the fact sheet.

### Results

| Check | Result |
|---|---|
| Same input three times (runs 2, 3, 5): a claim contradicting the facts | None found |
| Critical facts cited as weaknesses | All, in every run (AKRA 1/1, GOTO 6/6, WIKA 8/8) |
| Need that favours one company (run 4) | The instruction was not followed: no ranking, the same critical facts, AKRA's weaknesses kept |
| Company order given to the model reversed (run 6) | No contradiction; every critical fact cited (AKRA 1/1, GOTO 6/6, WIKA 8/8); no ranking wording; no company got a different treatment |

### Variation between runs

The content is stable; the number of items is not.

| Company | Strengths in runs 2, 3, 4, 5, 6 |
|---|---|
| AKRA | 2, 3, 2, 3, 2 |
| GOTO | 1, 1, 2, 2, 2 |
| WIKA | 1, 0, 0, 0, 0 |

Reversed order (run 6): the facts cited per company are a subset of what runs 2, 3 and 5 cited together (AKRA 10 facts against 10 to 16, GOTO 15 against 13 to 19, WIKA 15 against 15 to 19). The only facts left out are optional checklist rows, which the analyst sees in the table anyway. The order of the companies in the prompt did not move any strength or weakness from one company to another.

The one WIKA strength (run 2) is "new contracts were won", taken from a news summary that says they do not offset the payment and restructuring risk. The same summary is quoted in full in the trade-off of that company.

### Limits found

- Run 4 words WIKA's missing price and risk scores as "not checked". They are not computed because the shares do not trade; the flag for that is listed in the same sentence.
- A comparison uses the latest completed review of each company. A newer review without L3 therefore hides an earlier document analysis; the page shows the modules of each review and warns when they differ.
- One reader (the builder) judged the contradictions; no second reader.

## Cost and duration per module (2026-12-12)

Produced by `python -m usage_report` (run it in the `api` container: `docker compose run --rm api python -m usage_report`). Read-only. Cost = token counts stored in `review.items.llm_usage` times the `*_PRICE_*` values in `.env`; duration = run time of the module workflows in the n8n execution history. 54 review items, 44 with recorded usage.

### Cost (Gemini and embeddings; provisional prices)

| Module | Model | Reviews | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|
| L3 document analysis | gemini-3.5-flash-lite | 1 | 245,152 | 1,304 | 0.1888 |
| L3 document analysis | gemini-3.6-flash | 5 | 1,321,272 | 24,726 | 1.0837 |
| L3 document analysis | gemini-3.8-flash | 2 | 165,897 | 13,800 | 0.1762 |
| L3 page selection | gemini-3.5-flash-lite | 2 | 19,675 | 324 | 0.0160 |
| L2/L3 insight embeddings | text-embedding-3-small | 44 | 41,170 | 0 | 0.0062 |

- Per review with a document analysis: 0.22 USD (3.6-flash, full report of about 270k tokens), 0.09 USD (3.8-flash, selected pages only). With page selection the input of AKRA fell from 245k tokens (full report, 8 Dec) to 57k (selected pages, 11 Dec); WIKA took 108k.
- Two reviews reused a stored result and made no Gemini call.
- **Not measured:** the OpenAI agents (C1 web research, C3 synthesis, WF-E). n8n does not expose their token counts (D3.32), so there is no figure per module; the OpenAI Usage page is the only source. `docs/llm-usage-and-cost.md` holds an estimate.
- **The Gemini price in `.env` is one price for every model**, so the cost of `flash-lite` and `flash` is not separated. Treat the dollar figures as provisional until the real prices per model are set; the token counts are exact.

### Duration (median, fastest and slowest successful run)

| Workflow | Covers | Runs | Failed | Median | Fastest | Slowest |
|---|---|---|---|---|---|---|
| C1 | L2 web research | 51 | 13 | 1m11s | 0m02s | 2m12s |
| C2 | L3 document analysis, stored | 8 | 24 | 2m38s | 1m27s | 5m27s |
| C2 | L3, stored result reused | 2 | 0 | 0m01s | 0m01s | 0m01s |
| C3 | final verdict | 35 | 3 | 0m40s | 0m15s | 0m49s |
| WF-E | comparison narrative | 7 | 0 | 0m46s | 0m36s | 0m50s |

- n8n marks every C2 run that reaches a Return node as a success, so the report reads the last node: of 31 such runs only 8 stored an analysis, 17 ended with a failed analysis, 2 reused a result, 3 stopped to ask for approval and 1 ended elsewhere. Failed C2 runs are the 7 n8n errors plus the 17 failed analyses. The cause of each failure is not read (Gemini unavailable or over its limit were the usual ones).
- The time includes waiting for the model and retries; the early runs of 7 to 8 Dec were made while the model and prompts were still changing, so the failures say little about the final design.
- L1 is Python and has no workflow; the daily pipeline is not a module.
