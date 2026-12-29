import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs";
import { basename, join } from "node:path";
import { appendEvent, mustRunPython, readRunJson, readRunJsonOrNull, readRunText, runPath, schemaGate, writeRunJson } from "./gates.js";
import { minimalRepairContractText } from "./session.js";
import { persistAndGate, repairStageDef, runAgentStage } from "./stages.js";
import { asRecord, type JsonRecord, type PipelineCtx } from "./types.js";

export class EscalationError extends Error {}

const CONTRACT_BY_TYPE: Record<string, { agent: string; contract: string }> = {
  AXIOM: { agent: "ontology-engineer", contract: "patch" },
  ONTOLOGY_TTL: { agent: "ontology-engineer", contract: "patch" },
  RULE: { agent: "rule-analyst", contract: "rules" },
  CQ: { agent: "cq-designer", contract: "cqs" },
  GLOSSARY_TERM: { agent: "ontology-engineer", contract: "glossary" },
  SPARQL_QUERY: { agent: "query-engineer", contract: "queries" },
};

export interface ParsedFailure {
  raw: JsonRecord;
  failureId?: string;
  category?: string;
  affectedType: string;
  affectedId: string;
  agent: string;
  repair: JsonRecord;
}

function stringField(record: JsonRecord, key: string): string | undefined {
  return typeof record[key] === "string" ? record[key] : undefined;
}

export function parseFailure(value: unknown): ParsedFailure {
  const raw = asRecord(value, "failure");
  const affected = asRecord(raw.affected_artifact, "failure.affected_artifact");
  const repair = asRecord(raw.repair, "failure.repair");
  const rootCause = typeof raw.root_cause === "object" && raw.root_cause !== null ? asRecord(raw.root_cause, "failure.root_cause") : {};
  return {
    raw,
    failureId: stringField(raw, "failure_id"),
    category: stringField(rootCause, "category"),
    affectedType: stringField(affected, "type") ?? "",
    affectedId: stringField(affected, "id") ?? "",
    agent: stringField(repair, "agent") ?? "",
    repair,
  };
}

export function parseFailuresValue(value: unknown): ParsedFailure[] {
  if (Array.isArray(value)) return value.map(parseFailure);
  const record = asRecord(value, "failures file");
  if (Array.isArray(record.failures)) return record.failures.map(parseFailure);
  return [parseFailure(record)];
}

export function parseFailuresFile(ctx: PipelineCtx, rel: string): ParsedFailure[] {
  return parseFailuresValue(readRunJson(ctx, rel));
}

export function isEscalatingFailure(failure: ParsedFailure): boolean {
  if (["human", "orchestrator", "validation-analyst"].includes(failure.agent)) return true;
  if (["SHACL_SHAPE", "VALIDATION_SCRIPT"].includes(failure.affectedType)) return true;
  return ["UNKNOWN", "MULTIPLE_CAUSES", "VALIDATION_INFRA_ISSUE"].includes(failure.category ?? "");
}

export function hasInfraFailure(failures: ParsedFailure[]): boolean {
  return failures.some((failure) => failure.category === "VALIDATION_INFRA_ISSUE");
}

export function firstFailureId(failures: ParsedFailure[]): string | undefined {
  return failures[0]?.failureId;
}

export function writeNeedsReview(ctx: PipelineCtx, failures: ParsedFailure[], message?: string): void {
  const payload = { message: message ?? "needs review", failures: failures.map((failure) => failure.raw) };
  writeRunJson(ctx, "logs/needs-review.txt", payload);
  appendEvent(ctx, "needs-review", { message: payload.message });
}

interface FailureGroup {
  agent: string;
  contract: string;
  failures: ParsedFailure[];
}

function contractOf(failure: ParsedFailure): { agent: string; contract: string } {
  const expected = CONTRACT_BY_TYPE[failure.affectedType];
  if (!expected) throw new EscalationError(`unsupported affected_artifact.type: ${failure.affectedType || "(missing)"}`);
  if (failure.agent !== expected.agent) throw new EscalationError(`agent mismatch for ${failure.affectedType}: expected ${expected.agent}, got ${failure.agent || "(missing)"}`);
  return expected;
}

export function groupFailures(failures: ParsedFailure[]): FailureGroup[] {
  const groups: FailureGroup[] = [];
  const byKey = new Map<string, FailureGroup>();
  for (const failure of failures) {
    const { agent, contract } = contractOf(failure);
    const key = `${agent}:${contract}`;
    const group = byKey.get(key) ?? { agent, contract, failures: [] };
    group.failures.push(failure);
    if (!byKey.has(key)) { byKey.set(key, group); groups.push(group); }
  }
  return groups;
}

const SNAPSHOT_FAMILIES = ["rules", "cqs", "terminology", "ontology", "sparql"];

function snapshotArtifacts(ctx: PipelineCtx, roundDir: string, side: "pre" | "post"): void {
  for (const family of SNAPSHOT_FAMILIES) {
    const source = runPath(ctx, family);
    if (existsSync(source)) cpSync(source, join(roundDir, side, family), { recursive: true });
  }
  mkdirSync(join(roundDir, side), { recursive: true });
}

function repairPacket(ctx: PipelineCtx, failures: ParsedFailure[]): Record<string, unknown> {
  return {
    failures: failures.map((failure) => failure.repair),
    rules: readRunJson(ctx, "rules/rules.json"),
    cqs: readRunJson(ctx, "cqs/cqs.json"),
    glossary: readRunJson(ctx, "terminology/glossary.json"),
    assertions: readRunJson(ctx, "ontology/assertions.json"),
    ttl: readRunText(ctx, "ontology/ontology.ttl"),
    queries: readRunJsonOrNull(ctx, "sparql/queries.json"),
    source_text: readRunText(ctx, "source-normalized.txt"),
  };
}

function repairUserText(ctx: PipelineCtx, failures: ParsedFailure[]): string {
  return `${minimalRepairContractText(ctx.repoRoot)}\n\n${JSON.stringify(repairPacket(ctx, failures), null, 2)}`;
}

async function applyPatchGroup(ctx: PipelineCtx, group: FailureGroup, roundLabel: string): Promise<void> {
  const stage = `repair-${roundLabel}-patch`;
  const perform = async (reply: Record<string, unknown>): Promise<void> => {
    const patchRel = `logs/repair-patch-${roundLabel}.json`;
    writeRunJson(ctx, patchRel, reply);
    await mustRunPython(ctx, "scripts/apply_repair.py", [ctx.runDir, runPath(ctx, patchRel)], `repair-apply-${roundLabel}`);
    await mustRunPython(ctx, "scripts/check_provenance.py", [ctx.runDir], `check-provenance-repair-${roundLabel}`);
  };
  await runAgentStage(ctx, { stage, agent: group.agent, userText: repairUserText(ctx, group.failures), replyKeys: ["upsert_axioms", "remove_axiom_ids", "ttl"], requiredKeys: [], extraSkills: ["minimal-repair"], perform });
}

async function applyFullGroup(ctx: PipelineCtx, group: FailureGroup, roundLabel: string): Promise<void> {
  const def = repairStageDef(group.contract);
  const stage = `repair-${roundLabel}-${group.contract}`;
  await runAgentStage(ctx, {
    stage,
    agent: group.agent,
    userText: repairUserText(ctx, group.failures),
    replyKeys: def.replyKeys,
    requiredKeys: def.requiredKeys,
    extraSkills: ["minimal-repair"],
    perform: (reply) => persistAndGate(ctx, def, reply),
  });
  await repairExtraGate(ctx, group.contract, roundLabel);
}

async function repairExtraGate(ctx: PipelineCtx, contract: string, roundLabel: string): Promise<void> {
  if (contract === "queries") {
    await mustRunPython(ctx, "scripts/rdf/check_sparql.py", [ctx.runDir], `check-sparql-repair-${roundLabel}`);
    return;
  }
  await mustRunPython(ctx, "scripts/check_references.py", [ctx.runDir], `check-references-repair-${roundLabel}`);
}

async function applyGroup(ctx: PipelineCtx, group: FailureGroup, roundLabel: string): Promise<void> {
  appendEvent(ctx, "repair-group", { stage: `${group.agent}:${group.contract}`, message: `${group.failures.length} failures` });
  if (group.contract === "patch") await applyPatchGroup(ctx, group, roundLabel);
  else await applyFullGroup(ctx, group, roundLabel);
}

export async function repairRound(ctx: PipelineCtx, failures: ParsedFailure[], roundDir: string): Promise<void> {
  const groups = groupFailures(failures);
  const roundLabel = basename(roundDir);
  snapshotArtifacts(ctx, roundDir, "pre");
  for (const group of groups) await applyGroup(ctx, group, roundLabel);
  snapshotArtifacts(ctx, roundDir, "post");
  await checkRepairDiff(ctx, roundDir);
  writeRunJson(ctx, `logs/repair-applied-${roundLabel}.json`, { round: roundLabel, groups: groups.map((g) => ({ agent: g.agent, contract: g.contract, failures: g.failures.length })) });
  appendEvent(ctx, "repair-applied", { stage: roundLabel });
}

async function checkRepairDiff(ctx: PipelineCtx, roundDir: string): Promise<void> {
  const result = await mustRunPython(ctx, "scripts/check_repair_diff.py", [join(roundDir, "pre"), join(roundDir, "post"), join(roundDir, "failures.json")], `check-repair-diff-${basename(roundDir)}`).catch((error: unknown) => {
    throw new EscalationError(error instanceof Error ? error.message : String(error));
  });
  void result;
}

export function lastNumberedDir(parent: string, prefix: string): string | null {
  if (!existsSync(parent)) return null;
  const names = readdirSync(parent).filter((name) => new RegExp(`^${prefix}-\\d+$`).test(name)).sort();
  return names.length > 0 ? join(parent, names[names.length - 1]) : null;
}

export function numberedDirCount(parent: string, prefix: string): number {
  if (!existsSync(parent)) return 0;
  return readdirSync(parent).filter((name) => new RegExp(`^${prefix}-\\d+$`).test(name)).length;
}

export async function runDiagnosis(ctx: PipelineCtx, iteration: string): Promise<ParsedFailure[]> {
  const iterRel = `validation/iteration-${iteration}`;
  const packet = {
    run_id: String(ctx.runId),
    validation_report: readRunJson(ctx, `${iterRel}/validation.json`),
    rules: readRunJson(ctx, "rules/rules.json"),
    cqs: readRunJson(ctx, "cqs/cqs.json"),
    assertions: readRunJson(ctx, "ontology/assertions.json"),
    ttl: readRunText(ctx, "ontology/ontology.ttl"),
    queries: readRunJson(ctx, "sparql/queries.json"),
  };
  const promptText = readFileSync(join(ctx.repoRoot, ".pi/prompts/analyze-errors.md"), "utf-8");
  const perform = async (reply: Record<string, unknown>): Promise<void> => {
    const failures = reply.failures;
    if (!Array.isArray(failures)) throw new Error("reply.failures must be an array");
    writeRunJson(ctx, `${iterRel}/failures.json`, { failures });
    writeRunJson(ctx, "logs/failures-schema-instance.json", failures);
    await schemaGate(ctx, "schemas/failure.schema.json", "logs/failures-schema-instance.json", `validate-analyze-errors-${iteration}`);
  };
  const reply = await runAgentStage(ctx, { stage: "analyze-errors", agent: "validation-analyst", userText: `${promptText}\n\n${JSON.stringify(packet, null, 2)}`, replyKeys: ["failures"], perform });
  return parseFailuresValue(reply.failures);
}
