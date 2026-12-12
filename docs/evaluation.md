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
