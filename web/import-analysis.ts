import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { firstJsonObjectText } from "../cli/gates.js";
import { CLI_DEFAULTS } from "../cli/types.js";
import type { Settings } from "./settings.js";
import { importsDir } from "./imports.js";

const ANALYSIS_TIMEOUT_MS = 600000;
const KINDS = new Set(["granularity", "constraint", "domain_shift", "rename", "other"]);

export interface AnalysisFinding { kind: string; severity: string; summary: string; detail: string }

export interface AnalysisResult {
  created_at: string;
  run_id: string;
  model: string;
  findings: AnalysisFinding[];
}

export function analysisPath(projectsDir: string, projectId: string, importId: string): string {
  return join(importsDir(projectsDir, projectId), `${importId}.analysis.json`);
}

export function readAnalysis(projectsDir: string, projectId: string, importId: string): AnalysisResult | null {
  try {
    return JSON.parse(readFileSync(analysisPath(projectsDir, projectId, importId), "utf-8")) as AnalysisResult;
  } catch {
    return null;
  }
}

export function writeAnalysis(projectsDir: string, projectId: string, importId: string, result: AnalysisResult): void {
  const dir = importsDir(projectsDir, projectId);
  mkdirSync(dir, { recursive: true });
  const path = analysisPath(projectsDir, projectId, importId);
  writeFileSync(`${path}.tmp`, `${JSON.stringify(result, null, 2)}\n`);
  renameSync(`${path}.tmp`, path);
}

export function analysisPrompt(repoRoot: string, packet: Record<string, unknown>): string {
  const prompt = readFileSync(join(repoRoot, ".pi", "prompts", "import-analyze.md"), "utf-8");
  return `${prompt}\n\n${JSON.stringify(packet, null, 2)}`;
}

export async function requestAnalysis(settings: Settings, userText: string): Promise<{ model: string; text: string }> {
  const baseUrl = settings.baseUrl ?? CLI_DEFAULTS.baseUrl;
  const model = settings.model ?? CLI_DEFAULTS.model;
  const response = await fetch(`${baseUrl.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ model, messages: [{ role: "user", content: userText }], temperature: 0 }),
    signal: AbortSignal.timeout(Math.min(settings.timeoutMs ?? ANALYSIS_TIMEOUT_MS, ANALYSIS_TIMEOUT_MS)),
  });
  if (!response.ok) throw new Error(`LLM request failed: ${response.status}`);
  const data = await response.json() as { choices?: { message?: { content?: string } }[] };
  return { model, text: data.choices?.[0]?.message?.content ?? "" };
}

export function parseFindings(text: string): AnalysisFinding[] {
  const record = JSON.parse(firstJsonObjectText(text)) as { findings?: unknown };
  if (!Array.isArray(record.findings)) throw new Error("analysis reply has no findings array");
  return record.findings.map(toFinding).filter((finding): finding is AnalysisFinding => finding !== null);
}

function toFinding(value: unknown): AnalysisFinding | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  const summary = typeof record.summary === "string" ? record.summary.trim() : "";
  if (summary === "") return null;
  return {
    kind: kindOf(record.kind),
    severity: severityOf(record.severity),
    summary,
    detail: typeof record.detail === "string" ? record.detail : "",
  };
}

function kindOf(value: unknown): string {
  return typeof value === "string" && KINDS.has(value) ? value : "other";
}

function severityOf(value: unknown): string {
  return value === "high" || value === "low" ? value : "medium";
}
