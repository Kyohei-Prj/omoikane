import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { asRecord, asString } from "../cli/types.js";

export interface ImportRecord {
  import_id: string;
  project_id: string;
  filename: string;
  note: string;
  created_at: string;
}

export function importsDir(projectsDir: string, projectId: string): string {
  return join(projectsDir, projectId, "imports");
}

export function importRecordPath(projectsDir: string, projectId: string, importId: string): string {
  return join(importsDir(projectsDir, projectId), `${importId}.json`);
}

export function importTtlPath(projectsDir: string, projectId: string, importId: string): string {
  return join(importsDir(projectsDir, projectId), `${importId}.ttl`);
}

export function parseImportRecord(value: unknown): ImportRecord {
  const record = asRecord(value, "import");
  return {
    import_id: asString(record.import_id, "import.import_id"),
    project_id: asString(record.project_id, "import.project_id"),
    filename: asString(record.filename, "import.filename"),
    note: typeof record.note === "string" ? record.note : "",
    created_at: asString(record.created_at, "import.created_at"),
  };
}

export function listImports(projectsDir: string, projectId: string): ImportRecord[] {
  const dir = importsDir(projectsDir, projectId);
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((name) => name.endsWith(".json"))
    .map((name) => {
      try {
        return parseImportRecord(JSON.parse(readFileSync(join(dir, name), "utf-8")) as unknown);
      } catch {
        return null;
      }
    })
    .filter((record): record is ImportRecord => record !== null)
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export function readImport(projectsDir: string, projectId: string, importId: string): ImportRecord | null {
  try {
    return parseImportRecord(JSON.parse(readFileSync(importRecordPath(projectsDir, projectId, importId), "utf-8")) as unknown);
  } catch {
    return null;
  }
}

export function allocateImportId(projectsDir: string, projectId: string): string {
  const dir = importsDir(projectsDir, projectId);
  const numbers = existsSync(dir) ? readdirSync(dir).flatMap((name) => {
    const match = /^IMP-(\d+)\.json$/.exec(name);
    return match === null ? [] : [Number(match[1])];
  }) : [];
  return `IMP-${String(Math.max(0, ...numbers) + 1).padStart(3, "0")}`;
}

export function storeImport(projectsDir: string, projectId: string, importId: string, ttlText: string, filename: string, note: string): ImportRecord {
  mkdirSync(importsDir(projectsDir, projectId), { recursive: true });
  const record: ImportRecord = { import_id: importId, project_id: projectId, filename, note, created_at: new Date().toISOString() };
  writeFileSync(importTtlPath(projectsDir, projectId, importId), ttlText);
  writeFileSync(importRecordPath(projectsDir, projectId, importId), `${JSON.stringify(record, null, 2)}\n`);
  return record;
}

export function renameStagedImport(projectsDir: string, projectId: string, importId: string, stagedPath: string): void {
  renameSync(stagedPath, importTtlPath(projectsDir, projectId, importId));
}

export function stagedImportPath(projectsDir: string, projectId: string, importId: string): string {
  return join(importsDir(projectsDir, projectId), `.staged-${importId}.ttl`);
}