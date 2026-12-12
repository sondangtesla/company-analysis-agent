# n8n guide: WF-E Comparison narrative

`WF-E Comparison` writes the narrative of a company comparison. The backend builds the fact sheet and checks the answer; the workflow only asks the model.

```
Comparison webhook -> Get comparison -> First attempt -> Build prompt -> Comparison agent (OpenAI)
  -> POST narrative -> Result: 200 Completed | 422 retry with the errors (3 attempts) | otherwise POST failure
```

Prompt: `n8n/prompts/comparison.md`. Draft: `n8n/workflows/wf_e_comparison.json`.

## 1. Import and connect

1. n8n > **Create workflow** > menu > **Import from file** > `n8n/workflows/wf_e_comparison.json`.
2. Check the credentials (they are matched by name):
   - `Comparison webhook`, `POST narrative`, `POST failure`: Header Auth `FastAPI secret`.
   - `OpenAI Chat Model`: `OpenAI account`, the same model as C3.
3. **Activate** (publish) the workflow.

## 2. Tell the backend where it is

1. Add to `.env`:

   ```
   N8N_COMPARISON_WEBHOOK_URL=http://n8n:5678/webhook/comparison
   ```

2. Recreate the API container so it reads the new value:

   ```
   docker compose up -d --force-recreate --no-deps api
   ```

## 3. Try one comparison

1. Open `http://localhost:8000/docs` > `POST /comparisons` > **Try it out**:

   ```json
   {"tickers": ["AKRA", "WIKA"], "business_need": "Mitra distribusi untuk kontrak dua tahun"}
   ```

   Expected: `201` with `"dispatched": true` and a `comparison_id`.
2. `GET /comparisons/{comparison_id}`: `status` goes from `queued` to `completed` within about a minute, and `narrative` is filled.
3. Read the narrative against `facts`: no winner, every `critical` fact appears as a weakness.

One comparison is one OpenAI call, more when the validator rejects an answer. It does not use Gemini.

| What you see | Meaning |
|---|---|
| `"dispatched": false` | The backend could not reach the webhook: workflow not active, or `.env` not reloaded |
| `status` stays `queued` | Look at the execution in n8n |
| `status` `failed` with `HTTP 422` | The model broke a neutrality rule three times; `error_message` says which |
| `status` `failed` with `AI Agent error` | OpenAI refused or timed out |

The facts stay readable in every case.

## 4. Neutrality check (plan Task 5)

To give the model the companies in the opposite order once: in **First attempt**, change the value of `company_order` to end in `.map(c => c.ticker).reverse()`, run one comparison, compare, then remove `.reverse()`. The stored narrative is always alphabetical.
