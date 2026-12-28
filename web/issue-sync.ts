import { listChangeSetsInRun, type ChangeSet } from "../cli/changesets.js";
import { listIssues, writeIssue, type Issue, type IssueStatus } from "./issues.js";

const ADVANCEABLE: ReadonlySet<string> = new Set(["OPEN", "INVESTIGATING", "NEEDS_DECISION", "PROPOSED", "APPLIED"]);

export interface SyncCounts { applied: number; verified: number }

export function syncIssueStatuses(projectsDir: string, projectId: string, runDirs: string[]): SyncCounts {
  const linked = appliedByIssue(runDirs);
  const counts: SyncCounts = { applied: 0, verified: 0 };
  for (const issue of listIssues(projectsDir, projectId)) {
    const moved = transitionIssue(projectsDir, issue, linked.get(issue.issue_id) ?? []);
    if (moved !== null) counts[moved] += 1;
  }
  return counts;
}

function appliedByIssue(runDirs: string[]): Map<string, ChangeSet[]> {
  const byIssue = new Map<string, ChangeSet[]>();
  for (const changeSet of runDirs.flatMap(listChangeSetsInRun)) {
    if (changeSet.status !== "applied") continue;
    for (const issueId of changeSet.issue_ids) byIssue.set(issueId, [...(byIssue.get(issueId) ?? []), changeSet]);
  }
  return byIssue;
}

function targetStatusOf(status: string, linked: ChangeSet[]): IssueStatus | null {
  if (!ADVANCEABLE.has(status)) return null;
  if (linked.some((changeSet) => changeSet.validation.passed === true)) return "VERIFIED";
  return linked.length > 0 ? "APPLIED" : null;
}

function transitionIssue(projectsDir: string, issue: Issue, linked: ChangeSet[]): "applied" | "verified" | null {
  const target = targetStatusOf(issue.status, linked);
  if (target === null || target === issue.status) return null;
  const changeSet = target === "VERIFIED" ? linked.find((item) => item.validation.passed === true) : linked[0];
  writeIssue(projectsDir, withTransition(issue, target, `changeset:${changeSet?.change_set_id ?? "unknown"}`));
  return target === "VERIFIED" ? "verified" : "applied";
}

function withTransition(issue: Issue, status: IssueStatus, by: string): Issue {
  const now = new Date().toISOString();
  return { ...issue, status, updated_at: now, history: [...issue.history, { ts: now, status, by }] };
}
