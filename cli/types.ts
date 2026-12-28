export const PIPELINE_STATES = [
  "INGESTING",
  "EXTRACTING_RULES",
  "AWAITING_APPROVAL",
  "GENERATING_CQ",
  "DEFINING_TERMS",
  "DESIGNING_ONTOLOGY",
  "GENERATING_SPARQL",
  "VALIDATING",
  "REPAIRING",
  "AUDITING_FIDELITY",
  "COMPLETED",
  "FAILED",
  "NEEDS_REVIEW",
] as const;

export type PipelineState = (typeof PIPELINE_STATES)[number];

export type ThinkingLevel = "off" | "minimal" | "low" | "medium" | "high" | "xhigh" | "max";

export const THINKING_LEVELS: ThinkingLevel[] = ["off", "minimal", "low", "medium", "high", "xhigh", "max"];

export type RunId = string & { readonly __runId: unique symbol };

const RUN_ID_RE = /^RUN-[A-Za-z0-9-]+$/;

export interface ManifestApproval {
  status: string;
  approved_at?: string;
}

export interface ManifestRetry {
  max_attempts: number;
  attempts: number;
  audit_attempts: number;
  max_audit_attempts: number;
  failures: Record<string, number>;
  context: string | null;
}

export interface Manifest {
  run_id: RunId;
  pipeline_version: string;
  status: PipelineState;
  current_stage: string;
  approval: ManifestApproval;
  retry: ManifestRetry;
  artifacts: Record<string, string>;
  last_error: string | null;
}

export interface CliOpts {
  runsDir: string;
  baseUrl: string;
  model: string;
  contextWindow?: number;
  thinking: ThinkingLevel;
  timeoutMs: number;
  proxyApprove: boolean;
  stopAfter?: PipelineState;
  json: boolean;
}

export const CLI_DEFAULTS = {
  baseUrl: "http://localhost:9931/v1",
  model: "unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL",
  timeoutMs: 1800000,
} as const;

export interface AgentRequest {
  agent: string;
  stage: string;
  userText: string;
  extraSkills?: string[];
}

export interface PipelineCtx {
  repoRoot: string;
  runDir: string;
  runId: RunId;
  opts: CliOpts;
  runAgent: (req: AgentRequest) => Promise<string>;
  documentPath?: string;
  documentId?: string;
  documentMediaType?: string;
}

export interface StageDef {
  state: PipelineState;
  stage: string;
  agent: string;
  promptRel: string;
  replyKeys: string[];
  requiredKeys?: string[];
  packet: (ctx: PipelineCtx) => unknown;
  persist: (ctx: PipelineCtx, reply: Record<string, unknown>) => Promise<void>;
  schemaRel?: string;
  schemaInstanceRel?: string;
  gates: Array<(ctx: PipelineCtx) => Promise<void>>;
  artifacts: Array<readonly [string, string]>;
}

export type JsonRecord = Record<string, unknown>;

export function isPipelineState(value: unknown): value is PipelineState {
  return typeof value === "string" && (PIPELINE_STATES as readonly string[]).includes(value);
}

export function parsePipelineState(value: unknown): PipelineState {
  if (!isPipelineState(value)) throw new Error(`invalid pipeline state: ${String(value)}`);
  return value;
}

export function parseRunId(value: unknown): RunId {
  if (typeof value !== "string" || !RUN_ID_RE.test(value)) throw new Error(`invalid run id: ${String(value)}`);
  return value as RunId;
}

export function asRecord(value: unknown, label: string): JsonRecord {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`${label} must be an object`);
  }
  return value as JsonRecord;
}

export function asString(value: unknown, label: string): string {
  if (typeof value !== "string") throw new Error(`${label} must be a string`);
  return value;
}

function asNumber(value: unknown, label: string): number {
  if (typeof value !== "number") throw new Error(`${label} must be a number`);
  return value;
}

function optionalNumber(value: unknown, fallback: number): number {
  return typeof value === "number" ? value : fallback;
}

function parseApproval(value: unknown): ManifestApproval {
  const record = asRecord(value, "manifest.approval");
  const approval: ManifestApproval = { status: asString(record.status, "manifest.approval.status") };
  if (typeof record.approved_at === "string") approval.approved_at = record.approved_at;
  return approval;
}

function parseFailures(value: unknown): Record<string, number> {
  if (value === undefined) return {};
  const record = asRecord(value, "manifest.retry.failures");
  const failures: Record<string, number> = {};
  for (const [key, count] of Object.entries(record)) failures[key] = asNumber(count, `retry.failures.${key}`);
  return failures;
}

function parseRetry(value: unknown): ManifestRetry {
  const record = asRecord(value, "manifest.retry");
  return {
    max_attempts: asNumber(record.max_attempts, "manifest.retry.max_attempts"),
    attempts: asNumber(record.attempts, "manifest.retry.attempts"),
    audit_attempts: optionalNumber(record.audit_attempts, 0),
    max_audit_attempts: optionalNumber(record.max_audit_attempts, 2),
    failures: parseFailures(record.failures),
    context: typeof record.context === "string" ? record.context : null,
  };
}

function parseArtifacts(value: unknown): Record<string, string> {
  const record = asRecord(value, "manifest.artifacts");
  const artifacts: Record<string, string> = {};
  for (const [key, rel] of Object.entries(record)) artifacts[key] = asString(rel, `manifest.artifacts.${key}`);
  return artifacts;
}

export function parseManifest(value: unknown): Manifest {
  const record = asRecord(value, "manifest");
  return {
    run_id: parseRunId(record.run_id),
    pipeline_version: asString(record.pipeline_version, "manifest.pipeline_version"),
    status: parsePipelineState(record.status),
    current_stage: asString(record.current_stage, "manifest.current_stage"),
    approval: parseApproval(record.approval),
    retry: parseRetry(record.retry),
    artifacts: parseArtifacts(record.artifacts),
    last_error: record.last_error === null || record.last_error === undefined ? null : asString(record.last_error, "manifest.last_error"),
  };
}
