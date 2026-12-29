import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync } from "node:fs";
import { basename, extname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { appendEvent, loadManifest, mustRunPython, recordArtifacts, reportAll, runValidationIteration, transition } from "./gates.js";
import { designGateFailureOf, parseProvenanceGateFailures, routeDesignGateFailure } from "./design-repair.js";
import { applyRevisionCommand, chatCommand } from "./chat.js";
import { createLlamaRuntime, makeRunAgent, preflightModel, type AgentHandle } from "./session.js";
import { bulkApproveUnspecified, runReviewGate } from "./review.js";
import { EscalationError, firstFailureId, hasInfraFailure, isEscalatingFailure, lastNumberedDir, numberedDirCount, parseFailuresFile, parseFailuresValue, repairRound, runDiagnosis, writeNeedsReview, type ParsedFailure } from "./repair.js";
import { stageDefFor, runLlmStage } from "./stages.js";
import { CLI_DEFAULTS, parseManifest, parsePipelineState, parseRunId, THINKING_LEVELS, type CliOpts, type Manifest, type PipelineCtx, type RunId, type StageDef, type ThinkingLevel } from "./types.js";

const USAGE = `Usage:
  bun run cli/main.ts run <document> [--run-id ID] [--runs-dir workspace/runs] [--base-url URL] [--model ID] [--context-window N] [--thinking LEVEL] [--timeout-ms N] [--proxy-approve] [--stop-after STATE]
  bun run cli/main.ts resume <run_id> [--runs-dir workspace/runs] [model flags] [--proxy-approve] [--stop-after STATE]
  bun run cli/main.ts approve <run_id> --unspecified
  bun run cli/main.ts status <run_id> [--json]
  bun run cli/main.ts report <run_id>
  bun run cli/main.ts chat <run_id> [--runs-dir workspace/runs] [--base-url URL] [--model ID] [--context-window N] [--thinking LEVEL] [--timeout-ms N]  (message on stdin)
  bun run cli/main.ts apply-revision <run_id> <proposal_id> [--runs-dir workspace/runs]
Exit codes: 0 ok, 1 runtime, 2 usage/preflight, 3 paused at approval, 4 NEEDS_REVIEW, 5 FAILED`;

class UsageError extends Error {}

const VALUE_FLAGS = new Set(["run-id", "runs-dir", "base-url", "model", "context-window", "thinking", "timeout-ms", "stop-after"]);
const BOOL_FLAGS = new Set(["proxy-approve", "unspecified", "json", "help"]);
const ALLOWED: Record<string, Set<string>> = {
  run: new Set([...VALUE_FLAGS, "proxy-approve", "help"]),
  resume: new Set(["runs-dir", "base-url", "model", "context-window", "thinking", "timeout-ms", "stop-after", "proxy-approve", "help"]),
  approve: new Set(["runs-dir", "unspecified", "help"]),
  status: new Set(["runs-dir", "json", "help"]),
  report: new Set(["runs-dir", "model", "base-url", "help"]),
  chat: new Set(["runs-dir", "base-url", "model", "context-window", "thinking", "timeout-ms", "help"]),
  "apply-revision": new Set(["runs-dir", "help"]),
};
const POSITIONAL_COUNTS: Record<string, number> = { run: 1, resume: 1, approve: 1, status: 1, report: 1, chat: 1, "apply-revision": 2 };

interface ParsedArgs {
  command: string;
  positionals: string[];
  values: Map<string, string>;
  bools: Set<string>;
}

function parseTokens(args: string[]): ParsedArgs {
  const values = new Map<string, string>();
  const bools = new Set<string>();
  const positionals: string[] = [];
  for (let i = 0; i < args.length; i++) {
    const arg = args[i];
    if (!arg.startsWith("--")) { positionals.push(arg); continue; }
    const name = arg.slice(2);
    if (BOOL_FLAGS.has(name)) { bools.add(name); continue; }
    if (VALUE_FLAGS.has(name)) { values.set(name, flagValue(args, ++i, name)); continue; }
    throw new UsageError(`unknown flag: --${name}`);
  }
  return { command: positionals[0] ?? "", positionals: positionals.slice(1), values, bools };
}

function flagValue(args: string[], index: number, name: string): string {
  const value = args[index];
  if (value === undefined || value.startsWith("--")) throw new UsageError(`flag --${name} requires a value`);
  return value;
}

function checkAllowed(parsed: ParsedArgs): void {
  const allowed = ALLOWED[parsed.command];
  if (!allowed) throw new UsageError(`unknown command: ${parsed.command || "(missing)"}`);
  for (const name of [...parsed.values.keys(), ...parsed.bools]) {
    if (!allowed.has(name)) throw new UsageError(`flag --${name} is not allowed for ${parsed.command}`);
  }
  if (parsed.positionals.length !== POSITIONAL_COUNTS[parsed.command]) throw new UsageError(`${parsed.command} requires exactly ${POSITIONAL_COUNTS[parsed.command]} argument(s)`);
}

function positiveInt(raw: string | undefined, label: string): number | undefined {
  if (raw === undefined) return undefined;
  const value = Number(raw);
  if (!Number.isInteger(value) || value <= 0) throw new UsageError(`${label} must be a positive integer`);
  return value;
}

function thinkingOf(raw: string | undefined): ThinkingLevel {
  if (raw === undefined) return "low";
  if (!(THINKING_LEVELS as string[]).includes(raw)) throw new UsageError(`invalid --thinking: ${raw}`);
  return raw as ThinkingLevel;
}

function stopAfterOf(raw: string | undefined): CliOpts["stopAfter"] {
  if (raw === undefined) return undefined;
  try {
    return parsePipelineState(raw);
  } catch {
    throw new UsageError(`invalid --stop-after: ${raw}`);
  }
}

function optsOf(parsed: ParsedArgs, repoRoot: string): CliOpts {
  const runsDir = parsed.values.get("runs-dir") ?? "workspace/runs";
  return {
    runsDir: resolve(repoRoot, runsDir),
    baseUrl: parsed.values.get("base-url") ?? CLI_DEFAULTS.baseUrl,
    model: parsed.values.get("model") ?? CLI_DEFAULTS.model,
    contextWindow: positiveInt(parsed.values.get("context-window"), "--context-window"),
    thinking: thinkingOf(parsed.values.get("thinking")),
    timeoutMs: positiveInt(parsed.values.get("timeout-ms"), "--timeout-ms") ?? CLI_DEFAULTS.timeoutMs,
    proxyApprove: parsed.bools.has("proxy-approve"),
    stopAfter: stopAfterOf(parsed.values.get("stop-after")),
    json: parsed.bools.has("json"),
  };
}

function runIdOf(parsed: ParsedArgs, opts: CliOpts): RunId {
  const raw = parsed.values.get("run-id");
  if (raw !== undefined) {
    try {
      return parseRunId(raw);
    } catch {
      throw new UsageError(`invalid --run-id: ${raw}`);
    }
  }
  return defaultRunId(opts.runsDir);
}

function positionalRunId(parsed: ParsedArgs): RunId {
  try {
    return parseRunId(parsed.positionals[0]);
  } catch {
    throw new UsageError(`invalid run id: ${parsed.positionals[0]}`);
  }
}

function defaultRunId(runsDir: string): RunId {
  const now = new Date();
  const date = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("");
  const pattern = new RegExp(`^RUN-${date}-(\\d+)$`);
  const numbers = existsSync(runsDir) ? readdirSync(runsDir).flatMap((name) => pattern.exec(name)?.[1] ?? []) : [];
  const next = numbers.reduce((max, n) => Math.max(max, Number(n)), 0) + 1;
  return parseRunId(`RUN-${date}-${String(next).padStart(3, "0")}`);
}

const RUN_DIRS = ["logs", "rules", "review", "cqs", "terminology", "ontology", "sparql", "validation", "fidelity", "report"];

function mkdirRunDirs(runDir: string): void {
  for (const dir of RUN_DIRS) mkdirSync(join(runDir, dir), { recursive: true });
}

function repoRootOf(): string {
  return resolve(join(fileURLToPath(new URL(".", import.meta.url)), ".."));
}

function placeholderAgent(): PipelineCtx["runAgent"] {
  return async () => { throw new Error("agent runtime is not available for this command"); };
}

function makeCtx(repoRoot: string, runDir: string, runId: RunId, opts: CliOpts, extra: Partial<PipelineCtx> = {}): PipelineCtx {
  return { repoRoot, runDir, runId, opts, runAgent: placeholderAgent(), ...extra };
}

function mediaTypeFor(documentPath: string): string {
  const ext = extname(documentPath).toLowerCase();
  if (ext === ".pdf") return "application/pdf";
  if (ext === ".docx") return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  if (ext === ".md" || ext === ".markdown") return "text/markdown";
  return "text/plain";
}

function documentStem(documentPath: string): string {
  const name = basename(documentPath);
  return name.slice(0, name.length - extname(name).length) || name;
}

function checkDocument(documentPath: string): void {
  if (!existsSync(documentPath) || !statSync(documentPath).isFile()) throw new UsageError(`document not found: ${documentPath}`);
  const ext = extname(documentPath).toLowerCase();
  if (![".docx", ".pdf", ".txt", ".md", ".markdown"].includes(ext)) throw new UsageError(`unsupported document type: ${ext || "(none)"}`);
}

async function ingest(ctx: PipelineCtx): Promise<void> {
  mkdirRunDirs(ctx.runDir);
  await extractDocument(ctx);
  await mustRunPython(ctx, "scripts/ingest/normalize_text.py", [join(ctx.runDir, "source.txt"), join(ctx.runDir, "source-normalized.txt")], "normalize");
  await transition(ctx, "stage_complete");
}

async function extractDocument(ctx: PipelineCtx): Promise<void> {
  if (!ctx.documentPath) {
    if (existsSync(join(ctx.runDir, "source.txt"))) return;
    throw new Error("INGESTING on resume without documentPath and without source.txt");
  }
  const ext = extname(ctx.documentPath).toLowerCase();
  if (ext === ".docx") return void await mustRunPython(ctx, "scripts/ingest/extract_docx.py", [ctx.documentPath, join(ctx.runDir, "source.txt")], "extract-docx");
  if (ext === ".pdf") return void await mustRunPython(ctx, "scripts/ingest/extract_pdf.py", [ctx.documentPath, join(ctx.runDir, "source.txt")], "extract-pdf");
  copyFileSync(ctx.documentPath, join(ctx.runDir, "source.txt"));
}

async function runRegistryStage(ctx: PipelineCtx, state: Manifest["status"]): Promise<void> {
  const def = stageDefFor(state);
  await runLlmStage(ctx, def);
  await transition(ctx, "stage_complete");
  await recordArtifacts(ctx, def.artifacts);
}

async function handleDesigning(ctx: PipelineCtx): Promise<number | null> {
  const def = stageDefFor("DESIGNING_ONTOLOGY");
  try {
    await runLlmStage(ctx, def);
  } catch (error) {
    const gate = designGateFailureOf(error, "scripts/check_provenance.py");
    if (gate === null) throw error;
    const failures = parseProvenanceGateFailures(gate.message);
    if (failures.length === 0) throw error;
    await routeDesignGateFailure(ctx, failures);
    return null;
  }
  await transition(ctx, "stage_complete");
  await recordArtifacts(ctx, def.artifacts);
  return null;
}

async function handleValidating(ctx: PipelineCtx): Promise<number | null> {
  const run = await runValidationIteration(ctx);
  if (run.passed) {
    await transition(ctx, "stage_complete");
    await recordArtifacts(ctx, [["validation", "validation/final/validation.json"]]);
    return null;
  }
  const failures = await runDiagnosis(ctx, run.iteration);
  if (failures.length === 0) throw new Error(`diagnosis for iteration ${run.iteration} returned no failures`);
  return handleValidationFailure(ctx, failures);
}

async function handleValidationFailure(ctx: PipelineCtx, failures: ParsedFailure[]): Promise<number | null> {
  const firstId = firstFailureId(failures);
  if (failures.some(isEscalatingFailure)) return escalateValidation(ctx, failures, firstId);
  const manifest = await transitionFailId(ctx, "validation_failed", firstId);
  if (manifest.status === "NEEDS_REVIEW") {
    writeNeedsReview(ctx, failures);
    await reportAll(ctx);
    return 4;
  }
  return null;
}

async function escalateValidation(ctx: PipelineCtx, failures: ParsedFailure[], firstId?: string): Promise<number> {
  writeNeedsReview(ctx, failures);
  const manifest = await transitionFailId(ctx, "validation_failed", firstId);
  if (manifest.status === "NEEDS_REVIEW") {
    await reportAll(ctx);
    return 4;
  }
  if (hasInfraFailure(failures)) {
    await transition(ctx, "fail", "validation infra issue");
    await reportAll(ctx);
    return 5;
  }
  await transition(ctx, "needs_review");
  await reportAll(ctx);
  return 4;
}

async function transitionFailId(ctx: PipelineCtx, verb: string, id?: string): Promise<Manifest> {
  return id === undefined ? transition(ctx, verb) : transition(ctx, verb, id);
}

function findingIdOf(reply: Record<string, unknown>): string | undefined {
  if (!Array.isArray(reply.findings) || reply.findings.length === 0) return undefined;
  const first = reply.findings[0];
  return typeof first === "object" && first !== null && typeof (first as { finding_id?: unknown }).finding_id === "string" ? (first as { finding_id: string }).finding_id : undefined;
}

async function handleAudit(ctx: PipelineCtx): Promise<number | null> {
  const def = stageDefFor("AUDITING_FIDELITY");
  const reply = await runLlmStage(ctx, def);
  if (reply.passed === true) {
    await transition(ctx, "stage_complete");
    await recordArtifacts(ctx, def.artifacts);
    return null;
  }
  await recordArtifacts(ctx, def.artifacts);
  return handleAuditFailure(ctx, reply);
}

async function handleAuditFailure(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<number | null> {
  const nn = String(numberedDirCount(join(ctx.runDir, "fidelity"), "repair") + 1).padStart(2, "0");
  await mustRunPython(ctx, "scripts/triage_fidelity.py", [ctx.runDir, nn], `triage-fidelity-${nn}`);
  const failures = parseFailuresFile(ctx, `fidelity/repair-${nn}/failures.json`);
  const firstId = firstFailureId(failures) ?? findingIdOf(reply);
  if (failures.some(isEscalatingFailure)) return escalateAudit(ctx, failures, firstId);
  const manifest = await transitionFailId(ctx, "audit_failed", firstId);
  if (manifest.status === "NEEDS_REVIEW") {
    writeNeedsReview(ctx, failures);
    await reportAll(ctx);
    return 4;
  }
  return null;
}

async function escalateAudit(ctx: PipelineCtx, failures: ParsedFailure[], firstId?: string): Promise<number> {
  writeNeedsReview(ctx, failures);
  const manifest = await transitionFailId(ctx, "audit_failed", firstId);
  if (manifest.status !== "NEEDS_REVIEW") await transition(ctx, "needs_review");
  await reportAll(ctx);
  return 4;
}

async function handleRepairing(ctx: PipelineCtx, manifest: Manifest): Promise<number | null> {
  const roundDir = repairRoundDir(ctx, manifest);
  if (!roundDir) throw new Error("REPAIRING without a failures round directory");
  const wasDesign = manifest.retry.context === "design";
  const failures = parseFailuresFile(ctx, relative(ctx.runDir, join(roundDir, "failures.json")));
  try {
    await repairRound(ctx, failures, roundDir);
  } catch (error) {
    if (!(error instanceof EscalationError)) throw error;
    writeNeedsReview(ctx, failures, error.message);
    await transition(ctx, "needs_review");
    await reportAll(ctx);
    return 4;
  }
  await transition(ctx, "repair_complete");
  if (wasDesign) await recordArtifacts(ctx, stageDefFor("DESIGNING_ONTOLOGY").artifacts);
  return null;
}

function assertNever(value: never): never {
  throw new Error(`unhandled pipeline state: ${String(value)}`);
}

function repairRoundDir(ctx: PipelineCtx, manifest: Manifest): string | null {
  switch (manifest.retry.context) {
    case "audit": return lastNumberedDir(join(ctx.runDir, "fidelity"), "repair");
    case "design": return lastNumberedDir(join(ctx.runDir, "validation"), "design-repair");
    default: return lastNumberedDir(join(ctx.runDir, "validation"), "iteration");
  }
}

async function dispatchState(ctx: PipelineCtx, manifest: Manifest): Promise<number | null> {
  switch (manifest.status) {
    case "INGESTING": await ingest(ctx); return null;
    case "EXTRACTING_RULES":
    case "GENERATING_CQ":
    case "DEFINING_TERMS":
    case "GENERATING_SPARQL": await runRegistryStage(ctx, manifest.status); return null;
    case "DESIGNING_ONTOLOGY": return handleDesigning(ctx);
    case "AWAITING_APPROVAL": return (await runReviewGate(ctx)) === "paused" ? 3 : null;
    case "VALIDATING": return handleValidating(ctx);
    case "REPAIRING": return handleRepairing(ctx, manifest);
    case "AUDITING_FIDELITY": return handleAudit(ctx);
    case "COMPLETED": return (await reportAll(ctx)) ? 0 : 1;
    case "NEEDS_REVIEW": await reportAll(ctx); return 4;
    case "FAILED": await reportAll(ctx); return 5;
    default: return assertNever(manifest.status);
  }
}

async function dispatch(ctx: PipelineCtx): Promise<number> {
  for (let step = 0; step < 200; step++) {
    const manifest = await loadManifest(ctx);
    appendEvent(ctx, "dispatch", { status: manifest.status });
    if (ctx.opts.stopAfter === manifest.status) {
      appendEvent(ctx, "stop-after", { status: manifest.status });
      console.log(`stop-after reached: ${manifest.status}`);
      return 0;
    }
    const code = await dispatchState(ctx, manifest);
    if (code !== null) return code;
  }
  throw new Error("dispatch iteration limit exceeded");
}

async function handleDispatchError(ctx: PipelineCtx, error: unknown): Promise<number> {
  const message = error instanceof Error ? error.message : String(error);
  console.error(`FAILED ${message}`);
  try {
    appendEvent(ctx, "error", { message });
    const manifest = await loadManifest(ctx);
    if (manifest.status === "COMPLETED") return 1;
    if (manifest.status === "NEEDS_REVIEW") return 4;
    if (manifest.status === "FAILED") return 5;
    await transition(ctx, "fail", message);
    await reportAll(ctx);
    return 5;
  } catch {
    return 1;
  }
}

async function runDispatch(ctx: PipelineCtx): Promise<number> {
  try {
    return await dispatch(ctx);
  } catch (error) {
    return handleDispatchError(ctx, error);
  }
}

async function withRuntime(ctx: PipelineCtx, contextWindow: number, repoRoot: string): Promise<AgentHandle> {
  const handle = await createLlamaRuntime(ctx.opts, contextWindow);
  ctx.runAgent = makeRunAgent(handle, repoRoot, ctx.runDir, ctx.opts);
  return handle;
}

async function preflightOrUsage(opts: CliOpts): Promise<number> {
  try {
    return await preflightModel(opts);
  } catch (error) {
    throw new UsageError(error instanceof Error ? error.message : String(error));
  }
}

async function runCommand(parsed: ParsedArgs, repoRoot: string): Promise<number> {
  const opts = optsOf(parsed, repoRoot);
  const documentPath = resolve(parsed.positionals[0]);
  checkDocument(documentPath);
  const runId = runIdOf(parsed, opts);
  const runDir = join(opts.runsDir, runId);
  const contextWindow = await preflightOrUsage(opts);
  mkdirRunDirs(runDir);
  const ctx = makeCtx(repoRoot, runDir, runId, opts, { documentPath, documentId: documentStem(documentPath), documentMediaType: mediaTypeFor(documentPath) });
  await transition(ctx, "init");
  const handle = await withRuntime(ctx, contextWindow, repoRoot);
  try {
    return await runDispatch(ctx);
  } finally {
    await handle.runtime.dispose();
  }
}

async function resumeCommand(parsed: ParsedArgs, repoRoot: string): Promise<number> {
  const opts = optsOf(parsed, repoRoot);
  const runId = positionalRunId(parsed);
  const runDir = join(opts.runsDir, runId);
  if (!existsSync(join(runDir, "manifest.json"))) throw new Error(`run not found: ${runDir}`);
  const contextWindow = await preflightOrUsage(opts);
  const ctx = makeCtx(repoRoot, runDir, runId, opts);
  const handle = await withRuntime(ctx, contextWindow, repoRoot);
  try {
    return await runDispatch(ctx);
  } finally {
    await handle.runtime.dispose();
  }
}

async function approveCommand(parsed: ParsedArgs, repoRoot: string): Promise<number> {
  if (!parsed.bools.has("unspecified")) throw new UsageError("approve requires --unspecified");
  const opts = optsOf(parsed, repoRoot);
  const runId = positionalRunId(parsed);
  const ctx = makeCtx(repoRoot, join(opts.runsDir, runId), runId, opts);
  if (!existsSync(join(ctx.runDir, "manifest.json"))) throw new Error(`run not found: ${ctx.runDir}`);
  await bulkApproveUnspecified(ctx);
  return 0;
}

function statusCommand(parsed: ParsedArgs, repoRoot: string): number {
  const opts = optsOf(parsed, repoRoot);
  const runId = positionalRunId(parsed);
  const manifestPath = join(opts.runsDir, runId, "manifest.json");
  if (!existsSync(manifestPath)) throw new Error(`run not found: ${manifestPath}`);
  const raw = JSON.parse(readFileSync(manifestPath, "utf-8")) as unknown;
  const manifest = parseManifest(raw);
  if (opts.json) console.log(JSON.stringify(raw, null, 2));
  else printStatus(manifest);
  return 0;
}

function printStatus(manifest: Manifest): void {
  console.log(`${manifest.run_id} ${manifest.status}`);
  console.log(`current_stage: ${manifest.current_stage}`);
  console.log(`approval: ${manifest.approval.status}`);
  console.log(`retry attempts: ${manifest.retry.attempts}/${manifest.retry.max_attempts} audit: ${manifest.retry.audit_attempts}/${manifest.retry.max_audit_attempts}`);
  console.log(`artifacts: ${Object.keys(manifest.artifacts).join(", ") || "(none)"}`);
}

async function reportCommand(parsed: ParsedArgs, repoRoot: string): Promise<number> {
  const opts = optsOf(parsed, repoRoot);
  const runId = positionalRunId(parsed);
  const ctx = makeCtx(repoRoot, join(opts.runsDir, runId), runId, opts);
  if (!existsSync(join(ctx.runDir, "manifest.json"))) throw new Error(`run not found: ${ctx.runDir}`);
  return (await reportAll(ctx)) ? 0 : 1;
}

function manifestOf(runDir: string): Manifest {
  const path = join(runDir, "manifest.json");
  if (!existsSync(path)) throw new Error(`run not found: ${path}`);
  return parseManifest(JSON.parse(readFileSync(path, "utf-8")) as unknown);
}

function assertChatAllowed(manifest: Manifest): void {
  if (manifest.status !== "COMPLETED" && manifest.status !== "NEEDS_REVIEW") {
    throw new Error(`chat requires a COMPLETED or NEEDS_REVIEW run (current: ${manifest.status})`);
  }
}

function readStdin(): Promise<string> {
  return new Promise((resolve, reject) => {
    let text = "";
    process.stdin.setEncoding("utf-8");
    process.stdin.on("data", (chunk) => { text += chunk; });
    process.stdin.on("end", () => resolve(text));
    process.stdin.on("error", reject);
  });
}

async function chatCliCommand(parsed: ParsedArgs, repoRoot: string): Promise<number> {
  const opts = optsOf(parsed, repoRoot);
  const runId = positionalRunId(parsed);
  const runDir = join(opts.runsDir, runId);
  assertChatAllowed(manifestOf(runDir));
  const message = (await readStdin()).trim();
  if (message === "") throw new UsageError("chat requires a message on stdin");
  const contextWindow = await preflightOrUsage(opts);
  const ctx = makeCtx(repoRoot, runDir, runId, opts);
  const handle = await withRuntime(ctx, contextWindow, repoRoot);
  try {
    return await chatCommand(ctx, message);
  } finally {
    await handle.runtime.dispose();
  }
}

async function applyRevisionCliCommand(parsed: ParsedArgs, repoRoot: string): Promise<number> {
  const opts = optsOf(parsed, repoRoot);
  const runId = positionalRunId(parsed);
  const runDir = join(opts.runsDir, runId);
  assertChatAllowed(manifestOf(runDir));
  return applyRevisionCommand(makeCtx(repoRoot, runDir, runId, opts), parsed.positionals[1]);
}

async function main(argv: string[]): Promise<number> {
  if (argv.length === 0 || argv[0] === "--help" || argv[0] === "-h") {
    console.log(USAGE);
    return argv.length === 0 ? 2 : 0;
  }
  const parsed = parseTokens(argv);
  if (parsed.bools.has("help")) {
    console.log(USAGE);
    return 0;
  }
  checkAllowed(parsed);
  const repoRoot = repoRootOf();
  switch (parsed.command) {
    case "run": return runCommand(parsed, repoRoot);
    case "resume": return resumeCommand(parsed, repoRoot);
    case "approve": return approveCommand(parsed, repoRoot);
    case "status": return statusCommand(parsed, repoRoot);
    case "report": return reportCommand(parsed, repoRoot);
    case "chat": return chatCliCommand(parsed, repoRoot);
    case "apply-revision": return applyRevisionCliCommand(parsed, repoRoot);
    default: throw new UsageError(`unknown command: ${parsed.command}`);
  }
}

try {
  process.exitCode = await main(process.argv.slice(2));
} catch (error) {
  if (error instanceof UsageError) {
    console.error(`FAILED ${error.message}\n${USAGE}`);
    process.exitCode = 2;
  } else {
    console.error(`FAILED ${error instanceof Error ? error.message : String(error)}`);
    process.exitCode = 1;
  }
}
