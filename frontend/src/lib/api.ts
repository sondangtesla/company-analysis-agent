/**
 * Typed FastAPI client. Types come from the live OpenAPI schema (`npm run gen:api`), never written by hand.
 * The dashboard calls FastAPI only (SPEC §6).
 */
import createClient from "openapi-fetch";

import type { components, paths } from "./api-types";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export const api = createClient<paths>({ baseUrl: API_BASE_URL });

type Schemas = components["schemas"];
export type WatchlistRow = Schemas["WatchlistRow"];
export type CompanyDetail = Schemas["CompanyDetail"];
export type BatchSummary = Schemas["BatchSummary"];
export type BatchDetail = Schemas["BatchDetail"];
export type ReviewItemReport = Schemas["ReviewItemReport"];
export type ModuleCode = ReviewItemReport["modules"][number];
export type ComparisonDetail = Schemas["ComparisonDetail"];

/** Error body of FastAPI (`ErrorResponse` or validation details) turned into one readable line. */
export function errorMessage(error: unknown): string {
  if (error && typeof error === "object" && "detail" in error) {
    const detail = (error as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : String(d)))
        .join("; ");
    }
  }
  if (error instanceof Error) return error.message;
  return String(error);
}
