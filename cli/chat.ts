import { appendFileSync, cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { mustRunPython, parseReplyObject, readRunJson, readRunText, repoPath, runPath, runPython, runValidationIteration, schemaGate, writeRunJson, type PythonResult } from "./gates.js";
import { arrayReply, persistSparql } from "./stages.js";
import { asRecord, asString, parseManifest, type JsonRecord, type Manifest, type PipelineCtx } from "./types.js";
import { createChangeSet, resolveProjectIdForRun } from "./changesets.js";

export type RevisionTarget = "rules" | "cqs" | "glossary" | "ontology" | "queries";
export const REVISION_TARGETS: RevisionTarget[] = ["rules", "cqs", "glossary", "ontology", "queries"];

export type ProposalStatus = "pending" | "applied" | "failed" | "rejected";

export interface Proposal {
  proposal_id: string;
  status: ProposalStatus;
  created_at: string;
  instruction: string;
  summary: string;
  target: RevisionTarget;
  payload: JsonRecord;
  result?: string;
}

const CHAT_REPLY_KEYS = ["kind", "text", "instruction", "summary", "target", "payload"];
const SNAPSHOT_FAMILIES = ["rules", "cqs", "terminology", "ontology", "sparql"];

function chatDir(ctx: PipelineCtx): string {
  return join(ctx.runDir, "chat");
}

function messagesPath(ctx: PipelineCtx): string {
  return join(chatDir(ctx), "messages.jsonl");
}

function proposalsDir(ctx: PipelineCtx): string {
  return join(chatDir(ctx), "proposals");
}

function proposalPath(ctx: PipelineCtx, proposalId: string): string {
  return join(proposalsDir(ctx), `${proposalId}.json`);
}

export function appendChatEntry(ctx: PipelineCtx, entry: Record<string, unknown>): void {
  mkdirSync(chatDir(ctx), { recursive: true });
  appendFileSync(messagesPath(ctx), `${JSON.stringify({ ts: new Date().toISOString(), ...entry })}\n`, "utf-8");
}

function chatMessageEntries(ctx: PipelineCtx): Record<string, unknown>[] {
  if (!existsSync(messagesPath(ctx))) return [];
  return readFileSync(messagesPath(ctx), "utf-8").split("\n").filter(Boolean).flatMap((line) => {
    try { return [JSON.parse(line) as unknown]; } catch { return []; }
  }).filter((entry): entry is Record<string, unknown> => typeof entry === "object" && entry !== null);
}

function chatManifest(ctx: PipelineCtx): Manifest {
  return parseManifest(readRunJson(ctx, "manifest.json"));
}

function maybeReadRunJson(ctx: PipelineCtx, rel: string): unknown {
  return existsSync(runPath(ctx, rel)) ? readRunJson(ctx, rel) : null;
}

function chatPacket(ctx: PipelineCtx, messageText: string): Record<string, unknown> {
  return {
    run_id: String(ctx.runId),
    status: chatManifest(ctx).status,
    source_text: readRunText(ctx, "source-normalized.txt"),
    rules: readRunJson(ctx, "rules/rules.json"),
    cqs: readRunJson(ctx, "cqs/cqs.json"),
    glossary: readRunJson(ctx, "terminology/glossary.json"),
    assertions: readRunJson(ctx, "ontology/assertions.json"),
    ttl: readRunText(ctx, "ontology/ontology.ttl"),
    queries: readRunJson(ctx, "sparql/queries.json"),
    fidelity: maybeReadRunJson(ctx, "fidelity/fidelity.json"),
    recent_chat: chatMessageEntries(ctx).slice(-20),
    user_message: messageText,
  };
}

function chatUserText(ctx: PipelineCtx, messageText: string): string {
  const promptText = readFileSync(repoPath(ctx, ".pi/prompts/run-chat.md"), "utf-8");
  return `${promptText}\n\n${JSON.stringify(chatPacket(ctx, messageText), null, 2)}`;
}

function nextProposalId(ctx: PipelineCtx): string {
  const dir = proposalsDir(ctx);
  const numbers = existsSync(dir) ? readdirSync(dir).flatMap((name) => /^PROP-(\d+)\.json$/.exec(name)?.[1] ?? []) : [];
  const next = numbers.reduce((max, n) => Math.max(max, Number(n)), 0) + 1;
  return `PROP-${String(next).padStart(3, "0")}`;
}

export function readProposal(ctx: PipelineCtx, proposalId: string): Proposal {
  const path = proposalPath(ctx, proposalId);
  if (!existsSync(path)) throw new Error(`proposal not found: ${proposalId}`);
  return JSON.parse(readFileSync(path, "utf-8")) as Proposal;
}

function writeProposal(ctx: PipelineCtx, proposal: Proposal): void {
  mkdirSync(proposalsDir(ctx), { recursive: true });
  writeFileSync(proposalPath(ctx, proposal.proposal_id), `${JSON.stringify(proposal, null, 2)}\n`, "utf-8");
}

function setProposalStatus(ctx: PipelineCtx, proposalId: string, status: ProposalStatus, result?: string): void {
  const proposal = readProposal(ctx, proposalId);
  writeProposal(ctx, { ...proposal, status, ...(result === undefined ? {} : { result }) });
}

function parseTarget(value: unknown): RevisionTarget {
  if (typeof value === "string" && (REVISION_TARGETS as string[]).includes(value)) return value as RevisionTarget;
  throw new Error(`reply.target must be one of: ${REVISION_TARGETS.join(", ")}`);
}

function answerEntry(reply: Record<string, unknown>): Record<string, unknown> {
  return { role: "assistant", kind: "message", text: asString(reply.text, "reply.text") };
}

function reviseEntry(ctx: PipelineCtx, reply: Record<string, unknown>, instruction: string): Record<string, unknown> {
  const summary = asString(reply.summary, "reply.summary");
  const proposal: Proposal = {
    proposal_id: nextProposalId(ctx),
    status: "pending",
    created_at: new Date().toISOString(),
    instruction,
    summary,
    target: parseTarget(reply.target),
    payload: asRecord(reply.payload, "reply.payload"),
  };
  writeProposal(ctx, proposal);
  return { role: "assistant", kind: "proposal", proposal_id: proposal.proposal_id, summary, target: proposal.target };
}

function chatEntryFromReply(ctx: PipelineCtx, reply: Record<string, unknown>, instruction: string): Record<string, unknown> {
  if (reply.kind === "revise") return reviseEntry(ctx, reply, instruction);
  if (reply.kind === "answer") return answerEntry(reply);
  throw new Error(`reply.kind must be "answer" or "revise"`);
}

export async function chatCommand(ctx: PipelineCtx, messageText: string): Promise<number> {
  appendChatEntry(ctx, { role: "user", kind: "message", text: messageText });
  const raw = await ctx.runAgent({ agent: "run-assistant", stage: "run-chat", userText: chatUserText(ctx, messageText), extraSkills: ["minimal-repair"] });
  const reply = parseReplyObject(ctx, "run-chat", raw, CHAT_REPLY_KEYS, ["kind"]);
  const entry = chatEntryFromReply(ctx, reply, messageText);
  appendChatEntry(ctx, entry);
  console.log(JSON.stringify(entry));
  return 0;
}

function snapshotArtifacts(ctx: PipelineCtx, preDir: string): void {
  mkdirSync(preDir, { recursive: true });
  for (const family of SNAPSHOT_FAMILIES) {
    const source = runPath(ctx, family);
    if (existsSync(source)) cpSync(source, join(preDir, family), { recursive: true });
  }
}

function restoreFamily(ctx: PipelineCtx, preDir: string, family: string): void {
  const target = runPath(ctx, family);
  rmSync(target, { recursive: true, force: true });
  if (existsSync(join(preDir, family))) cpSync(join(preDir, family), target, { recursive: true });
}

function restoreArtifacts(ctx: PipelineCtx, preDir: string): void {
  for (const family of SNAPSHOT_FAMILIES) restoreFamily(ctx, preDir, family);
}

async function replaceArtifact(ctx: PipelineCtx, proposal: Proposal, key: string, fileRel: string, schemaRel: string): Promise<void> {
  writeRunJson(ctx, fileRel, arrayReply(proposal.payload, key));
  await schemaGate(ctx, schemaRel, fileRel, `chat-validate-${proposal.proposal_id}`);
  await mustRunPython(ctx, "scripts/check_references.py", [ctx.runDir], `chat-check-references-${proposal.proposal_id}`);
}

function provenanceErrorLines(result: PythonResult): string[] {
  return result.stderr.split("\n").map((line) => line.trim()).filter((line) => line !== "");
}

async function provenanceBaseline(ctx: PipelineCtx, proposal: Proposal): Promise<string[]> {
  const result = await runPython(ctx, "scripts/check_provenance.py", [ctx.runDir], `chat-provenance-baseline-${proposal.proposal_id}`);
  return provenanceErrorLines(result);
}

// Legacy runs may already fail whole-run gates; a revision only owns errors it introduces.
async function provenanceGate(ctx: PipelineCtx, proposal: Proposal, baseline: string[]): Promise<void> {
  const result = await runPython(ctx, "scripts/check_provenance.py", [ctx.runDir], `chat-check-provenance-${proposal.proposal_id}`);
  if (result.exitCode === 0) return;
  const known = new Set(baseline);
  const fresh = provenanceErrorLines(result).filter((line) => !known.has(line));
  if (fresh.length === 0) return;
  throw new Error(`check_provenance: revision introduced ${fresh.length} new error(s):\n${fresh.join("\n")}`);
}

async function applyOntology(ctx: PipelineCtx, proposal: Proposal): Promise<void> {
  const patchRel = `logs/chat-patch-${proposal.proposal_id}.json`;
  writeRunJson(ctx, patchRel, proposal.payload);
  const baseline = await provenanceBaseline(ctx, proposal);
  await mustRunPython(ctx, "scripts/apply_repair.py", [ctx.runDir, runPath(ctx, patchRel)], `chat-apply-ontology-${proposal.proposal_id}`);
  await provenanceGate(ctx, proposal, baseline);
  await mustRunPython(ctx, "scripts/rdf/parse_turtle.py", [runPath(ctx, "ontology/ontology.ttl")], `chat-parse-turtle-${proposal.proposal_id}`);
}

async function applyQueries(ctx: PipelineCtx, proposal: Proposal): Promise<void> {
  await persistSparql(ctx, proposal.payload);
  await mustRunPython(ctx, "scripts/rdf/parse_turtle.py", [runPath(ctx, "ontology/ontology.ttl")], `chat-parse-turtle-${proposal.proposal_id}`);
  await mustRunPython(ctx, "scripts/rdf/check_sparql.py", [ctx.runDir], `chat-check-sparql-${proposal.proposal_id}`);
}

const TARGET_APPLIERS: Record<RevisionTarget, (ctx: PipelineCtx, proposal: Proposal) => Promise<void>> = {
  rules: (ctx, proposal) => replaceArtifact(ctx, proposal, "rules", "rules/rules.json", "schemas/rule.schema.json"),
  cqs: (ctx, proposal) => replaceArtifact(ctx, proposal, "cqs", "cqs/cqs.json", "schemas/cq.schema.json"),
  glossary: (ctx, proposal) => replaceArtifact(ctx, proposal, "glossary", "terminology/glossary.json", "schemas/glossary.schema.json"),
  ontology: applyOntology,
  queries: applyQueries,
};

async function failProposal(ctx: PipelineCtx, proposal: Proposal, preDir: string, error: unknown): Promise<number> {
  const message = error instanceof Error ? error.message : String(error);
  restoreArtifacts(ctx, preDir);
  setProposalStatus(ctx, proposal.proposal_id, "failed", message);
  appendChatEntry(ctx, { role: "system", kind: "apply", proposal_id: proposal.proposal_id, result: "failed", summary: message });
  recordAppliedChangeSet(ctx, proposal, "failed", { iteration: null, passed: null });
  console.error(message);
  console.log(JSON.stringify({ proposal_id: proposal.proposal_id, status: "failed", error: message }));
  return 1;
}

async function appliedProposal(ctx: PipelineCtx, proposal: Proposal): Promise<number> {
  const run = await runValidationIteration(ctx);
  setProposalStatus(ctx, proposal.proposal_id, "applied");
  appendChatEntry(ctx, { role: "system", kind: "apply", proposal_id: proposal.proposal_id, result: "applied", iteration: run.iteration, passed: run.passed });
  recordAppliedChangeSet(ctx, proposal, "applied", { iteration: Number(run.iteration), passed: run.passed });
  console.log(JSON.stringify({ proposal_id: proposal.proposal_id, status: "applied", iteration: run.iteration, passed: run.passed }));
  return 0;
}

function recordAppliedChangeSet(ctx: PipelineCtx, proposal: Proposal, status: "applied" | "failed", validation: { iteration: number | null; passed: boolean | null }): void {
  createChangeSet(ctx.runDir, {
    projectId: resolveProjectIdForRun(ctx.repoRoot, String(ctx.runId)),
    runId: String(ctx.runId),
    proposalId: proposal.proposal_id,
    title: proposal.summary,
    description: proposal.instruction,
    status,
    validation,
    affected: [proposal.target],
  });
}

export async function applyRevisionCommand(ctx: PipelineCtx, proposalId: string): Promise<number> {
  const proposal = readProposal(ctx, proposalId);
  if (proposal.status !== "pending") throw new Error(`proposal ${proposalId} is not pending (${proposal.status})`);
  const preDir = join(proposalsDir(ctx), proposalId, "pre");
  snapshotArtifacts(ctx, preDir);
  try {
    await TARGET_APPLIERS[proposal.target](ctx, proposal);
  } catch (error) {
    return failProposal(ctx, proposal, preDir, error);
  }
  return appliedProposal(ctx, proposal);
}