# Analyst Dashboard (Next.js)

The analyst's screen (`SPEC.md` §6): watchlist, ticker detail, review batches and reports. It calls FastAPI only.

## Requirements

- Node.js 26 (`.nvmrc`) and npm
- The `api` container running (`docker compose up -d` in the repository root), with `CORS_ORIGINS=http://localhost:3000` in `.env`

## Run

**Docker (default, D4.16):** the `dashboard` service in the root `docker-compose.yml` builds a production image (standalone output) and starts with the other services.

```bash
docker compose up -d                       # all services; dashboard on http://localhost:3000
docker compose up -d --build dashboard     # rebuild after a frontend change
```

`NEXT_PUBLIC_API_BASE_URL` and `NEXT_PUBLIC_UI_LANGUAGE` are compiled in at build time (build args, defaults `http://localhost:8000` and `id`); change them in the root `.env` and rebuild.

**Development (hot reload):** stop the container first (`docker compose stop dashboard`), because both use port 3000.

```bash
npm install
cp .env.example .env.local   # optional: defaults are http://localhost:8000 and Bahasa Indonesia
npm run dev                  # http://localhost:3000
```

## Scripts

| Script | Purpose |
|---|---|
| `npm run dev` | Development server on port 3000 |
| `npm run build` | Production build with type check |
| `npm run lint` | ESLint |
| `npm run gen:api` | Regenerate `src/lib/api-types.ts` from `http://localhost:8000/openapi.json` (run after any API change) |

## Structure

| Path | Content |
|---|---|
| `src/app/` | Pages (App Router) |
| `src/lib/api.ts` | Typed `openapi-fetch` client and response types |
| `src/lib/api-types.ts` | Generated from the FastAPI OpenAPI schema; do not edit |
| `src/lib/i18n/` | UI strings (`id.ts`); `NEXT_PUBLIC_UI_LANGUAGE` selects the language |
| `src/lib/format.ts` | Rupiah, percent and date formatting (`id-ID`, WIB) |
| `src/hooks/use-api.ts` | Browser data loading with optional polling |
| `src/components/ui/` | shadcn/ui components |

Numbers from SQL `numeric` columns arrive as strings; the formatters in `src/lib/format.ts` convert them.
Dark mode follows the operating-system setting.
