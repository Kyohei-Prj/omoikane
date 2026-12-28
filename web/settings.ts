import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import type { ThinkingLevel } from "../cli/types.js";

export const SETTINGS_KEYS = ["baseUrl", "model", "contextWindow", "thinking", "timeoutMs"] as const;
export type SettingsKey = (typeof SETTINGS_KEYS)[number];

export interface Settings {
  baseUrl: string | null;
  model: string | null;
  contextWindow: number | null;
  thinking: ThinkingLevel | null;
  timeoutMs: number | null;
}

export const EMPTY_SETTINGS: Settings = { baseUrl: null, model: null, contextWindow: null, thinking: null, timeoutMs: null };

export function readSettings(path: string): Settings {
  if (!existsSync(path)) return { ...EMPTY_SETTINGS };
  try {
    return { ...EMPTY_SETTINGS, ...(JSON.parse(readFileSync(path, "utf-8")) as Partial<Settings>) };
  } catch {
    return { ...EMPTY_SETTINGS };
  }
}

export function writeSettings(path: string, settings: Settings): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, `${JSON.stringify(settings, null, 2)}\n`);
}
