# LLM usage and cost per review

Written 2026-12-08 (Phase 4, part H). The prices are the ones in `.env` (`LLM_PRICE_*`, `GEMINI_PRICE_*`, `EMBEDDING_PRICE_PER_1M`, USD per 1M tokens): input 0.75 / output 3.75 for the OpenAI agents and for Gemini, 0.15 for embeddings. Check them against the providers' current price lists before quoting a figure; this file only applies them.

## What is measured and what is estimated

| Step | Model | Source of the figure |
|---|---|---|
| L3 document analysis (C2) | Gemini (`gemini-3.5-flash-lite` during the tests, D4.25) | **Measured**: token counts from the Gemini response, stored in `review.items.llm_usage` |
| Insight embeddings | `text-embedding-3-small` | **Measured**: stored in `llm_usage` |
| L2 web research (C1) | `gpt-4.1-mini` | **Estimated**: the n8n AI Agent node does not expose token counts (D3.32) |
| Synthesis (C3) | `gpt-4.1-mini` | **Estimated**, same reason |

The OpenAI estimate uses about 4 characters per token, the prompt sizes in the workflow files and the average sizes of stored outputs (13 completed review items on 2026-12-08). An agent sends its whole conversation again on every model call, so input tokens grow with each tool call. The real figures are on the OpenAI Usage page.

## Measured: L3 annual report (Gemini)

AKRA, `AKR2025.pdf` (13.6 MB), batch `3b308dec`, 2026-12-08:

| Input tokens | Output tokens | Cost at `.env` prices |
|---|---|---|
| 245,152 | 1,304 | USD 0.19 |

- One annual report is about a quarter of a million input tokens. That is why the free tier of `gemini-3.5-flash` returned 429 (the request alone is near or above its per-minute token limit), and why billing is needed before the demo.
- A larger PDF (WIKA, 27.1 MB) was rejected with 400 Bad request.
- With D4.22 the same PDF is analysed once: the next review of the same ticker and file costs nothing for L3 (AKRA batch `57c7ab75`, no Gemini call).

## Estimated: OpenAI agents (gpt-4.1-mini)

| Agent | Basis | Input tokens | Output tokens | Cost |
|---|---|---|---|---|
| C1 web research | system prompt about 750 tokens; 3–4 Tavily searches of up to 10 results (about 1,750 tokens each); about 5 model calls; output about 2,300 tokens | about 24,000 | about 2,500 | about USD 0.03 |
| C3 synthesis | system prompt about 1,150 tokens; review context (gold snapshot) about 1,200; module results (L2 + event study + L3) about 4,300; past insights and relationship assessment about 2,000; about 6 model calls; report about 1,700 tokens | about 36,000 | about 2,000 | about USD 0.035 |
| Embeddings (L2 and L3 insights) | measured | under 1,000 | – | under USD 0.001 |

A validation retry (422, up to 3 attempts) repeats the agent run and can double its cost.

## Per review

| Modules | First review of a PDF | Repeat review, same PDF |
|---|---|---|
| L1 only | about USD 0.035 (C3 only) | same |
| L1 + L2 | about USD 0.07 | same |
| L1 + L3 | about USD 0.22 | about USD 0.035 |
| L1 + L2 + L3 | about USD 0.25 | about USD 0.07 |

L1 itself (prices, ratios, scores) runs in Python with no LLM. Tavily search credits are not included.

## How to get the real OpenAI figures

platform.openai.com → Usage, filtered by day and model (`gpt-4.1-mini`, `text-embedding-3-small`). Recording them per review would need the token counts of the model sub-node, which only a Code node can read (D3.32); this stays out of scope unless decided otherwise.
