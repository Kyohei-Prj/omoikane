import { existsSync, readFileSync } from "node:fs";
import { basename, extname } from "node:path";
import { appendEvent, mustRunPython, parseReplyObject, readRunJson, readRunText, repoPath, runPath, schemaGate, writeRunJson, writeRunText } from "./gates.js";
import { asRecord, type JsonRecord, type PipelineCtx, type PipelineState, type StageDef } from "./types.js";

export class AttemptError extends Error {
  constructor(message: string, readonly raw: string, readonly cause?: unknown) {
    super(message);
  }
}

export interface AgentStageCall {
  stage: string;
  agent: string;
  userText: string;
  replyKeys: string[];
  requiredKeys?: string[];
  extraSkills?: string[];
  perform: (reply: Record<string, unknown>) => Promise<void>;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function retryUserText(original: string, message: string, priorReply: string): string {
  return `${original}\n\n前回の返答は契約違反: ${message}。JSONのみで再出力せよ\n${priorReply}`;
}

async function attemptStage(ctx: PipelineCtx, call: AgentStageCall, userText: string): Promise<{ reply: Record<string, unknown>; raw: string }> {
  const raw = await ctx.runAgent({ agent: call.agent, stage: call.stage, userText, extraSkills: call.extraSkills });
  try {
    const reply = parseReplyObject(ctx, call.stage, raw, call.replyKeys, call.requiredKeys ?? call.replyKeys);
    await call.perform(reply);
    return { reply, raw };
  } catch (error) {
    throw new AttemptError(errorMessage(error), raw, error);
  }
}

export async function runAgentStage(ctx: PipelineCtx, call: AgentStageCall): Promise<Record<string, unknown>> {
  appendEvent(ctx, "stage-start", { stage: call.stage, agent: call.agent });
  try {
    const done = await attemptStage(ctx, call, call.userText);
    appendEvent(ctx, "stage-done", { stage: call.stage });
    return done.reply;
  } catch (error) {
    if (!(error instanceof AttemptError)) throw error;
    appendEvent(ctx, "stage-retry", { stage: call.stage, message: error.message });
    const done = await attemptStage(ctx, call, retryUserText(call.userText, error.message, error.raw));
    appendEvent(ctx, "stage-done", { stage: call.stage });
    return done.reply;
  }
}

export async function persistAndGate(ctx: PipelineCtx, def: StageDef, reply: Record<string, unknown>): Promise<void> {
  await def.persist(ctx, reply);
  if (def.schemaRel && def.schemaInstanceRel) await schemaGate(ctx, def.schemaRel, def.schemaInstanceRel, `validate-${def.stage}`);
}

export async function runLlmStage(ctx: PipelineCtx, def: StageDef): Promise<Record<string, unknown>> {
  const promptText = readFileSync(repoPath(ctx, def.promptRel), "utf-8");
  const userText = `${promptText}\n\n${JSON.stringify(def.packet(ctx), null, 2)}`;
  const perform = async (reply: Record<string, unknown>): Promise<void> => {
    await persistAndGate(ctx, def, reply);
    for (const gate of def.gates) await gate(ctx);
  };
  return runAgentStage(ctx, { stage: def.stage, agent: def.agent, userText, replyKeys: def.replyKeys, requiredKeys: def.requiredKeys, perform });
}

export function arrayReply(reply: Record<string, unknown>, key: string): unknown[] {
  const value = reply[key];
  if (!Array.isArray(value)) throw new Error(`reply.${key} must be an array`);
  return value;
}

function stringReply(reply: Record<string, unknown>, key: string): string {
  const value = reply[key];
  if (typeof value !== "string") throw new Error(`reply.${key} must be a string`);
  return value;
}

function rulesOf(ctx: PipelineCtx): unknown {
  return readRunJson(ctx, "rules/rules.json");
}

function cqsOf(ctx: PipelineCtx): unknown {
  return readRunJson(ctx, "cqs/cqs.json");
}

function normalizedText(ctx: PipelineCtx): string {
  return readRunText(ctx, "source-normalized.txt");
}

function maybeReadText(path: string): string | null {
  return existsSync(path) ? readFileSync(path, "utf-8") : null;
}

function documentStem(ctx: PipelineCtx): string {
  const name = basename(ctx.documentPath ?? "source.txt");
  return name.slice(0, name.length - extname(name).length) || name;
}

function mediaTypeOf(ctx: PipelineCtx): string {
  if (ctx.documentMediaType) return ctx.documentMediaType;
  const ext = extname(ctx.documentPath ?? "").toLowerCase();
  if (ext === ".pdf") return "application/pdf";
  if (ext === ".docx") return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  if (ext === ".md" || ext === ".markdown") return "text/markdown";
  return "text/plain";
}

async function persistRules(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<void> {
  writeRunJson(ctx, "rules/rules.json", arrayReply(reply, "rules"));
}

async function persistCqs(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<void> {
  writeRunJson(ctx, "cqs/cqs.json", arrayReply(reply, "cqs"));
}

async function persistGlossary(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<void> {
  writeRunJson(ctx, "terminology/glossary.json", arrayReply(reply, "glossary"));
}

async function persistOntology(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<void> {
  writeRunJson(ctx, "ontology/assertions.json", arrayReply(reply, "assertions"));
  const ttl = stringReply(reply, "ttl");
  writeRunText(ctx, "ontology/ontology.ttl", ttl.endsWith("\n") ? ttl : `${ttl}\n`);
}

function cqIdOf(query: JsonRecord): string {
  const cqId = query.cq_id;
  if (typeof cqId !== "string") throw new Error("reply.queries[].cq_id must be a string");
  return cqId;
}

function sparqlTextOf(query: JsonRecord): string {
  const sparql = query.sparql;
  if (typeof sparql !== "string") throw new Error("reply.queries[].sparql must be a string");
  return sparql;
}

function sparqlFileName(cqId: string, counts: Map<string, number>): string {
  const count = (counts.get(cqId) ?? 0) + 1;
  counts.set(cqId, count);
  return count === 1 ? `${cqId}.rq` : `${cqId}-${count}.rq`;
}

function excludedOf(ctx: PipelineCtx, reply: Record<string, unknown>): unknown[] {
  if (Array.isArray(reply.excluded_cqs)) return reply.excluded_cqs;
  const existing = maybeReadText(runPath(ctx, "logs/excluded-cqs.txt"));
  if (!existing) return [];
  const parsed = JSON.parse(existing) as unknown;
  return Array.isArray(parsed) ? parsed : [];
}

export async function persistSparql(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<void> {
  const queries = arrayReply(reply, "queries").map((q) => asRecord(q, "reply.queries[]"));
  const counts = new Map<string, number>();
  const entries = queries.map((query) => writeQueryFile(ctx, query, counts));
  writeRunJson(ctx, "sparql/queries.json", entries);
  writeRunJson(ctx, "logs/excluded-cqs.txt", excludedOf(ctx, reply));
}

function writeQueryFile(ctx: PipelineCtx, query: JsonRecord, counts: Map<string, number>): JsonRecord {
  const fileName = sparqlFileName(cqIdOf(query), counts);
  const sparql = sparqlTextOf(query);
  writeRunText(ctx, `sparql/${fileName}`, sparql.endsWith("\n") ? sparql : `${sparql}\n`);
  return { ...query, file: `sparql/${fileName}` };
}

function existingFidelityOffset(ctx: PipelineCtx): number {
  const path = runPath(ctx, "fidelity/fidelity.json");
  if (!existsSync(path)) return 0;
  try {
    return fidelityOffsetOf(JSON.parse(readFileSync(path, "utf-8")) as unknown);
  } catch {
    return 0;
  }
}

function fidelityOffsetOf(value: unknown): number {
  if (typeof value !== "object" || value === null) return 0;
  const findings = (value as { findings?: unknown }).findings;
  if (!Array.isArray(findings)) return 0;
  return findings.reduce((max, finding) => Math.max(max, findingNumberOf(finding)), 0);
}

function findingNumberOf(finding: unknown): number {
  if (typeof finding !== "object" || finding === null) return 0;
  const id = (finding as { finding_id?: unknown }).finding_id;
  const match = typeof id === "string" ? /^FID-(\d+)$/.exec(id) : null;
  return match ? Number(match[1]) : 0;
}

function archiveExistingFidelity(ctx: PipelineCtx, offset: number): void {
  const path = runPath(ctx, "fidelity/fidelity.json");
  if (!existsSync(path)) return;
  writeRunText(ctx, `fidelity/round-${String(offset).padStart(3, "0")}.json`, readFileSync(path, "utf-8"));
}

function renumberFindings(findings: JsonRecord[], offset: number): void {
  findings.forEach((finding, index) => {
    finding.finding_id = `FID-${String(offset + index + 1).padStart(3, "0")}`;
  });
}

async function persistAudit(ctx: PipelineCtx, reply: Record<string, unknown>): Promise<void> {
  if (typeof reply.passed !== "boolean") throw new Error("reply.passed must be a boolean");
  const findings = arrayReply(reply, "findings").map((f) => asRecord(f, "reply.findings[]"));
  writeRunJson(ctx, "logs/audit-candidate.json", { passed: reply.passed, findings });
  await schemaGate(ctx, "schemas/fidelity.schema.json", "logs/audit-candidate.json", "validate-audit-fidelity-candidate");
  const offset = existingFidelityOffset(ctx);
  archiveExistingFidelity(ctx, offset);
  renumberFindings(findings, offset);
  writeRunJson(ctx, "fidelity/fidelity.json", { passed: reply.passed, findings });
}

function gateCheckReferences(logName: string): (ctx: PipelineCtx) => Promise<void> {
  return async (ctx) => { await mustRunPython(ctx, "scripts/check_references.py", [ctx.runDir], logName); };
}

function gateParseTurtle(logName: string): (ctx: PipelineCtx) => Promise<void> {
  return async (ctx) => { await mustRunPython(ctx, "scripts/rdf/parse_turtle.py", [runPath(ctx, "ontology/ontology.ttl")], logName); };
}

export const STAGES: StageDef[] = [
  {
    state: "EXTRACTING_RULES",
    stage: "extract-rules",
    agent: "rule-analyst",
    promptRel: ".pi/prompts/extract-rules.md",
    replyKeys: ["rules"],
    packet: (ctx) => ({
      document_id: ctx.documentId ?? documentStem(ctx),
      normalized_text: normalizedText(ctx),
      source_metadata: { path: ctx.documentPath ?? runPath(ctx, "source-normalized.txt"), media_type: mediaTypeOf(ctx) },
    }),
    persist: persistRules,
    schemaRel: "schemas/rule.schema.json",
    schemaInstanceRel: "rules/rules.json",
    gates: [async (ctx) => { await mustRunPython(ctx, "scripts/review_triage.py", [ctx.runDir], "review-triage"); }],
    artifacts: [["rules", "rules/rules.json"]],
  },
  {
    state: "GENERATING_CQ",
    stage: "generate-cq",
    agent: "cq-designer",
    promptRel: ".pi/prompts/generate-cq.md",
    replyKeys: ["cqs"],
    packet: (ctx) => ({ rules: rulesOf(ctx) }),
    persist: persistCqs,
    schemaRel: "schemas/cq.schema.json",
    schemaInstanceRel: "cqs/cqs.json",
    gates: [gateCheckReferences("check-references-cq")],
    artifacts: [["cqs", "cqs/cqs.json"]],
  },
  {
    state: "DEFINING_TERMS",
    stage: "define-terms",
    agent: "ontology-engineer",
    promptRel: ".pi/prompts/define-terms.md",
    replyKeys: ["glossary"],
    packet: (ctx) => ({ source_text: normalizedText(ctx), rules: rulesOf(ctx), cqs: cqsOf(ctx) }),
    persist: persistGlossary,
    schemaRel: "schemas/glossary.schema.json",
    schemaInstanceRel: "terminology/glossary.json",
    gates: [gateCheckReferences("check-references-terms")],
    artifacts: [["glossary", "terminology/glossary.json"]],
  },
  {
    state: "DESIGNING_ONTOLOGY",
    stage: "design-ontology",
    agent: "ontology-engineer",
    promptRel: ".pi/prompts/design-ontology.md",
    replyKeys: ["assertions", "ttl"],
    packet: (ctx) => ({ run_id: String(ctx.runId), rules: rulesOf(ctx), cqs: cqsOf(ctx), glossary: readRunJson(ctx, "terminology/glossary.json") }),
    persist: persistOntology,
    schemaRel: "schemas/axiom.schema.json",
    schemaInstanceRel: "ontology/assertions.json",
    gates: [
      async (ctx) => { await mustRunPython(ctx, "scripts/check_provenance.py", [ctx.runDir], "check-provenance"); },
      gateParseTurtle("parse-turtle-design"),
    ],
    artifacts: [["assertions", "ontology/assertions.json"], ["ontology_ttl", "ontology/ontology.ttl"]],
  },
  {
    state: "GENERATING_SPARQL",
    stage: "generate-sparql",
    agent: "query-engineer",
    promptRel: ".pi/prompts/generate-sparql.md",
    replyKeys: ["queries", "excluded_cqs"],
    requiredKeys: ["queries"],
    packet: (ctx) => ({ run_id: String(ctx.runId), cqs: cqsOf(ctx), ontology_ttl: readRunText(ctx, "ontology/ontology.ttl") }),
    persist: persistSparql,
    gates: [
      gateParseTurtle("parse-turtle-sparql-stage"),
      async (ctx) => { await mustRunPython(ctx, "scripts/rdf/check_sparql.py", [ctx.runDir], "check-sparql"); },
    ],
    artifacts: [["queries", "sparql/queries.json"]],
  },
  {
    state: "AUDITING_FIDELITY",
    stage: "audit-fidelity",
    agent: "fidelity-auditor",
    promptRel: ".pi/prompts/audit-fidelity.md",
    replyKeys: ["passed", "findings"],
    packet: (ctx) => ({
      run_id: String(ctx.runId),
      rules: rulesOf(ctx),
      source_text: normalizedText(ctx),
      assertions: readRunJson(ctx, "ontology/assertions.json"),
      ontology_ttl: readRunText(ctx, "ontology/ontology.ttl"),
    }),
    persist: persistAudit,
    schemaRel: "schemas/fidelity.schema.json",
    schemaInstanceRel: "fidelity/fidelity.json",
    gates: [],
    artifacts: [["fidelity", "fidelity/fidelity.json"]],
  },
];

export function stageDefFor(state: PipelineState): StageDef {
  const def = STAGES.find((entry) => entry.state === state);
  if (!def) throw new Error(`no LLM stage registered for state ${state}`);
  return def;
}

export function repairStageDef(contract: string): StageDef {
  const byContract: Record<string, PipelineState> = { rules: "EXTRACTING_RULES", cqs: "GENERATING_CQ", glossary: "DEFINING_TERMS", queries: "GENERATING_SPARQL" };
  const state = byContract[contract];
  if (!state) throw new Error(`no full-artifact stage for repair contract ${contract}`);
  return stageDefFor(state);
}
