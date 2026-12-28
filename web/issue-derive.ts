import { existsSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { listIssues, writeIssue, type Issue, type IssueCategory, type IssueSeverity } from "./issues.js";

const FIDELITY_CATEGORY: Record<string, IssueCategory> = {
  coverage_gap: "MISSING_KNOWLEDGE",
  semantic_weakening: "INCORRECT_KNOWLEDGE",
  over_generalization: "INCORRECT_KNOWLEDGE",
  evidence_gap: "PROVENANCE_PROBLEM",
  unsupported_axiom: "PROVENANCE_PROBLEM",
};

const FIDELITY_SEVERITY: Record<string, IssueSeverity> = {
  coverage_gap: "high",
  semantic_weakening: "high",
  over_generalization: "medium",
  evidence_gap: "medium",
  unsupported_axiom: "high",
};

const VALIDATION_CATEGORY: Record<string, IssueCategory> = {
  CQ_UNANSWERED: "UNANSWERABLE_QUESTION",
  SYNTAX_ERROR: "STRUCTURAL_PROBLEM",
  STRUCTURE_CONSTRAINT_VIOLATION: "STRUCTURAL_PROBLEM",
  COLUMN_MISMATCH: "STRUCTURAL_PROBLEM",
  RESULT_TYPE_MISMATCH: "STRUCTURAL_PROBLEM",
  FIDELITY_VIOLATION: "SOURCE_MISMATCH",
  ASSERTION_FAILED: "INCORRECT_KNOWLEDGE",
};

export interface DeriveResult { created: number; updated: number; skipped: number; pruned: number }

interface CitationMap { byRule: Map<string, string[]>; byEvidenceId: Map<string, string> }

export function deriveIssuesForRun(projectsDir: string, projectId: string, runDir: string, runId: string, documentName: string): DeriveResult {
  if (!existsSync(runDir)) return { created: 0, updated: 0, skipped: 0, pruned: 0 };
  const existing = new Map(listIssues(projectsDir, projectId).map((issue) => [issue.issue_id, issue]));
  const citations = readCitationMap(runDir);
  const fidelity = fidelityIssues(runDir, projectId, runId, documentName, citations);
  const validation = validationIssues(runDir, projectId, runId);
  const result = upsertAll(projectsDir, [...fidelity.issues, ...validation.issues], existing);
  result.skipped = fidelity.skipped + validation.skipped;
  result.pruned = pruneStaleDerived(projectsDir, projectId, runId, new Set([...fidelity.issues, ...validation.issues].map((issue) => issue.issue_id)));
  return result;
}

function pruneStaleDerived(projectsDir: string, projectId: string, runId: string, live: Set<string>): number {
  const dir = join(projectsDir, projectId, "issues");
  if (!existsSync(dir)) return 0;
  const prefix = `ISSUE-${runId.replace(/^RUN-/, "")}-`;
  const stale = readdirSync(dir).filter((name) => name.startsWith(prefix) && !live.has(name.slice(0, -".json".length)));
  for (const name of stale) rmSync(join(dir, name));
  return stale.length;
}

function readJsonFile(path: string): unknown {
  try {
    return JSON.parse(readFileSync(path, "utf-8")) as unknown;
  } catch {
    return undefined;
  }
}

function readCitationMap(runDir: string): CitationMap {
  const byEvidenceId = new Map<string, string>();
  const assertions = readJsonFile(join(runDir, "ontology", "assertions.json"));
  if (Array.isArray(assertions)) {
    for (const axiom of assertions) {
      const evidence = axiom !== null && typeof axiom === "object" ? (axiom as { evidence?: unknown }).evidence : undefined;
      if (!Array.isArray(evidence)) continue;
      for (const entry of evidence) {
        if (entry !== null && typeof entry === "object" && typeof (entry as { evidence_id?: unknown }).evidence_id === "string" && typeof (entry as { citation?: unknown }).citation === "string") {
          byEvidenceId.set((entry as { evidence_id: string }).evidence_id, (entry as { citation: string }).citation);
        }
      }
    }
  }
  const byRule = new Map<string, string[]>();
  const rules = readJsonFile(join(runDir, "rules", "rules.json"));
  if (Array.isArray(rules)) {
    for (const rule of rules) {
      if (rule === null || typeof rule !== "object") continue;
      const record = rule as { rule_id?: unknown; evidence_ids?: unknown };
      if (typeof record.rule_id !== "string" || !Array.isArray(record.evidence_ids)) continue;
      byRule.set(record.rule_id, record.evidence_ids.filter((id): id is string => typeof id === "string"));
    }
  }
  return { byRule, byEvidenceId };
}

interface DerivedBatch { issues: Issue[]; skipped: number }

function fidelityIssues(runDir: string, projectId: string, runId: string, documentName: string, citations: CitationMap): DerivedBatch {
  const fidelity = readJsonFile(join(runDir, "fidelity", "fidelity.json")) as { findings?: unknown } | undefined;
  if (fidelity === undefined || !Array.isArray(fidelity.findings)) return { issues: [], skipped: 0 };
  const runSuffix = runId.replace(/^RUN-/, "");
  const now = new Date().toISOString();
  const issues: Issue[] = [];
  let skipped = 0;
  for (const finding of fidelity.findings) {
    const issue = fidelityIssue(finding, projectId, runId, runSuffix, documentName, citations, now);
    if (issue === null) skipped += 1;
    else issues.push(issue);
  }
  return { issues, skipped };
}

function fidelityIssue(finding: unknown, projectId: string, runId: string, runSuffix: string, documentName: string, citations: CitationMap, now: string): Issue | null {
  if (finding === null || typeof finding !== "object") return null;
  const record = finding as { finding_id?: unknown; kind?: unknown; detail?: unknown; affected_artifact?: unknown };
  const category = FIDELITY_CATEGORY[String(record.kind)];
  if (category === undefined || typeof record.finding_id !== "string") return null;
  const detail = typeof record.detail === "string" ? record.detail : "";
  return {
    issue_id: `ISSUE-${runSuffix}-${record.finding_id}`,
    project_id: projectId,
    category,
    severity: FIDELITY_SEVERITY[String(record.kind)] ?? "medium",
    status: "OPEN",
    title: titleFrom(detail, String(record.finding_id)),
    description: detail,
    source: { kind: "FIDELITY", ref_id: record.finding_id, run_id: runId },
    evidence: evidenceCitations(detail, citations, runId, documentName),
    affected: affectedOf(record.affected_artifact),
    created_at: now,
    updated_at: now,
    history: [{ ts: now, status: "OPEN", by: "system" }],
  };
}

function titleFrom(detail: string, refId: string): string {
  const first = detail.split("。")[0] ?? detail;
  if (first.length <= 48) return first === "" ? `忠実性監査所見 ${refId}` : first;
  const boundary = Math.max(first.lastIndexOf("」", 48), first.lastIndexOf("、", 48));
  const cut = boundary >= 40 ? boundary + 1 : 48;
  return `${first.slice(0, cut)}…`;
}

function affectedOf(value: unknown): { kind: string; id: string }[] {
  if (value === null || typeof value !== "object") return [];
  const record = value as { type?: unknown; id?: unknown };
  if (typeof record.type !== "string" || typeof record.id !== "string") return [];
  return [{ kind: record.type, id: record.id }];
}

function evidenceCitations(detail: string, citations: CitationMap, runId: string, documentName: string): { run_id: string; document: string; citation: string }[] {
  const ruleIds = [...new Set(detail.match(/BR-\d+/g) ?? [])];
  const seen = new Set<string>();
  const evidence: { run_id: string; document: string; citation: string }[] = [];
  for (const ruleId of ruleIds) {
    for (const evidenceId of citations.byRule.get(ruleId) ?? []) {
      const citation = citations.byEvidenceId.get(evidenceId);
      if (citation === undefined || seen.has(citation)) continue;
      seen.add(citation);
      evidence.push({ run_id: runId, document: documentName, citation });
    }
  }
  return evidence;
}

function validationIssues(runDir: string, projectId: string, runId: string): DerivedBatch {
  const validation = readJsonFile(join(runDir, "validation", "final", "validation.json")) as { results?: unknown } | undefined;
  if (validation === undefined || !Array.isArray(validation.results)) return { issues: [], skipped: 0 };
  const runSuffix = runId.replace(/^RUN-/, "");
  const now = new Date().toISOString();
  const issues: Issue[] = [];
  let skipped = 0;
  for (const result of validation.results) {
    const status = result !== null && typeof result === "object" ? (result as { status?: unknown }).status : undefined;
    if (status === "PASSED") continue;
    const issue = validationIssue(result, projectId, runId, runSuffix, now);
    if (issue === null) skipped += 1;
    else issues.push(issue);
  }
  return { issues, skipped };
}

function validationIssue(result: unknown, projectId: string, runId: string, runSuffix: string, now: string): Issue | null {
  if (result === null || typeof result !== "object") return null;
  const record = result as { validation_id?: unknown; failure_type?: unknown; status?: unknown; target_id?: unknown; details?: unknown };
  const category = VALIDATION_CATEGORY[String(record.failure_type)];
  if (category === undefined || typeof record.validation_id !== "string") return null;
  const target = typeof record.target_id === "string" ? record.target_id : "unknown";
  return {
    issue_id: `ISSUE-${runSuffix}-${record.validation_id}`,
    project_id: projectId,
    category,
    severity: "medium",
    status: "OPEN",
    title: `${String(record.failure_type)}: ${target}`,
    description: JSON.stringify(record.details ?? {}, null, 2),
    source: { kind: "VALIDATION", ref_id: record.validation_id, run_id: runId },
    evidence: [],
    affected: [{ kind: "VALIDATION_TARGET", id: target }],
    created_at: now,
    updated_at: now,
    history: [{ ts: now, status: "OPEN", by: "system" }],
  };
}

function upsertAll(projectsDir: string, candidates: Issue[], existing: Map<string, Issue>): DeriveResult {
  const result: DeriveResult = { created: 0, updated: 0, skipped: 0, pruned: 0 };
  for (const candidate of candidates) {
    const previous = existing.get(candidate.issue_id);
    if (previous === undefined) {
      writeIssue(projectsDir, candidate);
      result.created += 1;
      continue;
    }
    const merged = { ...candidate, status: previous.status, created_at: previous.created_at, history: previous.history };
    if (isSameDerived(merged, previous)) continue;
    writeIssue(projectsDir, merged);
    result.updated += 1;
  }
  return result;
}

function isSameDerived(next: Issue, previous: Issue): boolean {
  const strip = (issue: Issue) => JSON.stringify({ ...issue, updated_at: "" });
  return strip(next) === strip(previous);
}