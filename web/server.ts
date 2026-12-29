import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync, unlinkSync, writeFileSync } from "node:fs";
import { createServer, type IncomingMessage, type ServerResponse } from "node:http";
import { dirname, extname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { firstJsonObjectText } from "../cli/gates.js";
import { parseManifest, parseRunId, THINKING_LEVELS, type Manifest, type PipelineState, type ThinkingLevel } from "../cli/types.js";
import { readSettings, writeSettings, SETTINGS_KEYS, type Settings, type SettingsKey } from "./settings.js";
import { syncIssueStatuses, type SyncCounts } from "./issue-sync.js";
import { allocateProjectId, dateStamp, listProjects, PROJECT_ID_RE, readProject, writeProject, type Project } from "./projects.js";
import { allocateUserIssueId, ISSUE_CATEGORIES, ISSUE_SEVERITIES, ISSUE_STATUSES, listIssues, readIssue, writeIssue, type Issue, type IssueEvidence } from "./issues.js";
import { deriveIssuesForRun } from "./issue-derive.js";
import { CHANGESET_FILES, changesetFilePath, createChangeSet, listChangeSetsInRun, readChangeSet, resolveProjectIdForRun, CHANGESET_ID_RE, type ChangeSet } from "../cli/changesets.js";
import { createVersion, findVersion, listVersions, versionFilePath, type Version } from "./versions.js";
import { allocateImportId, importsDir, importTtlPath, listImports, readImport, stagedImportPath, storeImport, type ImportRecord } from "./imports.js";
import { analysisPrompt, parseFindings, readAnalysis, requestAnalysis, writeAnalysis, type AnalysisFinding, type AnalysisResult } from "./import-analysis.js";

type ViewGroup = "running" | "awaiting" | "needs-review" | "failed" | "completed";

const VIEW_GROUPS: Record<PipelineState, ViewGroup> = {
  INGESTING: "running", EXTRACTING_RULES: "running", GENERATING_CQ: "running", DEFINING_TERMS: "running",
  DESIGNING_ONTOLOGY: "running", GENERATING_SPARQL: "running", VALIDATING: "running", REPAIRING: "running",
  AUDITING_FIDELITY: "running", AWAITING_APPROVAL: "awaiting", NEEDS_REVIEW: "needs-review",
  FAILED: "failed", COMPLETED: "completed",
};
const TERMINAL: ReadonlySet<PipelineState> = new Set(["COMPLETED", "FAILED", "NEEDS_REVIEW"]);
const ATTENTION_GROUPS: ReadonlySet<ViewGroup> = new Set(["awaiting", "needs-review", "failed"]);
const ARTIFACTS: Record<string, { rel: string; contentType: string }> = {
  rules: { rel: "rules/rules.json", contentType: "application/json; charset=utf-8" },
  cqs: { rel: "cqs/cqs.json", contentType: "application/json; charset=utf-8" },
  glossary: { rel: "terminology/glossary.json", contentType: "application/json; charset=utf-8" },
  assertions: { rel: "ontology/assertions.json", contentType: "application/json; charset=utf-8" },
  ttl: { rel: "ontology/ontology.ttl", contentType: "text/plain; charset=utf-8" },
  queries: { rel: "sparql/queries.json", contentType: "application/json; charset=utf-8" },
  validation: { rel: "validation/final/validation.json", contentType: "application/json; charset=utf-8" },
  fidelity: { rel: "fidelity/fidelity.json", contentType: "application/json; charset=utf-8" },
  report: { rel: "report/report.md", contentType: "text/plain; charset=utf-8" },
  review: { rel: "review/review.json", contentType: "application/json; charset=utf-8" },
  source: { rel: "source.txt", contentType: "text/plain; charset=utf-8" },
};
const STATIC_FILES: Record<string, { file: string; type: string }> = {
  "/": { file: "studio.html", type: "text/html; charset=utf-8" },
  "/index.html": { file: "studio.html", type: "text/html; charset=utf-8" },
};
const DIST_FILES: Record<string, { file: string; type: string }> = {
  "/ui/app.js": { file: "app.js", type: "text/javascript; charset=utf-8" },
  "/ui/app.css": { file: "app.css", type: "text/css; charset=utf-8" },
};
const ALLOWED_EXTS: ReadonlySet<string> = new Set([".md", ".markdown", ".txt", ".pdf", ".docx"]);
const ROOT = join(fileURLToPath(new URL(".", import.meta.url)), "..");
const WEB_DIR = join(ROOT, "web");
const DIST_DIR = join(WEB_DIR, "dist");
const RUNS_DIR = join(ROOT, "workspace", "runs");
const UPLOADS_DIR = join(ROOT, "workspace", "uploads");
const PROJECTS_DIR = join(ROOT, "workspace", "projects");
const SETTINGS_FILE = join(ROOT, "workspace", "settings.json");
const RUN_RE = /^RUN-[A-Za-z0-9-]+$/;
const SPARQL_RE = /^[A-Za-z0-9._-]+\.rq$/;
const PROPOSAL_RE = /^PROP-\d+$/;
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const MAX_CHAT_MESSAGE = 20000;
const MAX_NAME_LENGTH = 200;
const MAX_DESCRIPTION_LENGTH = 2000;
const ISSUE_ID_RE = /^ISSUE-[A-Za-z0-9-]+$/;
const CHAT_STATES: ReadonlySet<PipelineState> = new Set(["COMPLETED", "NEEDS_REVIEW"]);
const VERSION_ID_RE = /^V-[A-Za-z0-9-]+$/;
const MAX_ANALYSIS_TTL_BYTES = 256 * 1024;
const PORT = portOf(process.env.PORT);

interface RunSummary {
  run_id: string; status: PipelineState; current_stage: string; approval_status: string;
  attempts: number; max_attempts: number; audit_attempts: number; artifact_keys: string[];
}
interface Ctx { req: IncomingMessage; res: ServerResponse; pathname: string; segments: string[] }
interface Route { matches: (c: Ctx) => boolean; run: (c: Ctx) => Promise<boolean> }

class HttpError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

let activeChild: { runId: string; child: ChildProcess } | null = null;

function portOf(raw: string | undefined): number {
  const value = Number(raw ?? "4317");
  return Number.isInteger(value) && value > 0 && value < 65536 ? value : 4317;
}

function sendJson(res: ServerResponse, status: number, value: unknown): void {
  res.writeHead(status, { "content-type": "application/json; charset=utf-8" });
  res.end(JSON.stringify(value));
}

function sendThrown(res: ServerResponse, error: unknown): void {
  const status = error instanceof HttpError ? error.status : 500;
  const message = error instanceof Error ? error.message : String(error);
  sendJson(res, status, { error: message });
}

function runDirOf(runId: string): string {
  return join(RUNS_DIR, runId);
}

function validRunId(ctx: Ctx): string {
  const runId = ctx.segments[2] ?? "";
  if (!RUN_RE.test(runId)) throw new HttpError(404, "run not found");
  return runId;
}

function segmentAt(ctx: Ctx, index: number): string {
  return ctx.segments[index] ?? "";
}

function readManifestMaybe(runId: string): Manifest | null {
  try {
    return parseManifest(JSON.parse(readFileSync(join(runDirOf(runId), "manifest.json"), "utf-8")) as unknown);
  } catch { return null; }
}

function readManifestByDir(name: string): Manifest | null {
  try {
    return parseManifest(JSON.parse(readFileSync(join(RUNS_DIR, name, "manifest.json"), "utf-8")) as unknown);
  } catch { return null; }
}

function requireManifest(runId: string): Manifest {
  const manifest = readManifestMaybe(runId);
  if (!manifest) throw new HttpError(404, "run not found");
  return manifest;
}

function listManifests(): Manifest[] {
  if (!existsSync(RUNS_DIR)) return [];
  const found = readdirSync(RUNS_DIR).map(readManifestByDir);
  return found.filter((m): m is Manifest => m !== null);
}

function summaryOf(manifest: Manifest): RunSummary {
  const retry = manifest.retry;
  return { run_id: manifest.run_id, status: manifest.status, current_stage: manifest.current_stage, approval_status: manifest.approval.status, attempts: retry.attempts, max_attempts: retry.max_attempts, audit_attempts: retry.audit_attempts, artifact_keys: Object.keys(manifest.artifacts) };
}

function attentionRank(status: PipelineState): number {
  return ATTENTION_GROUPS.has(VIEW_GROUPS[status]) ? 0 : 1;
}

function compareSummaries(a: RunSummary, b: RunSummary): number {
  return attentionRank(a.status) - attentionRank(b.status) || b.run_id.localeCompare(a.run_id);
}

function sortedSummaries(): RunSummary[] {
  return listManifests().map(summaryOf).sort(compareSummaries);
}

function isRecordValue(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseEventLine(line: string): unknown {
  try { return JSON.parse(line) as unknown; } catch { return null; }
}

function readEvents(runId: string): Record<string, unknown>[] {
  const path = join(runDirOf(runId), "logs", "events.jsonl");
  if (!existsSync(path)) return [];
  const parsed = readFileSync(path, "utf-8").split("\n").filter(Boolean).map(parseEventLine);
  return parsed.filter(isRecordValue).slice(-200);
}

function serveFile(res: ServerResponse, path: string, contentType: string): void {
  if (!existsSync(path) || !statSync(path).isFile()) throw new HttpError(404, "not found");
  res.writeHead(200, { "content-type": contentType });
  res.end(readFileSync(path));
}

function artifactEntry(key: string): { rel: string; contentType: string } {
  const entry = ARTIFACTS[key];
  if (!entry) throw new HttpError(404, "artifact not found");
  return entry;
}

function assertNoActive(): void {
  if (activeChild) throw new HttpError(409, `run ${activeChild.runId} is active`);
}

function assertResumable(manifest: Manifest): void {
  if (TERMINAL.has(manifest.status)) throw new HttpError(409, `run is terminal (${manifest.status})`);
}

function assertAwaiting(manifest: Manifest): void {
  if (manifest.status !== "AWAITING_APPROVAL") throw new HttpError(409, "run is not awaiting approval");
}

function clearActive(child: ChildProcess): void {
  if (activeChild?.child === child) activeChild = null;
}

function drainChild(child: ChildProcess): void {
  child.stdout?.on("data", () => undefined);
  child.stderr?.on("data", () => undefined);
}

function trackChild(runId: string, child: ChildProcess): void {
  activeChild = { runId, child };
  drainChild(child);
  child.once("close", () => clearActive(child));
  child.once("error", () => clearActive(child));
}

function spawnTracked(runId: string, args: string[], stdinMode: "ignore" | "pipe"): ChildProcess {
  assertNoActive();
  const child = spawn("bun", ["run", "cli/main.ts", ...withSettings(args[0] ?? "", args)], { cwd: ROOT, stdio: [stdinMode, "pipe", "pipe"] });
  trackChild(runId, child);
  return child;
}

const SETTINGS_FLAG_NAMES: Record<SettingsKey, string> = {
  baseUrl: "--base-url", model: "--model", contextWindow: "--context-window", thinking: "--thinking", timeoutMs: "--timeout-ms",
};
const COMMAND_SETTING_KEYS: Record<string, readonly SettingsKey[]> = {
  run: ["baseUrl", "model", "contextWindow", "thinking", "timeoutMs"],
  resume: ["baseUrl", "model", "contextWindow", "thinking", "timeoutMs"],
  report: ["baseUrl", "model"],
  chat: ["baseUrl", "model", "contextWindow", "thinking", "timeoutMs"],
};

function withSettings(command: string, args: string[]): string[] {
  const flags = settingsFlags(command);
  return flags.length === 0 ? args : [args[0], ...flags, ...args.slice(1)];
}

function settingsFlags(command: string): string[] {
  const settings = readSettings(SETTINGS_FILE);
  return (COMMAND_SETTING_KEYS[command] ?? []).flatMap((key) => {
    const value = safeFlag(key, settings[key]);
    return value === null ? [] : [SETTINGS_FLAG_NAMES[key], value];
  });
}

function safeFlag(key: SettingsKey, value: unknown): string | null {
  if (value === null) return null;
  if (typeof value === "number") return Number.isInteger(value) && value > 0 ? String(value) : null;
  if (typeof value !== "string" || value === "" || value.startsWith("-")) return null;
  if (key === "thinking" && !(THINKING_LEVELS as string[]).includes(value)) return null;
  return value;
}

function waitForClose(child: ChildProcess): Promise<number> {
  return new Promise((resolve) => child.once("close", (code) => resolve(code ?? 1)));
}

async function readBody(req: IncomingMessage): Promise<string> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  return Buffer.concat(chunks).toString("utf-8");
}

function assertRecord(value: unknown, message: string): Record<string, unknown> {
  if (!isRecordValue(value)) throw new HttpError(400, message);
  return value;
}

function parseJsonText(text: string): Record<string, unknown> {
  let parsed: unknown;
  try { parsed = JSON.parse(text) as unknown; } catch { throw new HttpError(400, "invalid JSON"); }
  return assertRecord(parsed, "body must be an object");
}

async function parseObjectBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const text = await readBody(req);
  return text.trim() === "" ? {} : parseJsonText(text);
}

function requiredString(body: Record<string, unknown>, key: string): string {
  const value = body[key];
  if (typeof value !== "string" || value === "") throw new HttpError(400, `${key} is required`);
  return value;
}

function thinkingOf(value: unknown): string | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== "string" || !(THINKING_LEVELS as readonly string[]).includes(value)) throw new HttpError(400, "invalid thinking");
  return value;
}

async function handleGetSettings(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, readSettings(SETTINGS_FILE));
  return true;
}

async function handleSaveSettings(ctx: Ctx): Promise<boolean> {
  const settings = mergeSettings(readSettings(SETTINGS_FILE), await parseObjectBody(ctx.req));
  writeSettings(SETTINGS_FILE, settings);
  sendJson(ctx.res, 200, settings);
  return true;
}

function mergeSettings(current: Settings, body: Record<string, unknown>): Settings {
  for (const key of Object.keys(body)) {
    if (!(SETTINGS_KEYS as readonly string[]).includes(key)) throw new HttpError(400, `unknown setting: ${key}`);
  }
  const patch: Record<string, string | number | ThinkingLevel | null> = {};
  for (const key of SETTINGS_KEYS) if (body[key] !== undefined) patch[key] = settingValueOf(key, body[key]);
  return { ...current, ...patch } as Settings;
}

function settingValueOf(key: SettingsKey, value: unknown): string | number | ThinkingLevel | null {
  if (key === "baseUrl") return urlSetting(value);
  if (key === "model") return textSetting(value, "model", 200);
  if (key === "thinking") return thinkingSetting(value);
  return intSetting(value, key);
}

function urlSetting(value: unknown): string | null {
  if (value === null) return null;
  if (typeof value !== "string" || value.length > 500 || value.startsWith("-")) throw new HttpError(400, "invalid baseUrl");
  let url: URL;
  try { url = new URL(value); } catch { throw new HttpError(400, "invalid baseUrl"); }
  if (url.protocol !== "http:" && url.protocol !== "https:") throw new HttpError(400, "baseUrl must be an http(s) URL");
  return value;
}

function textSetting(value: unknown, label: string, max: number): string | null {
  if (value === null) return null;
  if (typeof value !== "string" || value.trim() === "" || value.length > max || value.startsWith("-")) throw new HttpError(400, `invalid ${label}`);
  return value;
}

function intSetting(value: unknown, label: string): number | null {
  if (value === null) return null;
  if (typeof value !== "number" || !Number.isInteger(value) || value <= 0 || value > 2147483647) throw new HttpError(400, `invalid ${label}`);
  return value;
}

function thinkingSetting(value: unknown): ThinkingLevel | null {
  if (value === null) return null;
  if (typeof value !== "string" || !(THINKING_LEVELS as string[]).includes(value)) throw new HttpError(400, "invalid thinking");
  return value as ThinkingLevel;
}

function assertAllowedExt(filename: string): void {
  if (!ALLOWED_EXTS.has(extname(filename).toLowerCase())) throw new HttpError(400, "unsupported file type");
}

function decodeBase64(value: string): Buffer {
  const buffer = Buffer.from(value, "base64");
  if (buffer.length > MAX_UPLOAD_BYTES) throw new HttpError(413, "file exceeds 20MB limit");
  if (buffer.length === 0) throw new HttpError(400, "contentBase64 is empty");
  return buffer;
}

function sanitizedName(filename: string): string {
  const base = filename.split(/[\\/]/).pop() ?? "";
  const clean = base.replace(/[^A-Za-z0-9._-]/g, "_").replace(/^\.+/, "");
  return clean === "" ? "upload" : clean;
}

function existingRunNumbers(pattern: RegExp): number[] {
  if (!existsSync(RUNS_DIR)) return [];
  const matches = readdirSync(RUNS_DIR).map((name) => pattern.exec(name)).filter((m): m is RegExpExecArray => m !== null);
  return matches.map((m) => Number(m[1]));
}

function allocateRunId(): string {
  const date = dateStamp();
  const numbers = existingRunNumbers(new RegExp(`^RUN-${date}-(\\d+)$`));
  return parseRunId(`RUN-${date}-${String(Math.max(0, ...numbers) + 1).padStart(3, "0")}`);
}

interface UploadFile { filename: string; buffer: Buffer }

function uploadFileOf(body: Record<string, unknown>): UploadFile {
  const filename = requiredString(body, "filename");
  assertAllowedExt(filename);
  return { filename, buffer: decodeBase64(requiredString(body, "contentBase64")) };
}

function writeUpload(runId: string, file: UploadFile): string {
  const dir = join(UPLOADS_DIR, runId);
  mkdirSync(dir, { recursive: true });
  const path = join(dir, sanitizedName(file.filename));
  writeFileSync(path, file.buffer);
  return path;
}

interface PreparedRun { runId: string; absPath: string; thinking?: string }

function prepareUpload(body: Record<string, unknown>): PreparedRun {
  const thinking = thinkingOf(body.thinking);
  const runId = allocateRunId();
  return { runId, absPath: writeUpload(runId, uploadFileOf(body)), thinking };
}

function runArgs(prepared: PreparedRun): string[] {
  const base = ["run", prepared.absPath, "--run-id", prepared.runId];
  return prepared.thinking ? [...base, "--thinking", prepared.thinking] : base;
}

function startCreatedRun(prepared: PreparedRun): string {
  spawnTracked(prepared.runId, runArgs(prepared), "ignore");
  return prepared.runId;
}

function createAndStart(body: Record<string, unknown>): string {
  return startCreatedRun(prepareUpload(body));
}

function readRequiredJson(path: string): unknown {
  try { return JSON.parse(readFileSync(path, "utf-8")) as unknown; } catch { throw new HttpError(404, "review not found"); }
}

function isAskedItem(value: unknown): boolean {
  return isRecordValue(value) && Array.isArray(value.judgment_questions) && value.judgment_questions.length > 0;
}

function askedCount(runId: string): number {
  const review = assertRecord(readRequiredJson(join(runDirOf(runId), "review", "review.json")), "review must be an object");
  const items = Array.isArray(review.items) ? review.items : [];
  return items.filter(isAskedItem).length;
}

function answersOf(body: Record<string, unknown>): string[] {
  if (body.answers === undefined) return [];
  if (!Array.isArray(body.answers) || body.answers.some((a) => typeof a !== "string")) throw new HttpError(400, "answers must be strings");
  return body.answers;
}

function answersFor(body: Record<string, unknown>, asked: number): string[] {
  const raw = answersOf(body);
  return Array.from({ length: asked }, (_, i) => (raw[i] ?? "").replace(/[\r\n]+/g, " "));
}

function writeAnswers(child: ChildProcess, answers: string[]): void {
  if (!child.stdin) return;
  child.stdin.on("error", () => undefined);
  child.stdin.write(answers.map((a) => `${a}\n`).join(""));
}

function startApprove(runId: string, body: Record<string, unknown>): ChildProcess {
  const answers = answersFor(body, askedCount(runId));
  const child = spawnTracked(runId, ["resume", runId], "pipe");
  writeAnswers(child, answers);
  return child;
}

function runReport(runId: string): Promise<number> {
  return waitForClose(spawnTracked(runId, ["report", runId], "ignore"));
}

function sendReportResult(res: ServerResponse, runId: string, exitCode: number): void {
  if (exitCode === 0) sendJson(res, 200, { runId, exitCode });
  else sendJson(res, 500, { error: `report failed with exit code ${exitCode}`, runId, exitCode });
}

interface CliOutput { exitCode: number; stdout: string; stderr: string }

function chatMessagesPath(runId: string): string {
  return join(runDirOf(runId), "chat", "messages.jsonl");
}

function chatProposalsDir(runId: string): string {
  return join(runDirOf(runId), "chat", "proposals");
}

function parseJsonLine(line: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(line);
    return isRecordValue(parsed) ? parsed : null;
  } catch { return null; }
}

function readJsonlFile(path: string): Record<string, unknown>[] {
  if (!existsSync(path)) return [];
  return readFileSync(path, "utf-8").split("\n").filter(Boolean).map(parseJsonLine).filter((r): r is Record<string, unknown> => r !== null);
}

function proposalNumber(proposal: Record<string, unknown>): number {
  return Number(String(proposal.proposal_id ?? "").replace(/^PROP-/, ""));
}

function readProposals(runId: string): Record<string, unknown>[] {
  const dir = chatProposalsDir(runId);
  if (!existsSync(dir)) return [];
  const names = readdirSync(dir).filter((name) => /^PROP-\d+\.json$/.test(name));
  return names.map((name) => parseJsonLine(readFileSync(join(dir, name), "utf-8"))).filter((r): r is Record<string, unknown> => r !== null)
    .sort((a, b) => proposalNumber(a) - proposalNumber(b));
}

function proposalIdOf(ctx: Ctx): string {
  const pid = segmentAt(ctx, 5);
  if (!PROPOSAL_RE.test(pid)) throw new HttpError(404, "proposal not found");
  return pid;
}

function requireProposal(runId: string, pid: string): void {
  if (!existsSync(join(chatProposalsDir(runId), `${pid}.json`))) throw new HttpError(404, "proposal not found");
}

function assertChatAllowed(manifest: Manifest): void {
  if (!CHAT_STATES.has(manifest.status)) throw new HttpError(409, `chat requires a COMPLETED or NEEDS_REVIEW run (current: ${manifest.status})`);
}

function chatMessageOf(body: Record<string, unknown>): string {
  const message = typeof body.message === "string" ? body.message : "";
  if (message.trim() === "") throw new HttpError(400, "message is required");
  if (message.length > MAX_CHAT_MESSAGE) throw new HttpError(400, `message exceeds ${MAX_CHAT_MESSAGE} characters`);
  return message;
}

function captureOutput(child: ChildProcess): Promise<CliOutput> {
  return new Promise((resolve, reject) => {
    const out: string[] = [];
    const err: string[] = [];
    child.stdout?.on("data", (chunk: Buffer) => out.push(chunk.toString()));
    child.stderr?.on("data", (chunk: Buffer) => err.push(chunk.toString()));
    child.on("error", reject);
    child.on("close", (code) => resolve({ exitCode: code ?? 1, stdout: out.join(""), stderr: err.join("") }));
  });
}

function runChatCli(runId: string, args: string[], stdinText: string): Promise<CliOutput> {
  const child = spawnTracked(runId, args, "pipe");
  child.stdin?.on("error", () => undefined);
  child.stdin?.end(stdinText);
  return captureOutput(child);
}

function stderrTail(text: string): string {
  return text.trim().split("\n").slice(-5).join("\n");
}

function cliResultJson(stdout: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(firstJsonObjectText(stdout));
    return isRecordValue(parsed) ? parsed : null;
  } catch { return null; }
}

function sendCliResult(res: ServerResponse, output: CliOutput): void {
  const result = cliResultJson(output.stdout);
  if (output.exitCode === 0) sendJson(res, 200, result ?? {});
  else sendJson(res, 502, { error: stderrTail(output.stderr) || `cli exited with code ${output.exitCode}`, result });
}

function appendChatLine(runId: string, entry: Record<string, unknown>): void {
  const path = chatMessagesPath(runId);
  mkdirSync(dirname(path), { recursive: true });
  appendFileSync(path, `${JSON.stringify({ ts: new Date().toISOString(), ...entry })}\n`);
}

function rejectProposalFile(runId: string, pid: string): void {
  const path = join(chatProposalsDir(runId), `${pid}.json`);
  const proposal = JSON.parse(readFileSync(path, "utf-8")) as Record<string, unknown>;
  writeFileSync(path, `${JSON.stringify({ ...proposal, status: "rejected" }, null, 2)}\n`);
  appendChatLine(runId, { role: "system", kind: "apply", proposal_id: pid, result: "rejected" });
}

async function handleHealth(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, { ok: true, activeRunId: activeChild?.runId ?? null });
  return true;
}

async function handleListRuns(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, sortedSummaries());
  return true;
}

async function handleCreateRun(ctx: Ctx): Promise<boolean> {
  assertNoActive();
  const runId = createAndStart(await parseObjectBody(ctx.req));
  sendJson(ctx.res, 201, { runId });
  return true;
}

async function handleRunDetail(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  const manifest = requireManifest(runId);
  sendJson(ctx.res, 200, { manifest, events: readEvents(runId), active: activeChild?.runId === runId, counts: countsOfRun(runId), project_id: resolveProjectIdForRun(ROOT, runId) });
  return true;
}

async function handleArtifact(ctx: Ctx): Promise<boolean> {
  const entry = artifactEntry(segmentAt(ctx, 4));
  serveFile(ctx.res, join(runDirOf(validRunId(ctx)), entry.rel), entry.contentType);
  return true;
}

async function handleSparql(ctx: Ctx): Promise<boolean> {
  const name = segmentAt(ctx, 4);
  if (!SPARQL_RE.test(name)) throw new HttpError(404, "sparql file not found");
  serveFile(ctx.res, join(runDirOf(validRunId(ctx)), "sparql", name), "text/plain; charset=utf-8");
  return true;
}

async function handleResume(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  assertResumable(requireManifest(runId));
  spawnTracked(runId, ["resume", runId], "ignore");
  sendJson(ctx.res, 202, { runId });
  return true;
}

async function handleApprove(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  assertAwaiting(requireManifest(runId));
  startApprove(runId, await parseObjectBody(ctx.req));
  sendJson(ctx.res, 202, { runId });
  return true;
}

async function handleReport(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  requireManifest(runId);
  sendReportResult(ctx.res, runId, await runReport(runId));
  return true;
}

async function handleChatGet(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  requireManifest(runId);
  sendJson(ctx.res, 200, { messages: readJsonlFile(chatMessagesPath(runId)), proposals: readProposals(runId) });
  return true;
}

async function handleChatPost(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  const message = chatMessageOf(await parseObjectBody(ctx.req));
  assertNoActive();
  assertChatAllowed(requireManifest(runId));
  sendCliResult(ctx.res, await runChatCli(runId, ["chat", runId], message));
  return true;
}

async function handleProposalApply(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  const pid = proposalIdOf(ctx);
  requireProposal(runId, pid);
  assertNoActive();
  assertChatAllowed(requireManifest(runId));
  const proposal = readProposalRecord(runId, pid);
  if (proposal === null || proposal.status !== "pending") throw new HttpError(409, `proposal is not pending (${proposal?.status ?? "unknown"})`);
  const output = await runChatCli(runId, ["apply-revision", runId, pid], "");
  if (output.exitCode === 0) syncRunProject(runId);
  sendCliResult(ctx.res, output);
  return true;
}

async function handleProposalReject(ctx: Ctx): Promise<boolean> {
  const runId = validRunId(ctx);
  const pid = proposalIdOf(ctx);
  requireManifest(runId);
  requireProposal(runId, pid);
  const proposal = readProposalRecord(runId, pid);
  if (proposal === null || proposal.status !== "pending") throw new HttpError(409, `proposal is not pending (${proposal?.status ?? "unknown"})`);
  rejectProposalFile(runId, pid);
  createChangeSet(runDirOf(runId), {
    projectId: resolveProjectIdForRun(ROOT, runId),
    runId,
    proposalId: pid,
    title: proposal.summary ?? pid,
    description: proposal.instruction ?? "",
    status: "rejected",
    validation: { iteration: null, passed: null },
    affected: typeof proposal.target === "string" ? [proposal.target] : [],
  });
  sendJson(ctx.res, 200, { proposal_id: pid, status: "rejected" });
  return true;
}

interface ProposalRecord { status: string; summary?: string; instruction?: string; target?: string }

function readProposalRecord(runId: string, pid: string): ProposalRecord | null {
  try {
    return JSON.parse(readFileSync(join(runDirOf(runId), "chat", "proposals", `${pid}.json`), "utf-8")) as ProposalRecord;
  } catch {
    return null;
  }
}

function iterationOrNull(value: unknown): number | null {
  if (typeof value === "number") return value;
  if (typeof value !== "string" || !/^\d+$/.test(value)) return null;
  return Number(value);
}

function findProjectIdOfRun(runId: string): string {
  const match = listProjects(PROJECTS_DIR).find((project) => project.run_ids.includes(runId));
  return match?.project_id ?? "";
}

function projectNameOfRun(runId: string): string {
  const projectId = findProjectIdOfRun(runId);
  if (projectId === "") return "";
  return readProject(PROJECTS_DIR, projectId)?.name ?? "";
}

function allRunDirs(): string[] {
  if (!existsSync(RUNS_DIR)) return [];
  return readdirSync(RUNS_DIR).map((name) => join(RUNS_DIR, name));
}

function findChangeSetRun(changeSetId: string): { runDir: string; changeSet: ChangeSet; projectName: string } | null {
  for (const runDir of allRunDirs()) {
    const changeSet = readChangeSet(runDir, changeSetId);
    if (changeSet !== null) return { runDir, changeSet, projectName: projectNameOfRun(changeSet.run_id) };
  }
  return null;
}

function changesetIdOf(ctx: Ctx): string {
  const changeSetId = ctx.segments[2] ?? "";
  if (!CHANGESET_ID_RE.test(changeSetId)) throw new HttpError(404, "changeset not found");
  return changeSetId;
}

async function handleListChangeSets(ctx: Ctx): Promise<boolean> {
  const all = allRunDirs().flatMap((runDir) => listChangeSetsInRun(runDir).map((changeSet) => ({ changeSet, projectName: projectNameOfRun(changeSet.run_id) })));
  sendJson(ctx.res, 200, all.sort((a, b) => b.changeSet.created_at.localeCompare(a.changeSet.created_at)));
  return true;
}

async function handleGetChangeSet(ctx: Ctx): Promise<boolean> {
  const found = findChangeSetRun(changesetIdOf(ctx));
  if (found === null) throw new HttpError(404, "changeset not found");
  sendJson(ctx.res, 200, { ...found, families: Object.keys(CHANGESET_FILES) });
  return true;
}

async function handleChangeSetFile(ctx: Ctx): Promise<boolean> {
  const found = findChangeSetRun(changesetIdOf(ctx));
  if (found === null) throw new HttpError(404, "changeset not found");
  const family = ctx.segments[4] ?? "";
  const side = ctx.segments[5] === "before" ? "before" : ctx.segments[5] === "after" ? "after" : "";
  if (side === "") throw new HttpError(404, "side must be before or after");
  const path = changesetFilePath(found.runDir, found.changeSet.change_set_id, side, family);
  if (path === null) throw new HttpError(404, "file not found");
  serveFile(ctx.res, path, "text/plain; charset=utf-8");
  return true;
}

async function handleLinkChangeSetIssues(ctx: Ctx): Promise<boolean> {
  const found = findChangeSetRun(changesetIdOf(ctx));
  if (found === null) throw new HttpError(404, "changeset not found");
  const body = await parseObjectBody(ctx.req);
  const ids = body.issue_ids;
  if (!Array.isArray(ids) || ids.some((id) => typeof id !== "string")) throw new HttpError(400, "issue_ids must be a string array");
  for (const id of ids as string[]) {
    if (!ISSUE_ID_RE.test(id) || readIssue(PROJECTS_DIR, found.changeSet.project_id, id) === null) throw new HttpError(400, `unknown issue: ${id}`);
  }
  const updated = { ...found.changeSet, issue_ids: [...new Set(ids as string[])] };
  writeChangeSetFile(found.runDir, updated);
  if (found.changeSet.project_id !== "") syncProjectIssues(found.changeSet.project_id);
  sendJson(ctx.res, 200, updated);
  return true;
}

function writeChangeSetFile(runDir: string, changeSet: ChangeSet): void {
  mkdirSync(join(runDir, "chat", "changesets"), { recursive: true });
  writeFileSync(join(runDir, "chat", "changesets", `${changeSet.change_set_id}.json`), `${JSON.stringify(changeSet, null, 2)}\n`);
}

function versionIdOf(ctx: Ctx): string {
  const versionId = ctx.segments[2] ?? "";
  if (!VERSION_ID_RE.test(versionId)) throw new HttpError(404, "version not found");
  return versionId;
}

function readValidationOf(runId: string): { iteration: number | null; passed: boolean | null } {
  const data = readRunJsonFile(runId, "validation/final/validation.json");
  const iteration = data !== null && typeof data === "object" ? (data as { iteration?: unknown }).iteration : null;
  return { iteration: iterationOrNull(iteration), passed: passedOf(data) };
}

async function handleListProjectVersions(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, listVersions(PROJECTS_DIR, projectIdOf(ctx)));
  return true;
}

async function handleListAllVersions(ctx: Ctx): Promise<boolean> {
  const all = listProjects(PROJECTS_DIR).flatMap((project) => listVersions(PROJECTS_DIR, project.project_id).map((version) => ({ version, projectName: project.name })));
  sendJson(ctx.res, 200, all);
  return true;
}

async function handleCreateVersion(ctx: Ctx): Promise<boolean> {
  const project = requireProject(projectIdOf(ctx));
  const body = await parseObjectBody(ctx.req);
  const note = boundedText(body, "note", 500, false);
  const source = body.from_version_id === undefined ? null : requireSourceVersion(project, String(body.from_version_id));
  const runId = source === null ? requiredRunInProject(project, body) : source.version.run_id;
  const validation = source === null ? requireValidationPassed(runId) : source.version.validation;
  const version = createVersion(PROJECTS_DIR, runDirOf(runId), {
    projectId: project.project_id,
    runId,
    createdFrom: source === null ? "run" : "version",
    sourceVersionId: source?.version.version_id ?? null,
    note,
    validation,
  });
  sendJson(ctx.res, 201, version);
  return true;
}

function requireSourceVersion(project: Project, versionId: string): { projectId: string; version: Version } {
  const found = findVersion(PROJECTS_DIR, versionId);
  if (found === null || found.projectId !== project.project_id) throw new HttpError(404, "source version not found");
  return found;
}

function requiredRunInProject(project: Project, body: Record<string, unknown>): string {
  const runId = requiredString(body, "run_id");
  if (!project.run_ids.includes(runId)) throw new HttpError(400, "run does not belong to project");
  return runId;
}

function requireValidationPassed(runId: string): { iteration: number | null; passed: boolean | null } {
  const validation = readValidationOf(runId);
  if (validation.passed !== true) throw new HttpError(409, `validation is not passed for ${runId}`);
  return validation;
}

async function handleGetVersion(ctx: Ctx): Promise<boolean> {
  const found = findVersion(PROJECTS_DIR, versionIdOf(ctx));
  if (found === null) throw new HttpError(404, "version not found");
  sendJson(ctx.res, 200, { ...found, projectName: requireProject(found.projectId).name });
  return true;
}

async function handleVersionFile(ctx: Ctx): Promise<boolean> {
  const found = findVersion(PROJECTS_DIR, versionIdOf(ctx));
  if (found === null) throw new HttpError(404, "version not found");
  const path = versionFilePath(PROJECTS_DIR, found.projectId, found.version.version_id, ctx.segments[4] ?? "");
  if (path === null) throw new HttpError(404, "file not found");
  serveFile(ctx.res, path, "text/plain; charset=utf-8");
  return true;
}

const IMPORT_ID_RE = /^IMP-\d+$/;

function runPythonSync(scriptArgs: string[]): { exitCode: number; stdout: string; stderr: string } {
  const result = spawnSync("uv", ["run", "python", ...scriptArgs], { cwd: ROOT, encoding: "utf-8" });
  return { exitCode: result.status ?? 1, stdout: result.stdout ?? "", stderr: result.stderr ?? "" };
}

function importIdOf(ctx: Ctx): string {
  const importId = ctx.segments[4] ?? "";
  if (!IMPORT_ID_RE.test(importId)) throw new HttpError(404, "import not found");
  return importId;
}

async function handleListImports(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, listImports(PROJECTS_DIR, projectIdOf(ctx)));
  return true;
}

async function handleCreateImport(ctx: Ctx): Promise<boolean> {
  const project = requireProject(projectIdOf(ctx));
  const body = await parseObjectBody(ctx.req);
  const filename = requiredString(body, "filename");
  if (!filename.toLowerCase().endsWith(".ttl")) throw new HttpError(400, "only .ttl files are accepted");
  const ttlText = decodeBase64(requiredString(body, "contentBase64")).toString("utf-8");
  const note = boundedText(body, "note", 500, false);
  const importId = allocateImportId(PROJECTS_DIR, project.project_id);
  const staged = stagedImportPath(PROJECTS_DIR, project.project_id, importId);
  mkdirSync(importsDir(PROJECTS_DIR, project.project_id), { recursive: true });
  writeFileSync(staged, ttlText);
  const parsed = runPythonSync(["scripts/rdf/parse_turtle.py", staged]);
  if (parsed.exitCode !== 0) {
    unlinkSync(staged);
    throw new HttpError(400, `TTL parse failed: ${stderrTail(parsed.stderr)}`);
  }
  try {
    storeImport(PROJECTS_DIR, project.project_id, importId, ttlText, filename, note);
  } finally {
    unlinkSync(staged);
  }
  sendJson(ctx.res, 201, { import_id: importId });
  return true;
}

function requireImportRun(ctx: Ctx, runId: string): { project: Project; record: ImportRecord; currentTtl: string } {
  const project = requireProject(projectIdOf(ctx));
  const record = readImport(PROJECTS_DIR, project.project_id, importIdOf(ctx));
  if (record === null) throw new HttpError(404, "import not found");
  if (!RUN_RE.test(runId) || !project.run_ids.includes(runId)) throw new HttpError(400, "run_id must belong to the project");
  const currentTtl = join(runDirOf(runId), "ontology", "ontology.ttl");
  if (!existsSync(currentTtl)) throw new HttpError(404, `run ${runId} has no ontology.ttl`);
  return { project, record, currentTtl };
}

function structuralDiff(projectId: string, record: ImportRecord, currentTtl: string): unknown {
  const result = runPythonSync(["scripts/rdf/compare_ontologies.py", currentTtl, importTtlPath(PROJECTS_DIR, projectId, record.import_id)]);
  if (result.exitCode !== 0) throw new HttpError(502, stderrTail(result.stderr));
  return JSON.parse(result.stdout) as unknown;
}

async function handleImportDiff(ctx: Ctx): Promise<boolean> {
  const runId = new URL(ctx.req.url ?? "/", "http://localhost").searchParams.get("run_id") ?? "";
  const { project, record, currentTtl } = requireImportRun(ctx, runId);
  sendJson(ctx.res, 200, { import: record, run_id: runId, diff: structuralDiff(project.project_id, record, currentTtl) });
  return true;
}

async function handleImportAnalysis(ctx: Ctx): Promise<boolean> {
  const project = requireProject(projectIdOf(ctx));
  const record = readImport(PROJECTS_DIR, project.project_id, importIdOf(ctx));
  if (record === null) throw new HttpError(404, "import not found");
  sendJson(ctx.res, 200, { analysis: readAnalysis(PROJECTS_DIR, project.project_id, record.import_id) });
  return true;
}

async function handleImportAnalyze(ctx: Ctx): Promise<boolean> {
  const body = await parseObjectBody(ctx.req);
  const runId = requiredString(body, "run_id");
  const { project, record, currentTtl } = requireImportRun(ctx, runId);
  sendJson(ctx.res, 200, { analysis: await analyzeOrFail(project.project_id, record, runId, currentTtl) });
  return true;
}

async function analyzeOrFail(projectId: string, record: ImportRecord, runId: string, currentTtl: string): Promise<AnalysisResult> {
  try {
    return await runSemanticAnalysis(projectId, record, runId, currentTtl);
  } catch (error) {
    if (error instanceof HttpError) throw error;
    throw new HttpError(502, `analysis failed: ${error instanceof Error ? error.message : String(error)}`);
  }
}

async function runSemanticAnalysis(projectId: string, record: ImportRecord, runId: string, currentTtl: string): Promise<AnalysisResult> {
  const importedTtl = importTtlPath(PROJECTS_DIR, projectId, record.import_id);
  const packet = analysisPacket(projectId, record, runId, currentTtl, importedTtl);
  const { model, text } = await requestAnalysis(readSettings(SETTINGS_FILE), analysisPrompt(ROOT, packet));
  return saveAnalysis(projectId, record.import_id, runId, model, text);
}

function analysisPacket(projectId: string, record: ImportRecord, runId: string, currentTtl: string, importedTtl: string): Record<string, unknown> {
  return {
    import_id: record.import_id,
    run_id: runId,
    structural_diff: structuralDiff(projectId, record, currentTtl),
    current_ttl: readTtlWithinCap(currentTtl, "current_ttl"),
    imported_ttl: readTtlWithinCap(importedTtl, "imported_ttl"),
  };
}

function readTtlWithinCap(path: string, label: string): string {
  const text = readFileSync(path, "utf-8");
  if (Buffer.byteLength(text, "utf-8") > MAX_ANALYSIS_TTL_BYTES) throw new HttpError(413, `${label} exceeds ${MAX_ANALYSIS_TTL_BYTES} bytes for analysis`);
  return text;
}

function saveAnalysis(projectId: string, importId: string, runId: string, model: string, text: string): AnalysisResult {
  let findings: AnalysisFinding[];
  try { findings = parseFindings(text); } catch { throw new HttpError(502, "AI analysis reply could not be parsed"); }
  const result: AnalysisResult = { created_at: new Date().toISOString(), run_id: runId, model, findings };
  writeAnalysis(PROJECTS_DIR, projectId, importId, result);
  return result;
}

async function handleImportIssue(ctx: Ctx): Promise<boolean> {
  const project = requireProject(projectIdOf(ctx));
  const importId = importIdOf(ctx);
  const record = readImport(PROJECTS_DIR, project.project_id, importId);
  if (record === null) throw new HttpError(404, "import not found");
  const body = await parseObjectBody(ctx.req);
  const uri = boundedText(body, "uri", 500, true);
  const direction = body.direction === "removed" ? "removed" : "added";
  const issue = createExternalIssue(project.project_id, record.import_id, uri, direction, record.filename);
  writeIssue(PROJECTS_DIR, issue);
  sendJson(ctx.res, 201, { issue_id: issue.issue_id });
  return true;
}

function createExternalIssue(projectId: string, importId: string, uri: string, direction: string, filename: string): Issue {
  const issueId = allocateUserIssueId(PROJECTS_DIR, projectId);
  const now = new Date().toISOString();
  const localName = uri.split(/[/#]/).pop() ?? uri;
  const meaning = direction === "added" ? "外部モデルにのみ存在します（追加候補）" : "現行モデルにのみ存在します（外部モデルで欠落）";
  return {
    issue_id: issueId,
    project_id: projectId,
    category: "EXTERNAL_FINDING",
    severity: "medium",
    status: "OPEN",
    title: `外部TTL: ${localName}`,
    description: `${filename} との構造差分で発見。${meaning}\nURI: ${uri}`,
    source: { kind: "IMPORT", ref_id: importId, run_id: null },
    evidence: [],
    affected: [{ kind: "EXTERNAL_IMPORT", id: importId }],
    created_at: now,
    updated_at: now,
    history: [{ ts: now, status: "OPEN", by: "user" }],
  };
}

interface ArtifactCounts {
  rules: number | null; cqs: number | null; glossary: number | null; axioms: number | null;
  validation_passed: boolean | null; fidelity_passed: boolean | null;
}
interface ProjectSummary { project: Project; runs: RunSummary[]; counts: ArtifactCounts | null }

function readRunJsonFile(runId: string, rel: string): unknown {
  try { return JSON.parse(readFileSync(join(runDirOf(runId), rel), "utf-8")) as unknown; } catch { return undefined; }
}

function countOf(data: unknown): number | null {
  return Array.isArray(data) ? data.length : null;
}

function passedOf(data: unknown): boolean | null {
  const passed = data !== null && typeof data === "object" ? (data as { passed?: unknown }).passed : undefined;
  return typeof passed === "boolean" ? passed : null;
}

function countsOfRun(runId: string): ArtifactCounts | null {
  const rules = countOf(readRunJsonFile(runId, "rules/rules.json"));
  if (rules === null) return null;
  return {
    rules,
    cqs: countOf(readRunJsonFile(runId, "cqs/cqs.json")),
    glossary: countOf(readRunJsonFile(runId, "terminology/glossary.json")),
    axioms: countOf(readRunJsonFile(runId, "ontology/assertions.json")),
    validation_passed: passedOf(readRunJsonFile(runId, "validation/final/validation.json")),
    fidelity_passed: passedOf(readRunJsonFile(runId, "fidelity/fidelity.json")),
  };
}

function summariesOfRuns(project: Project): RunSummary[] {
  return project.run_ids.flatMap((runId) => {
    const manifest = readManifestMaybe(runId);
    return manifest === null ? [] : [summaryOf(manifest)];
  });
}

function projectSummary(project: Project): ProjectSummary {
  const latest = project.run_ids.at(-1);
  return { project, runs: summariesOfRuns(project), counts: latest === undefined ? null : countsOfRun(latest) };
}

function projectIdOf(ctx: Ctx): string {
  const projectId = ctx.segments[2] ?? "";
  if (!PROJECT_ID_RE.test(projectId)) throw new HttpError(404, "project not found");
  return projectId;
}

function requireProject(projectId: string): Project {
  const project = readProject(PROJECTS_DIR, projectId);
  if (!project) throw new HttpError(404, "project not found");
  return project;
}

function writeNewProject(name: string, description: string, documents: string[], runId: string): Project {
  const project = { project_id: allocateProjectId(PROJECTS_DIR), name, description, documents, run_ids: [runId], created_at: new Date().toISOString() };
  writeProject(PROJECTS_DIR, project);
  return project;
}

async function handleListProjects(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, listProjects(PROJECTS_DIR).map(projectSummary));
  return true;
}

async function handleGetProject(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, projectSummary(requireProject(projectIdOf(ctx))));
  return true;
}

async function handleCreateProject(ctx: Ctx): Promise<boolean> {
  assertNoActive();
  const body = await parseObjectBody(ctx.req);
  const name = boundedName(body);
  const thinking = thinkingOf(body.thinking);
  const description = boundedDescription(body);
  const upload = uploadFileOf(body);
  const runId = allocateRunId();
  const absPath = writeUpload(runId, upload);
  const project = writeNewProject(name, description, [upload.filename], runId);
  spawnTracked(runId, runArgs({ runId, absPath, thinking }), "ignore");
  sendJson(ctx.res, 201, { projectId: project.project_id, runId });
  return true;
}

function boundedName(body: Record<string, unknown>): string {
  const name = requiredString(body, "name");
  if (name.length > MAX_NAME_LENGTH) throw new HttpError(400, `name exceeds ${MAX_NAME_LENGTH} characters`);
  return name;
}

function boundedDescription(body: Record<string, unknown>): string {
  const description = typeof body.description === "string" ? body.description : "";
  if (description.length > MAX_DESCRIPTION_LENGTH) throw new HttpError(400, `description exceeds ${MAX_DESCRIPTION_LENGTH} characters`);
  return description;
}

interface IssueEvidenceView extends IssueEvidence {
  matched: boolean; context_before: string; context_after: string;
}

function readSourceText(runId: string): string {
  const upload = rawUploadText(runId);
  if (upload !== null) return upload;
  try {
    return readFileSync(join(runDirOf(runId), "source.txt"), "utf-8");
  } catch {
    return "";
  }
}

function rawUploadText(runId: string): string | null {
  const dir = join(UPLOADS_DIR, runId);
  if (!existsSync(dir)) return null;
  const name = readdirSync(dir).find((file) => /\.(md|markdown|txt)$/i.test(file));
  if (name === undefined) return null;
  try {
    return readFileSync(join(dir, name), "utf-8");
  } catch {
    return null;
  }
}

function enrichEvidence(issue: Issue): { issue: Issue; evidence: IssueEvidenceView[] } {
  const evidence = issue.evidence.map((entry) => {
    const text = readSourceText(entry.run_id);
    const index = text.indexOf(entry.citation);
    if (index < 0) return { ...entry, matched: false, context_before: "", context_after: "" };
    return {
      ...entry,
      matched: true,
      context_before: text.slice(Math.max(0, index - 120), index),
      context_after: text.slice(index + entry.citation.length, index + entry.citation.length + 120),
    };
  });
  return { issue, evidence };
}

function issueIdOf(ctx: Ctx): string {
  const issueId = ctx.segments[4] ?? "";
  if (!ISSUE_ID_RE.test(issueId)) throw new HttpError(404, "issue not found");
  return issueId;
}

function requireIssue(projectId: string, issueId: string): Issue {
  const issue = readIssue(PROJECTS_DIR, projectId, issueId);
  if (!issue) throw new HttpError(404, "issue not found");
  return issue;
}

function enumOf<T extends string>(body: Record<string, unknown>, key: string, allowed: readonly T[]): T {
  const value = allowed.find((item) => item === body[key]);
  if (value === undefined) throw new HttpError(400, `invalid ${key}`);
  return value;
}

function boundedText(body: Record<string, unknown>, key: string, max: number, required: boolean): string {
  const value = typeof body[key] === "string" ? (body[key] as string) : "";
  if (value.length > max) throw new HttpError(400, `${key} exceeds ${max} characters`);
  if (required && value.trim() === "") throw new HttpError(400, `${key} is required`);
  return value;
}

function newManualIssue(project: Project, body: Record<string, unknown>): Issue {
  const issueId = allocateUserIssueId(PROJECTS_DIR, project.project_id);
  const now = new Date().toISOString();
  const citation = boundedText(body, "citation", 1000, false);
  const requested = typeof body.run_id === "string" ? body.run_id : "";
  const runId = project.run_ids.includes(requested) ? requested : project.run_ids.at(-1) ?? null;
  const documentName = project.documents.length === 1 ? project.documents[0] ?? "" : "";
  return {
    issue_id: issueId,
    project_id: project.project_id,
    category: enumOf(body, "category", ISSUE_CATEGORIES),
    severity: body.severity === undefined ? "medium" : enumOf(body, "severity", ISSUE_SEVERITIES),
    status: "OPEN",
    title: boundedText(body, "title", 200, true),
    description: boundedText(body, "description", 4000, false),
    source: { kind: "USER", ref_id: issueId, run_id: runId },
    evidence: citation === "" || runId === null ? [] : [{ run_id: runId, document: documentName, citation }],
    affected: [],
    created_at: now,
    updated_at: now,
    history: [{ ts: now, status: "OPEN", by: "user" }],
  };
}

async function handleListProjectIssues(ctx: Ctx): Promise<boolean> {
  sendJson(ctx.res, 200, listIssues(PROJECTS_DIR, projectIdOf(ctx)));
  return true;
}

async function handleListAllIssues(ctx: Ctx): Promise<boolean> {
  const all = listProjects(PROJECTS_DIR).flatMap((project) => listIssues(PROJECTS_DIR, project.project_id));
  sendJson(ctx.res, 200, all.sort((a, b) => b.updated_at.localeCompare(a.updated_at)));
  return true;
}

async function handleDeriveIssues(ctx: Ctx): Promise<boolean> {
  const project = requireProject(projectIdOf(ctx));
  const documentName = project.documents.length === 1 ? project.documents[0] ?? "" : "";
  const result = { created: 0, updated: 0, skipped: 0, pruned: 0 };
  for (const runId of project.run_ids) {
    const part = deriveIssuesForRun(PROJECTS_DIR, project.project_id, runDirOf(runId), runId, documentName);
    result.created += part.created;
    result.updated += part.updated;
    result.skipped += part.skipped;
    result.pruned += part.pruned;
  }
  sendJson(ctx.res, 200, { ...result, transitions: syncProjectIssues(project.project_id) });
  return true;
}

function syncProjectIssues(projectId: string): SyncCounts {
  const project = readProject(PROJECTS_DIR, projectId);
  if (project === null) return { applied: 0, verified: 0 };
  return syncIssueStatuses(PROJECTS_DIR, projectId, project.run_ids.map(runDirOf));
}

function syncRunProject(runId: string): void {
  const projectId = resolveProjectIdForRun(ROOT, runId);
  if (projectId !== "") syncProjectIssues(projectId);
}

async function handleCreateIssue(ctx: Ctx): Promise<boolean> {
  const project = requireProject(projectIdOf(ctx));
  const issue = newManualIssue(project, await parseObjectBody(ctx.req));
  writeIssue(PROJECTS_DIR, issue);
  sendJson(ctx.res, 201, { issue_id: issue.issue_id });
  return true;
}

async function handleGetIssue(ctx: Ctx): Promise<boolean> {
  const issue = requireIssue(projectIdOf(ctx), issueIdOf(ctx));
  sendJson(ctx.res, 200, enrichEvidence(issue));
  return true;
}

async function handleIssueStatus(ctx: Ctx): Promise<boolean> {
  const projectId = projectIdOf(ctx);
  const issue = requireIssue(projectId, issueIdOf(ctx));
  const status = enumOf(await parseObjectBody(ctx.req), "status", ISSUE_STATUSES);
  if (status === issue.status) throw new HttpError(400, "issue is already in that status");
  const now = new Date().toISOString();
  writeIssue(PROJECTS_DIR, { ...issue, status, updated_at: now, history: [...issue.history, { ts: now, status, by: "user" }] });
  sendJson(ctx.res, 200, { issue_id: issue.issue_id, status });
  return true;
}

async function handleStatic(ctx: Ctx): Promise<boolean> {
  const found = staticEntryOf(ctx.pathname);
  if (!found) return false;
  serveFile(ctx.res, join(found.dir, found.entry.file), found.entry.type);
  return true;
}

function staticEntryOf(pathname: string): { dir: string; entry: { file: string; type: string } } | null {
  const web = STATIC_FILES[pathname];
  if (web) return { dir: WEB_DIR, entry: web };
  const dist = DIST_FILES[pathname];
  return dist ? { dir: DIST_DIR, entry: dist } : null;
}

function routeMatches(ctx: Ctx, method: string, pattern: readonly string[]): boolean {
  return ctx.req.method === method && ctx.segments.length === pattern.length && pattern.every((seg, i) => seg === "" || seg === ctx.segments[i]);
}

const ROUTES: Route[] = [
  { matches: (c) => c.req.method === "GET" && staticEntryOf(c.pathname) !== null, run: handleStatic },
  { matches: (c) => routeMatches(c, "GET", ["api", "health"]), run: handleHealth },
  { matches: (c) => routeMatches(c, "GET", ["api", "settings"]), run: handleGetSettings },
  { matches: (c) => routeMatches(c, "POST", ["api", "settings"]), run: handleSaveSettings },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects"]), run: handleListProjects },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects"]), run: handleCreateProject },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", ""]), run: handleGetProject },
  { matches: (c) => routeMatches(c, "GET", ["api", "issues"]), run: handleListAllIssues },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", "", "issues"]), run: handleListProjectIssues },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "issues", "derive"]), run: handleDeriveIssues },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "issues"]), run: handleCreateIssue },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", "", "issues", ""]), run: handleGetIssue },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "issues", "", "status"]), run: handleIssueStatus },
  { matches: (c) => routeMatches(c, "GET", ["api", "changesets"]), run: handleListChangeSets },
  { matches: (c) => routeMatches(c, "GET", ["api", "changesets", "", "files", "", ""]), run: handleChangeSetFile },
  { matches: (c) => routeMatches(c, "GET", ["api", "changesets", ""]), run: handleGetChangeSet },
  { matches: (c) => routeMatches(c, "POST", ["api", "changesets", "", "issues"]), run: handleLinkChangeSetIssues },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", "", "versions"]), run: handleListProjectVersions },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "versions"]), run: handleCreateVersion },
  { matches: (c) => routeMatches(c, "GET", ["api", "versions"]), run: handleListAllVersions },
  { matches: (c) => routeMatches(c, "GET", ["api", "versions", "", "files", ""]), run: handleVersionFile },
  { matches: (c) => routeMatches(c, "GET", ["api", "versions", ""]), run: handleGetVersion },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", "", "imports"]), run: handleListImports },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "imports"]), run: handleCreateImport },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", "", "imports", "", "diff"]), run: handleImportDiff },
  { matches: (c) => routeMatches(c, "GET", ["api", "projects", "", "imports", "", "analysis"]), run: handleImportAnalysis },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "imports", "", "analyze"]), run: handleImportAnalyze },
  { matches: (c) => routeMatches(c, "POST", ["api", "projects", "", "imports", "", "issues"]), run: handleImportIssue },
  { matches: (c) => routeMatches(c, "GET", ["api", "runs"]), run: handleListRuns },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs"]), run: handleCreateRun },
  { matches: (c) => routeMatches(c, "GET", ["api", "runs", ""]), run: handleRunDetail },
  { matches: (c) => routeMatches(c, "GET", ["api", "runs", "", "artifact", ""]), run: handleArtifact },
  { matches: (c) => routeMatches(c, "GET", ["api", "runs", "", "sparql", ""]), run: handleSparql },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs", "", "resume"]), run: handleResume },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs", "", "approve"]), run: handleApprove },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs", "", "report"]), run: handleReport },
  { matches: (c) => routeMatches(c, "GET", ["api", "runs", "", "chat"]), run: handleChatGet },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs", "", "chat"]), run: handleChatPost },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs", "", "chat", "proposals", "", "apply"]), run: handleProposalApply },
  { matches: (c) => routeMatches(c, "POST", ["api", "runs", "", "chat", "proposals", "", "reject"]), run: handleProposalReject },
];

async function dispatch(ctx: Ctx): Promise<boolean> {
  for (const route of ROUTES) {
    if (route.matches(ctx) && await route.run(ctx)) return true;
  }
  return false;
}

function decodeSegment(segment: string): string {
  try { return decodeURIComponent(segment); } catch { throw new HttpError(404, "not found"); }
}

function segmentsOf(url: URL): string[] {
  return url.pathname.split("/").filter(Boolean).map(decodeSegment);
}

function parseUrl(req: IncomingMessage): URL {
  try { return new URL(req.url ?? "/", "http://localhost"); } catch { throw new HttpError(404, "not found"); }
}

function makeCtx(req: IncomingMessage, res: ServerResponse): Ctx {
  const url = parseUrl(req);
  return { req, res, pathname: url.pathname, segments: segmentsOf(url) };
}

async function handleRequest(req: IncomingMessage, res: ServerResponse): Promise<void> {
  try {
    if (!(await dispatch(makeCtx(req, res)))) sendJson(res, 404, { error: "not found" });
  } catch (error) {
    sendThrown(res, error);
  }
}

createServer((req, res) => { void handleRequest(req, res); }).listen(PORT, () => {
  console.log(`web ui listening on http://localhost:${PORT}`);
});
