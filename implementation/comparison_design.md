# Company Comparison

**Status:** decisions approved by the author in discussion (2026-12-11); details marked "proposed" are approved with the plan. Nothing here is built yet.

## 1. Intent
An analyst compares reviewed companies against a business need and chooses. The system supplies facts as accurately as possible and **never takes sides**.

## 2. Decided by the author
- A new menu with side-by-side facts **and** an AI narrative of trade-offs.
- It uses the latest completed review of each company. The AI writes only from stored results; no PDF is read again.
- Python validates the narrative, the result is stored, and no winner is named.
- The analyst writes a one-sentence business need first.
- Neutrality is enforced strictly: all facts are shown honestly.

## 3. Approaches
| Approach | Trade-off |
|---|---|
| A. Facts table only | Cheapest; no explanation of trade-offs |
| **B. Facts table + validated AI narrative** (chosen) | Needs a prompt, a workflow, validation and evaluation |

## 4. Proposed details
- 2 to 4 companies (approved 2026-12-11); business need 10 to 300 characters.
- Page `/compare` with the navigation label "Bandingkan" (fifth page; `SPEC.md` §6 changes).
- Companies are always listed alphabetically, never ranked (approved 2026-12-11).
- "Stronger / weaker" marks per aspect (approved 2026-12-11): only when highest and lowest differ by **10 points** or more. Every company less than 10 below the highest is "stronger", every company less than 10 above the lowest is "weaker", and one that is both gets no mark.
- The agent runs in n8n, like every other agent in this project.
- The facts table works without the narrative, so it can be shown even if the model call fails.

## 5. Neutrality rules
1. Python builds every fact and every "stronger / weaker" mark.
2. Critical facts are always shown: HIGH flags, an auditor's opinion other than unqualified, going-concern doubt, diligence gaps, an unreliable score, AI risk HIGH.
3. The business need can change the explanation, never which facts are shown.
4. Every company gets the same structure, with at least one weakness or limitation.
5. Every claim cites fact ids; a number that is not in a cited fact is rejected.
6. Ranking and recommendation wording is rejected.
7. Warnings are shown when sectors, score profiles, review dates (more than 30 days apart) or modules differ.

**Limit:** validation cannot catch every slant in wording. The facts table is the reference, and the page says so.
