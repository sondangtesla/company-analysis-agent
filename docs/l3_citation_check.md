# L3 citation check, WIKA and GOTO

Each claim of a stored L3 result, the page it cites and what that page says. **Pre-check:** made on 12 Dec by reading the text of the cited page in the local PDF (WIKA pages 900 and 901 are scans and were read as images). **Author (15 Dec):** the 17 claims not marked Yes on 12–14 Dec, searched in the PDF viewer through links to the cited page and the other pages named here. The mark says whether the facts are in the report (`ok`, `partly`, `wrong`); `ok` does not mean that all of them are on the cited page. Result: 11 `ok`, 4 `partly`, 2 `wrong`. W15 and W22 were first marked `ok`, because their figures are in the report, and changed to `wrong` once the sum and the reasoning were checked.

**Correction (15 Dec), found by the author.** Some WIKA pages are two halves of one wide spread (732–733, 734–735, 738–739). The text of the whole spread is in both PDF pages, so reading the extracted text of a page also returns text that is not shown on it. The cited pages were checked again for this: W11 moved from Yes to Partly and W19 from Partly to No.

Page numbers are PDF page numbers, not the printed ones.

- WIKA: review `54d4d872` (11 Dec, `gemini-3.8-flash`, 193 selected pages of 1,115), `backend/data/wika.pdf`.
- GOTO: review `02c15bb7` (14 Dec, `gemini-3.8-flash`, 80 selected pages of 497), `backend/data/goto.pdf` (same MD5 as the file analysed). It replaces the pre-check of the 7 Dec result (full report, 13 claims: 6 yes, 6 partly, 1 no).

Pre-check marks: **Yes** = the cited page supports the claim. **Partly** = the main point is on the page, the rest is elsewhere or not found. **No** = the claim is wrong or the cited page does not support it.

## Look at these first

| Id | Page | What is wrong |
|---|---|---|
| W15 | 911 | The total of debt due within 12 months is added wrongly: Rp3.53 tn is stated, the components it lists add to **Rp3.76 tn** (short-term loans 241.67 bn + current bank loans 879.71 bn + bonds 1,437.50 bn + sukuk 1,118.63 bn + medium-term notes 80 bn). Rp3.53 tn equals the sum without the short-term loans plus lease liabilities. |
| W22 | 361 | Says the fall in liabilities came partly from the sukuk default. A default does not reduce a liability: the unpaid principal is still owed. |
| W19 | 738 | The cited page shows none of it; the text is on the next page. |
| GOTO, concentration | 464–465 | The checklist says nothing was found. The report states it, on pages that were not sent. |

## WIKA

| Id | Claim (short) | Page | Pre-check | What the page shows | Author |
|---|---|---|---|---|---|
| W1 | Covenant breaches (current ratio, gearing, EBITDA/interest); cross-default waiver to 23 Jun 2026 | 1027 | Partly | Current ratio breach and the waiver; the debt-to-equity and EBITDA/interest breaches are on 1046 | ok |
| W2 | Three sukuk series matured unpaid, not extended, no quorum | 1046 | Yes | As stated | |
| W3 | Rorotan land advance Rp1,066 bn forfeited after Supreme Court ruling 234 B | 1068 | Yes | As stated | |
| W4 | Related-party revenue Rp4.89 tn (36.68%) | 1062 | Partly | The list starts on 1062; the total is on 1063 | ok |
| W5 | Revenue matches | 912 | Yes | 13,325,491,533 thousand | |
| W6 | Net loss to owners matches | 912 | Yes | (9,708,961,670) thousand | |
| W7 | Total assets match | 910 | Yes | 50,147,085,694 thousand | |
| W8 | Going concern doubt: comprehensive loss, deficit, capital deficiency, sukuk default | 901 | Yes | Auditor's material uncertainty paragraph with the same figures | |
| W9 | Auditor and opinion (unqualified with emphasis) | 900 | Yes | RSM firm, unqualified; the going concern paragraph follows on 901 | |
| W10 | Liquidity risk: operating cash flow -348.04 bn, sukuk default 681.23 bn, Tranche C deferred to Jun 2026 | 732 | Partly | The liquidity risk; the deferral is on 733, the cash flow is on 914, the default on 901 | ok |
| W11 | Project delay and cost overrun risk (budget, land, prices) | 734 | Partly | The risk, the budget and the prices; land is on 735 | |
| W12 | Rating cut to idSD in early 2026 after missed coupons | 376 | Partly | The downgrade and its reason; the grade "idSD" appears on 411 only | ok |
| W13 | Equity of owners -884.71 bn, deficit 19.29 tn | 911 | Yes | As stated | |
| W14 | Operating cash flow -348.04 bn against +68.22 bn in 2024 | 914 | Yes | As stated (the net loss in the same sentence is on 912) | |
| W15 | Debt due within 12 months Rp3.53 tn against cash Rp2.75 tn | 911 | **No** | Components correct, total wrong (see above) | wrong |
| W16 | Covenant breach and waiver (checklist) | 1027 | Partly | As W1 | ok |
| W17 | Litigation: Rorotan, Subang land, Angkasa Pura I claim, WIKA Gedung suits | 1068 | Partly | Rorotan only; the others are on 1070 to 1073 | ok |
| W18 | Related parties: cash 2.58 tn, restricted 450.12 bn, loans 18.50 tn, payables 635.52 bn, revenue 4.89 tn | 1059 | Partly | Cash and restricted cash; loans on 1061, payables on 1062, revenue on 1063 | ok |
| W19 | Government contracts 86%, main clients IKN, PUPR, Pertamina Energy Terminal, Bukit Asam, Jasa Marga | 738 | **No** | Nothing of it is shown on 738. 86% government sector, IKN and PUPR are on 739; Bukit Asam and Jasa Marga are on neither | partly (the text is on 739) |
| W20 | Events after the period: share transfer, WIKA IKON and WIKA Gedung loans, rating idSD | 1083 | Partly | The share transfer; the loans are on 1084, the rating is not there | partly |
| W21 | Full year 2025 audited by the RSM firm | 900 | Yes | As stated | |
| W22 | Liabilities down 3.13 tn; partly from restructuring gain and sukuk default | 361 | **No** | The decrease and management's explanation; the inference is wrong (see above). The HSBC gain of 688.68 bn is on 1027 | wrong |
| W23 | Net loss 10,135.18 bn = 220.61% of the plan's loss | 380 | Yes | As stated | |

## GOTO

| Id | Claim (short) | Page | Pre-check | What the page shows | Author |
|---|---|---|---|---|---|
| G1 | Loan Facility II Rp4.65 tn (UOB, DBS), 4 years; liabilities to tangible net worth at most 3:1, net cash at least USD300 m | 445 | Partly | The covenants and the 48-month maturity; the amount, lenders and September 2025 signing are on 444 | partly |
| G2 | BHL equity-linked bonds USD150 m, carried at Rp2.88 tn, guaranteed, conversion at Rp135 until Oct 2028 | 446 | Yes | As stated | |
| G3 | Provision on financing and lending receivables 407.68 bn against 173.55 bn; write-offs of loans 421.59 bn and financing 215.00 bn | 422 | Partly | The provision and the financing write-off; the loan write-off is on 423 | ok |
| G4 | Revenue matches | 352 | Yes | 18,322,117 million | |
| G5 | Net loss to owners matches | 353 | Yes | (1,185,654) million | |
| G6 | Total assets match | 350 | Yes | 45,757,642 million | |
| G7 | Unqualified opinion, KAP Purwanto Susanti dan Surja | 339 | Yes | As stated | |
| G8 | Full year 2025 audited by that firm (member of Ernst & Young Global), unmodified opinion | 339 | Yes | As stated | |
| G9 | Net revenue up 15% to 18.32 tn (fintech +74%, on-demand +14%), operating cash flow 307 bn; consistent with the statements | 158 | Partly | The growth rates; the totals are on 157 and 352, the cash flow on 356 | ok |
| G10 | Fintech risk: credit, regulation, external fraud; limits, policies, tiered governance | 293 | Yes | As stated | |
| G11 | Regulatory and legal risk, handled by coordination with the authorities | 296 | Yes | As stated | |
| G12 | Market risk: currency, equity price, floating rate 4.66 tn; 100 bp moves the loss by 36.38 bn | 488 | Partly | The interest rate part only | partly |
| G13 | Operating cash flow 307.03 bn against -622.11 bn (checklist) | 356 | Yes | As stated | |
| G14 | Debt due within 12 months (four lines) against cash 21.76 tn, cash ratio 2.0x (checklist) | 351 | Partly | The four debt lines; cash is on 350; the ratio is the model's own and is correct | ok |
| G15 | No covenant breach (checklist) | 445 | Yes | All requirements of the long-term loans were met | |
| G16 | Cloud commitment USD44.61 m; guarantee of the BHL bonds (checklist, litigation) | 481 | Partly | The commitment; the guarantee is on 446 | ok |
| G17 | Related-party revenue 1.31 tn (7.13%), Bank Jago 2.83 tn (6.18% of assets) (checklist) | 472 | Yes | As stated | |

Items without a page, and what the report says:

| Item | Result given | The report | Page sent |
|---|---|---|---|
| Concentration | Not found | No customer reached 10% of net revenue (464); no supplier above 10% (465) | No |
| Events after the period | Not found | No material information or facts after the audit report date (175) | No |
| Litigation | Not mentioned | No legal proceedings with a material impact (298) | No |
| Going concern | No doubt | The opinion has no going concern paragraph (339); management plans are in note 37 (495–496) | No (note 37) |

## Tally of the pre-check

| Company | Claims | Yes | Partly | No |
|---|---|---|---|---|
| WIKA | 23 | 11 | 9 | 3 |
| GOTO | 17 | 11 | 6 | 0 |
| **Total** | **40** | **22 (55%)** | **15 (37.5%)** | **3 (7.5%)** |

Most "partly" cases are a sentence that joins facts from several pages and cites one of them.
