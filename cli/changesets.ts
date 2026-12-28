import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { asRecord, asString } from "../cli/types.js";

export const CHANGESET_FILES: Record<string, { snapshotFamily: string; rel: string; label: string }> = {
  rules: { snapshotFamily: "rules", rel: "rules/rules.json", label: "業務ルール" },
  cqs: { snapshotFamily: "cqs", rel: "cqs/cqs.json", label: "業務上の質問" },
  glossary: { snapshotFamily: "terminology", rel: "terminology/glossary.json", label: "用語" },
  ontology: { snapshotFamily: "ontology", rel: "ontology/ontology.ttl", label: "オントロジー (TTL)" },
  queries: { snapshotFamily: "sparql", rel: "sparql/queries.json", label: "質問への回答方法" },
};

const SNAPSHOT_FAMILIES = ["rules", "cqs", "terminology", "ontology", "sparql"];

export type ChangeSetStatus = "applied" | "rejected" | "failed";

export interface ChangeSet {
  change_set_id: string;
  project_id: string;
  run_id: string;
  proposal_id: string;
  title: string;
  description: string;
  status: ChangeSetStatus;
  validation: { iteration: number | null; passed: boolean | null };
  affected: string[];
  issue_ids: string[];
  created_at: string;
}

export function changesetsDir(runDir: string): string {
  return join(runDir, "chat", "changesets");
}

function changesetFile(runDir: string, changeSetId: string): string {
  return join(changesetsDir(runDir), `${changeSetId}.json`);
}

export const CHANGESET_ID_RE = /^CS-[A-Za-z0-9-]+$/;

export function parseChangeSet(value: unknown): ChangeSet {
  const record = asRecord(value, "changeset");
  const validation = asRecord(record.validation ?? {}, "changeset.validation");
  const changeSetId = asString(record.change_set_id, "changeset.change_set_id");
  if (!CHANGESET_ID_RE.test(changeSetId)) throw new Error(`invalid changeset id: ${changeSetId}`);
  return {
    change_set_id: changeSetId,
    project_id: asString(record.project_id, "changeset.project_id"),
    run_id: asString(record.run_id, "changeset.run_id"),
    proposal_id: asString(record.proposal_id, "changeset.proposal_id"),
    title: asString(record.title, "changeset.title"),
    description: asString(record.description, "changeset.description"),
    status: asStatus(record.status),
    validation: {
      iteration: typeof validation.iteration === "number" ? validation.iteration : null,
      passed: typeof validation.passed === "boolean" ? validation.passed : null,
    },
    affected: stringArrayOf(record.affected),
    issue_ids: stringArrayOf(record.issue_ids),
    created_at: asString(record.created_at, "changeset.created_at"),
  };
}

function asStatus(value: unknown): ChangeSetStatus {
  const statuses: readonly ChangeSetStatus[] = ["applied", "rejected", "failed"];
  const status = statuses.find((item) => item === value);
  if (!status) throw new Error(`invalid changeset status: ${String(value)}`);
  return status;
}

function stringArrayOf(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

export function readChangeSet(runDir: string, changeSetId: string): ChangeSet | null {
  try {
    return parseChangeSet(JSON.parse(readFileSync(changesetFile(runDir, changeSetId), "utf-8")) as unknown);
  } catch {
    return null;
  }
}

export function listChangeSetsInRun(runDir: string): ChangeSet[] {
  const dir = changesetsDir(runDir);
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((name) => name.endsWith(".json"))
    .map((name) => readChangeSet(runDir, name.slice(0, -".json".length)))
    .filter((item): item is ChangeSet => item !== null)
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export interface ChangeSetInput {
  projectId: string;
  runId: string;
  proposalId: string;
  title: string;
  description: string;
  status: ChangeSetStatus;
  validation: { iteration: number | null; passed: boolean | null };
  affected: string[];
}

export function createChangeSet(runDir: string, input: ChangeSetInput): ChangeSet {
  const changeSetId = allocateChangeSetId(runDir);
  const changeSet: ChangeSet = {
    change_set_id: changeSetId,
    project_id: input.projectId,
    run_id: input.runId,
    proposal_id: input.proposalId,
    title: input.title,
    description: input.description,
    status: input.status,
    validation: input.validation,
    affected: input.affected,
    issue_ids: [],
    created_at: new Date().toISOString(),
  };
  mkdirSync(join(changesetsDir(runDir), changeSetId), { recursive: true });
  snapshotSide(runDir, join(changesetsDir(runDir), changeSetId, "before"), input.status === "rejected" ? null : join(runDir, "chat", "proposals", input.proposalId, "pre"));
  snapshotSide(runDir, join(changesetsDir(runDir), changeSetId, "after"), null);
  writeFileSync(changesetFile(runDir, changeSetId), `${JSON.stringify(changeSet, null, 2)}\n`);
  return changeSet;
}

function snapshotSide(runDir: string, target: string, source: string | null): void {
  for (const family of SNAPSHOT_FAMILIES) {
    const from = source === null ? runDirFamily(runDir, family) : join(source, family);
    const to = join(target, family);
    if (existsSync(from)) cpSync(from, to, { recursive: true });
    else mkdirSync(to, { recursive: true });
  }
}

function runDirFamily(runDir: string, family: string): string {
  return join(runDir, family);
}

function allocateChangeSetId(runDir: string): string {
  const suffix = asString(readManifestRunId(runDir), "run id").replace(/^RUN-/, "");
  const dir = changesetsDir(runDir);
  const numbers = existsSync(dir) ? readdirSync(dir).flatMap((name) => {
    const match = new RegExp(`^CS-${suffix}-(\\d+)\\.json$`).exec(name);
    return match === null ? [] : [Number(match[1])];
  }) : [];
  return `CS-${suffix}-${String(Math.max(0, ...numbers) + 1).padStart(3, "0")}`;
}

function readManifestRunId(runDir: string): unknown {
  try {
    return (JSON.parse(readFileSync(join(runDir, "manifest.json"), "utf-8")) as { run_id?: unknown }).run_id;
  } catch {
    return null;
  }
}

export function resolveProjectIdForRun(repoRoot: string, runId: string): string {
  const projectsDir = join(repoRoot, "workspace", "projects");
  if (!existsSync(projectsDir)) return "";
  for (const projectId of readdirSync(projectsDir)) {
    try {
      const project = JSON.parse(readFileSync(join(projectsDir, projectId, "project.json"), "utf-8")) as { run_ids?: unknown };
      if (Array.isArray(project.run_ids) && project.run_ids.includes(runId)) return projectId;
    } catch {
      continue;
    }
  }
  return "";
}

export function changesetFilePath(runDir: string, changeSetId: string, side: "before" | "after", family: string): string | null {
  const entry = CHANGESET_FILES[family];
  if (entry === undefined) return null;
  const base = entry.rel.split("/").pop() ?? "";
  const path = join(changesetsDir(runDir), changeSetId, side, entry.snapshotFamily, base);
  return existsSync(path) ? path : null;
}