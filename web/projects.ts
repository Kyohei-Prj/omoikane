import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { asRecord, asString } from "../cli/types.js";

export const PROJECT_ID_RE = /^PROJ-[A-Za-z0-9-]+$/;

export interface Project {
  project_id: string;
  name: string;
  description: string;
  documents: string[];
  run_ids: string[];
  created_at: string;
}

export function parseProject(value: unknown): Project {
  const record = asRecord(value, "project");
  const runIds = record.run_ids;
  if (!Array.isArray(runIds) || runIds.some((id) => typeof id !== "string")) throw new Error("project.run_ids must be a string array");
  return {
    project_id: asString(record.project_id, "project.project_id"),
    name: asString(record.name, "project.name"),
    description: typeof record.description === "string" ? record.description : "",
    documents: stringArrayOf(record.documents),
    run_ids: runIds as string[],
    created_at: asString(record.created_at, "project.created_at"),
  };
}

function stringArrayOf(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

export function projectFile(projectsDir: string, projectId: string): string {
  return join(projectsDir, projectId, "project.json");
}

export function readProject(projectsDir: string, projectId: string): Project | null {
  try {
    return parseProject(JSON.parse(readFileSync(projectFile(projectsDir, projectId), "utf-8")) as unknown);
  } catch {
    return null;
  }
}

export function listProjects(projectsDir: string): Project[] {
  if (!existsSync(projectsDir)) return [];
  const known = readdirSync(projectsDir).filter((name) => PROJECT_ID_RE.test(name));
  return known.map((name) => readProject(projectsDir, name)).filter((p): p is Project => p !== null)
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
}

export function dateStamp(now = new Date()): string {
  const parts = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")];
  return parts.join("");
}

export function allocateProjectId(projectsDir: string): string {
  const prefix = `PROJ-${dateStamp()}-`;
  const existing = existsSync(projectsDir) ? readdirSync(projectsDir) : [];
  const numbers = existing.flatMap((name) => {
    const match = name.startsWith(prefix) ? Number(name.slice(prefix.length)) : Number.NaN;
    return Number.isInteger(match) ? [match] : [];
  });
  return `${prefix}${String(Math.max(0, ...numbers) + 1).padStart(3, "0")}`;
}

export function writeProject(projectsDir: string, project: Project): void {
  mkdirSync(join(projectsDir, project.project_id), { recursive: true });
  writeFileSync(projectFile(projectsDir, project.project_id), `${JSON.stringify(project, null, 2)}\n`);
}