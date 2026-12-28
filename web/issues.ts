import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { asRecord, asString } from "../cli/types.js";

export const ISSUE_CATEGORIES = [
  "MISSING_KNOWLEDGE", "INCORRECT_KNOWLEDGE", "AMBIGUOUS_KNOWLEDGE", "SOURCE_MISMATCH",
  "UNANSWERABLE_QUESTION", "STRUCTURAL_PROBLEM", "EXTERNAL_FINDING", "PROVENANCE_PROBLEM",
] as const;
export type IssueCategory = (typeof ISSUE_CATEGORIES)[number];

export const ISSUE_STATUSES = [
  "OPEN", "INVESTIGATING", "NEEDS_DECISION", "PROPOSED", "APPLIED", "VERIFIED", "DEFERRED", "ACCEPTED",
] as const;
export type IssueStatus = (typeof ISSUE_STATUSES)[number];

export const ISSUE_SEVERITIES = ["high", "medium", "low"] as const;
export type IssueSeverity = (typeof ISSUE_SEVERITIES)[number];

export interface IssueEvidence {
  run_id: string;
  document: string;
  citation: string;
}

export interface IssueAffected {
  kind: string;
  id: string;
}

export interface IssueHistoryEntry {
  ts: string;
  status: IssueStatus;
  by: string;
}

export interface Issue {
  issue_id: string;
  project_id: string;
  category: IssueCategory;
  severity: IssueSeverity;
  status: IssueStatus;
  title: string;
  description: string;
  source: { kind: string; ref_id: string; run_id: string | null };
  evidence: IssueEvidence[];
  affected: IssueAffected[];
  created_at: string;
  updated_at: string;
  history: IssueHistoryEntry[];
}

export function issuesDir(projectsDir: string, projectId: string): string {
  return join(projectsDir, projectId, "issues");
}

export function issueFile(projectsDir: string, projectId: string, issueId: string): string {
  return join(issuesDir(projectsDir, projectId), `${issueId}.json`);
}

export function parseIssue(value: unknown): Issue {
  const record = asRecord(value, "issue");
  const source = asRecord(record.source, "issue.source");
  return {
    issue_id: asString(record.issue_id, "issue.issue_id"),
    project_id: asString(record.project_id, "issue.project_id"),
    category: asCategory(record.category),
    severity: asSeverity(record.severity),
    status: asStatus(record.status),
    title: asString(record.title, "issue.title"),
    description: asString(record.description, "issue.description"),
    source: {
      kind: asString(source.kind, "issue.source.kind"),
      ref_id: asString(source.ref_id, "issue.source.ref_id"),
      run_id: typeof source.run_id === "string" ? source.run_id : null,
    },
    evidence: Array.isArray(record.evidence) ? record.evidence.map(parseEvidence) : [],
    affected: Array.isArray(record.affected) ? record.affected.map(parseAffected) : [],
    created_at: asString(record.created_at, "issue.created_at"),
    updated_at: asString(record.updated_at, "issue.updated_at"),
    history: Array.isArray(record.history) ? record.history.map(parseHistory) : [],
  };
}

function asCategory(value: unknown): IssueCategory {
  const category = ISSUE_CATEGORIES.find((item) => item === value);
  if (!category) throw new Error(`invalid issue category: ${String(value)}`);
  return category;
}

function asSeverity(value: unknown): IssueSeverity {
  const severity = ISSUE_SEVERITIES.find((item) => item === value);
  if (!severity) throw new Error(`invalid issue severity: ${String(value)}`);
  return severity;
}

function asStatus(value: unknown): IssueStatus {
  const status = ISSUE_STATUSES.find((item) => item === value);
  if (!status) throw new Error(`invalid issue status: ${String(value)}`);
  return status;
}

function parseEvidence(value: unknown): IssueEvidence {
  const record = asRecord(value, "issue.evidence");
  return { run_id: asString(record.run_id, "evidence.run_id"), document: asString(record.document, "evidence.document"), citation: asString(record.citation, "evidence.citation") };
}

function parseAffected(value: unknown): IssueAffected {
  const record = asRecord(value, "issue.affected");
  return { kind: asString(record.kind, "affected.kind"), id: asString(record.id, "affected.id") };
}

function parseHistory(value: unknown): IssueHistoryEntry {
  const record = asRecord(value, "issue.history");
  return { ts: asString(record.ts, "history.ts"), status: asStatus(record.status), by: asString(record.by, "history.by") };
}

export function listIssues(projectsDir: string, projectId: string): Issue[] {
  const dir = issuesDir(projectsDir, projectId);
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((name) => name.endsWith(".json"))
    .map((name) => readIssueFile(join(dir, name)))
    .filter((issue): issue is Issue => issue !== null)
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

function readIssueFile(path: string): Issue | null {
  try {
    return parseIssue(JSON.parse(readFileSync(path, "utf-8")) as unknown);
  } catch {
    return null;
  }
}

export function readIssue(projectsDir: string, projectId: string, issueId: string): Issue | null {
  try {
    return parseIssue(JSON.parse(readFileSync(issueFile(projectsDir, projectId, issueId), "utf-8")) as unknown);
  } catch {
    return null;
  }
}

export function writeIssue(projectsDir: string, issue: Issue): void {
  mkdirSync(issuesDir(projectsDir, issue.project_id), { recursive: true });
  const path = issueFile(projectsDir, issue.project_id, issue.issue_id);
  writeFileSync(`${path}.tmp`, `${JSON.stringify(issue, null, 2)}\n`);
  renameSync(`${path}.tmp`, path);
}

export function allocateUserIssueId(projectsDir: string, projectId: string): string {
  const dir = issuesDir(projectsDir, projectId);
  const taken = new Set(existsSync(dir) ? readdirSync(dir) : []);
  let next = 1;
  while (taken.has(`ISSUE-U-${String(next).padStart(3, "0")}.json`)) next += 1;
  return `ISSUE-U-${String(next).padStart(3, "0")}`;
}