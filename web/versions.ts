import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { asRecord, asString } from "../cli/types.js";

const FAMILIES = ["rules", "cqs", "terminology", "ontology", "sparql"];

export interface Version {
  version_id: string;
  project_id: string;
  run_id: string;
  created_at: string;
  created_from: "run" | "version";
  source_version_id: string | null;
  note: string;
  validation: { iteration: number | null; passed: boolean | null };
}

export function versionsDir(projectsDir: string, projectId: string): string {
  return join(projectsDir, projectId, "versions");
}

export function versionDir(projectsDir: string, projectId: string, versionId: string): string {
  return join(versionsDir(projectsDir, projectId), versionId);
}

export function versionFile(projectsDir: string, projectId: string, versionId: string): string {
  return join(versionDir(projectsDir, projectId, versionId), "version.json");
}

export function parseVersion(value: unknown): Version {
  const record = asRecord(value, "version");
  const validation = asRecord(record.validation ?? {}, "version.validation");
  return {
    version_id: asString(record.version_id, "version.version_id"),
    project_id: asString(record.project_id, "version.project_id"),
    run_id: asString(record.run_id, "version.run_id"),
    created_at: asString(record.created_at, "version.created_at"),
    created_from: record.created_from === "version" ? "version" : "run",
    source_version_id: typeof record.source_version_id === "string" ? record.source_version_id : null,
    note: typeof record.note === "string" ? record.note : "",
    validation: {
      iteration: typeof validation.iteration === "number" ? validation.iteration : null,
      passed: typeof validation.passed === "boolean" ? validation.passed : null,
    },
  };
}

export function readVersion(projectsDir: string, projectId: string, versionId: string): Version | null {
  try {
    return parseVersion(JSON.parse(readFileSync(versionFile(projectsDir, projectId, versionId), "utf-8")) as unknown);
  } catch {
    return null;
  }
}

export function listVersions(projectsDir: string, projectId: string): Version[] {
  const dir = versionsDir(projectsDir, projectId);
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((name) => name.startsWith("V-"))
    .map((name) => readVersion(projectsDir, projectId, name))
    .filter((version): version is Version => version !== null)
    .sort((a, b) => a.version_id.localeCompare(b.version_id));
}

export function findVersion(projectsDir: string, versionId: string): { projectId: string; version: Version } | null {
  if (!existsSync(projectsDir)) return null;
  for (const projectId of readdirSync(projectsDir)) {
    const version = readVersion(projectsDir, projectId, versionId);
    if (version !== null) return { projectId, version };
  }
  return null;
}

export interface CreateVersionInput {
  projectId: string;
  runId: string;
  createdFrom: "run" | "version";
  sourceVersionId: string | null;
  note: string;
  validation: { iteration: number | null; passed: boolean | null };
}

export function createVersion(projectsDir: string, runDir: string, input: CreateVersionInput): Version {
  const versionId = allocateVersionId(projectsDir, input.projectId);
  const version: Version = {
    version_id: versionId,
    project_id: input.projectId,
    run_id: input.runId,
    created_at: new Date().toISOString(),
    created_from: input.createdFrom,
    source_version_id: input.sourceVersionId,
    note: input.note,
    validation: input.validation,
  };
  const target = versionDir(projectsDir, input.projectId, versionId);
  mkdirSync(join(target, "snapshot"), { recursive: true });
  for (const family of FAMILIES) {
    const from = input.createdFrom === "version" && input.sourceVersionId !== null
      ? join(versionDir(projectsDir, input.projectId, input.sourceVersionId), "snapshot", family)
      : join(runDir, family);
    if (existsSync(from)) cpSync(from, join(target, "snapshot", family), { recursive: true });
  }
  writeFileSync(join(target, "version.json"), `${JSON.stringify(version, null, 2)}\n`);
  return version;
}

export function allocateVersionId(projectsDir: string, projectId: string): string {
  const suffix = projectId.replace(/^PROJ-/, "");
  const dir = versionsDir(projectsDir, projectId);
  const numbers = existsSync(dir) ? readdirSync(dir).flatMap((name) => {
    const match = new RegExp(`^V-${suffix}-(\\d+)$`).exec(name);
    return match === null ? [] : [Number(match[1])];
  }) : [];
  return `V-${suffix}-${String(Math.max(0, ...numbers) + 1).padStart(3, "0")}`;
}

export function versionFilePath(projectsDir: string, projectId: string, versionId: string, family: string): string | null {
  const entry = VERSION_FILE_FAMILIES[family];
  if (entry === undefined) return null;
  const path = join(versionDir(projectsDir, projectId, versionId), "snapshot", entry.dir, entry.base);
  return existsSync(path) ? path : null;
}

const VERSION_FILE_FAMILIES: Record<string, { dir: string; base: string }> = {
  rules: { dir: "rules", base: "rules.json" },
  cqs: { dir: "cqs", base: "cqs.json" },
  glossary: { dir: "terminology", base: "glossary.json" },
  ontology: { dir: "ontology", base: "ontology.ttl" },
  queries: { dir: "sparql", base: "queries.json" },
};

export const VERSION_FAMILY_LABELS: Record<string, string> = {
  rules: "業務ルール",
  cqs: "業務上の質問",
  glossary: "用語",
  ontology: "オントロジー (TTL)",
  queries: "質問への回答方法",
};