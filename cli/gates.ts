import { spawn } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join } from "node:path";
import { asRecord, parseManifest, type Manifest, type PipelineCtx } from "./types.js";

export interface PythonResult {
  exitCode: number;
  stdout: string;
  stderr: string;
}

export function runPath(ctx: PipelineCtx, rel: string): string {
  return join(ctx.runDir, rel);
}

export function repoPath(ctx: PipelineCtx, rel: string): string {
  return join(ctx.repoRoot, rel);
}

export function readRunText(ctx: PipelineCtx, rel: string): string {
  return readFileSync(runPath(ctx, rel), "utf-8");
}

export function readRunJson(ctx: PipelineCtx, rel: string): unknown {
  return JSON.parse(readRunText(ctx, rel)) as unknown;
}

export function readRunJsonOrNull(ctx: PipelineCtx, rel: string): unknown {
  return existsSync(runPath(ctx, rel)) ? readRunJson(ctx, rel) : null;
}

export function writeRunText(ctx: PipelineCtx, rel: string, text: string): void {
  mkdirSync(dirname(runPath(ctx, rel)), { recursive: true });
  writeFileSync(runPath(ctx, rel), text, "utf-8");
}

export function writeRunJson(ctx: PipelineCtx, rel: string, value: unknown): void {
  writeRunText(ctx, rel, `${JSON.stringify(value, null, 2)}\n`);
}

export function appendEvent(ctx: PipelineCtx, kind: string, detail: Record<string, unknown> = {}): void {
  const line = JSON.stringify({ ts: new Date().toISOString(), kind, run_id: ctx.runId, ...detail });
  mkdirSync(join(ctx.runDir, "logs"), { recursive: true });
  appendFileSync(join(ctx.runDir, "logs", "events.jsonl"), `${line}\n`, "utf-8");
  console.log(`[${ctx.runId}] ${kind} ${eventSummary(detail)}`.trim());
}

function eventSummary(detail: Record<string, unknown>): string {
  const parts = ["status", "verb", "stage", "script", "iteration", "passed", "message"];
  return parts.flatMap((key) => typeof detail[key] === "string" || typeof detail[key] === "number" || typeof detail[key] === "boolean" ? [`${key}=${String(detail[key])}`] : []).join(" ");
}

export function runPython(ctx: PipelineCtx, scriptRel: string, args: string[], logName: string): Promise<PythonResult> {
  return new Promise((resolve, reject) => {
    const child = spawn("uv", ["run", "python", repoPath(ctx, scriptRel), ...args], { cwd: ctx.repoRoot });
    const chunks: { out: string[]; err: string[] } = { out: [], err: [] };
    child.stdout.on("data", (chunk: Buffer) => chunks.out.push(chunk.toString()));
    child.stderr.on("data", (chunk: Buffer) => chunks.err.push(chunk.toString()));
    child.on("error", reject);
    child.on("close", (exitCode) => resolve(finishPython(ctx, chunks, exitCode ?? 1, logName)));
  });
}

function finishPython(ctx: PipelineCtx, chunks: { out: string[]; err: string[] }, exitCode: number, logName: string): PythonResult {
  const result = { exitCode, stdout: chunks.out.join(""), stderr: chunks.err.join("") };
  writeRunText(ctx, `logs/${logName}.txt`, `${result.stdout}${result.stderr}`);
  return result;
}

export class GateError extends Error {
  readonly script: string;

  constructor(script: string, message: string) {
    super(message);
    this.script = script;
  }
}

export async function mustRunPython(ctx: PipelineCtx, scriptRel: string, args: string[], logName: string): Promise<PythonResult> {
  const result = await runPython(ctx, scriptRel, args, logName);
  if (result.exitCode !== 0) throw new GateError(scriptRel, `${scriptRel} failed (${result.exitCode}): ${result.stderr.trim() || result.stdout.trim()}`);
  return result;
}

function parseTransitionOutput(stdout: string, verb: string): Manifest {
  try {
    return parseManifest(JSON.parse(stdout) as unknown);
  } catch (error) {
    throw new Error(`transition ${verb} returned invalid manifest: ${error instanceof Error ? error.message : String(error)}`);
  }
}

export async function transition(ctx: PipelineCtx, verb: string, ...args: string[]): Promise<Manifest> {
  const result = await runPython(ctx, "scripts/state/transition.py", [verb, ctx.runDir, ...args], `transition-${verb}`);
  if (result.exitCode !== 0) throw new Error(`transition ${verb} failed: ${result.stderr.trim() || result.stdout.trim()}`);
  const manifest = parseTransitionOutput(result.stdout, verb);
  appendEvent(ctx, "transition", { verb, status: manifest.status });
  return manifest;
}

export async function loadManifest(ctx: PipelineCtx): Promise<Manifest> {
  const result = await runPython(ctx, "scripts/state/transition.py", ["show", ctx.runDir], "transition-show");
  if (result.exitCode !== 0) throw new Error(`transition show failed: ${result.stderr.trim() || result.stdout.trim()}`);
  return parseTransitionOutput(result.stdout, "show");
}

export async function recordArtifact(ctx: PipelineCtx, key: string, rel: string): Promise<void> {
  await transition(ctx, "record-artifact", key, rel);
}

export async function recordArtifacts(ctx: PipelineCtx, records: Array<readonly [string, string]>): Promise<void> {
  for (const [key, rel] of records) await recordArtifact(ctx, key, rel);
}

export async function schemaGate(ctx: PipelineCtx, schemaRel: string, instanceRel: string, logName: string): Promise<void> {
  const instance = isAbsolute(instanceRel) ? instanceRel : runPath(ctx, instanceRel);
  await mustRunPython(ctx, "scripts/validate_artifact.py", [repoPath(ctx, schemaRel), instance], logName);
}

function stripFence(ctx: PipelineCtx, stage: string, raw: string): string {
  const match = raw.match(/```[^\n]*\n?([\s\S]*?)```/);
  if (!match) return raw;
  writeRunText(ctx, `logs/fence-stripped-${stage}.txt`, match[1]);
  return match[1];
}

function balancedEnd(text: string, start: number): number {
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (let i = start; i < text.length; i++) {
    const char = text[i];
    if (escaped) { escaped = false; continue; }
    if (char === "\\" && inString) { escaped = true; continue; }
    if (char === '"') inString = !inString;
    if (!inString && char === "{") depth++;
    if (!inString && char === "}" && --depth === 0) return i + 1;
  }
  return -1;
}

export function firstJsonObjectText(text: string): string {
  for (let i = text.indexOf("{"); i >= 0; i = text.indexOf("{", i + 1)) {
    const end = balancedEnd(text, i);
    if (end > 0) return text.slice(i, end);
  }
  throw new Error("no JSON object found in reply");
}

export function parseReplyObject(ctx: PipelineCtx, stage: string, raw: string, allowedKeys: string[], requiredKeys: string[] = allowedKeys): Record<string, unknown> {
  writeRunText(ctx, `logs/agent-reply-${stage}.txt`, raw);
  const working = stripFence(ctx, stage, raw);
  return pickReplyKeys(ctx, stage, parseReplyJson(working), allowedKeys, requiredKeys);
}

function parseReplyJson(text: string): Record<string, unknown> {
  let parsed: unknown;
  try {
    parsed = JSON.parse(firstJsonObjectText(text)) as unknown;
  } catch (error) {
    throw new Error(`invalid JSON in reply: ${error instanceof Error ? error.message : String(error)}`);
  }
  return asRecord(parsed, "reply");
}

function pickReplyKeys(ctx: PipelineCtx, stage: string, reply: Record<string, unknown>, allowedKeys: string[], requiredKeys: string[]): Record<string, unknown> {
  const extras = Object.keys(reply).filter((key) => !allowedKeys.includes(key));
  if (extras.length > 0) writeRunText(ctx, `logs/key-strip-${stage}.txt`, `${extras.join("\n")}\n${JSON.stringify(extras)}\n`);
  const missing = requiredKeys.filter((key) => !(key in reply));
  if (missing.length > 0) throw new Error(`reply missing required key: ${missing.join(", ")}`);
  return Object.fromEntries(Object.entries(reply).filter(([key]) => allowedKeys.includes(key)));
}

export interface ValidationRun {
  iteration: string;
  passed: boolean;
  iterationDirRel: string;
}

export function nextValidationIteration(ctx: PipelineCtx): string {
  const dir = runPath(ctx, "validation");
  const numbers = existsSync(dir) ? readdirSync(dir).flatMap((name) => /^iteration-(\d+)$/.exec(name)?.[1] ?? []) : [];
  const max = numbers.reduce((acc, n) => Math.max(acc, Number(n)), 0);
  return String(max + 1).padStart(2, "0");
}

function validationSteps(ctx: PipelineCtx, nn: string, iterDir: string): Array<[string, string[], string]> {
  const run = ctx.runDir;
  const ttl = runPath(ctx, "ontology/ontology.ttl");
  return [
    ["scripts/rdf/validate_shacl.py", [run, nn], `validate-shacl-${nn}`],
    ["scripts/rdf/execute_sparql.py", [run, nn], `execute-sparql-${nn}`],
    ["scripts/rdf/parse_turtle.py", [ttl, "--json", runPath(ctx, `${iterDir}/parse.json`)], `parse-turtle-${nn}`],
    ["scripts/rdf/check_sparql.py", [run, "--json", runPath(ctx, `${iterDir}/check-sparql.json`)], `check-sparql-${nn}`],
    ["scripts/check_provenance.py", [run, "--json", runPath(ctx, `${iterDir}/provenance.json`)], `check-provenance-${nn}`],
  ];
}

export async function runValidationIteration(ctx: PipelineCtx): Promise<ValidationRun> {
  const nn = nextValidationIteration(ctx);
  const iterDir = `validation/iteration-${nn}`;
  mkdirSync(runPath(ctx, iterDir), { recursive: true });
  appendEvent(ctx, "validation-start", { iteration: nn });
  for (const [script, args, log] of validationSteps(ctx, nn, iterDir)) await runPython(ctx, script, args, log);
  const collected = await runPython(ctx, "scripts/reporting/collect_validation.py", [ctx.runDir, nn], `collect-validation-${nn}`);
  const passed = collected.exitCode === 0 ? await collectFinal(ctx, nn) : false;
  appendEvent(ctx, "validation-end", { iteration: nn, passed });
  return { iteration: nn, passed, iterationDirRel: iterDir };
}

async function collectFinal(ctx: PipelineCtx, nn: string): Promise<boolean> {
  const result = await runPython(ctx, "scripts/reporting/collect_validation.py", [ctx.runDir, nn, "--final"], `collect-validation-${nn}-final`);
  return result.exitCode === 0;
}

export async function reportAll(ctx: PipelineCtx): Promise<boolean> {
  const generated = await runPython(ctx, "scripts/reporting/generate_report.py", [ctx.runDir], "generate-report");
  const fingerprinted = await runPython(ctx, "scripts/reporting/fingerprint.py", [ctx.runDir, "--model", `llama-local/${ctx.opts.model}`], "fingerprint");
  appendEvent(ctx, "report", { passed: generated.exitCode === 0 && fingerprinted.exitCode === 0 });
  return generated.exitCode === 0 && fingerprinted.exitCode === 0;
}
