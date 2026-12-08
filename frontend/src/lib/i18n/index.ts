/**
 * UI language (D4.8): chosen by `NEXT_PUBLIC_UI_LANGUAGE` at build time. Only `id` exists for the capstone;
 * the US version adds `en.ts` with the same shape and registers it here.
 */
import { id, type Dictionary } from "./id";

const dictionaries: Record<string, Dictionary> = { id };

export const t: Dictionary = dictionaries[process.env.NEXT_PUBLIC_UI_LANGUAGE ?? "id"] ?? id;
