import type { Manifest, PipelineState } from "../../cli/types.js";

export interface Project {
  project_id: string;
  name: string;
  description: string;
  documents: string[];
  run_ids: string[];
  created_at: string;
}

export interface RunSummary {
  run_id: string;
  status: PipelineState;
  current_stage: string;
  approval_status: string;
  attempts: number;
  max_attempts: number;
  audit_attempts: number;
  artifact_keys: string[];
}

export interface ArtifactCounts {
  rules: number | null;
  cqs: number | null;
  glossary: number | null;
  axioms: number | null;
  validation_passed: boolean | null;
  fidelity_passed: boolean | null;
}

export interface ProjectSummary {
  project: Project;
  runs: RunSummary[];
  counts: ArtifactCounts | null;
}

export interface RunChat {
  messages: ChatMessage[];
  proposals: ProposalRecord[];
}

export interface ChatMessage {
  ts: string; role: string; kind: string; text?: string; proposal_id?: string;
  result?: string; iteration?: string | number; passed?: boolean; summary?: string;
}

export interface ProposalRecord {
  proposal_id: string; status: string; instruction: string; summary: string; target: string; result?: string;
}

export interface ImportRecord {
  import_id: string;
  project_id: string;
  filename: string;
  note: string;
  created_at: string;
}

export interface ImportDiff {
  added: string[];
  removed: string[];
}

export interface ImportDiffResult {
  import: ImportRecord;
  run_id: string;
  diff: { classes: ImportDiff; properties: ImportDiff; axiom_count: { before: number; after: number } };
}

export interface AnalysisFinding { kind: string; severity: string; summary: string; detail: string }

export interface AnalysisResult {
  created_at: string;
  run_id: string;
  model: string;
  findings: AnalysisFinding[];
}

export interface RunDetail {
  manifest: Manifest;
  events: Record<string, unknown>[];
  active: boolean;
  counts: ArtifactCounts | null;
  project_id: string;
}

export interface JudgmentQuestion {
  ambiguity_id?: string;
  question: string;
  interpretations?: string[];
  impact?: string;
  required_for_design?: boolean;
}

export interface ReviewItem {
  item_id: string;
  summary?: string;
  status?: string;
  judgment_questions: JudgmentQuestion[];
}

export interface ReviewData {
  run_id?: string;
  approved_at?: string | null;
  items: ReviewItem[];
}

export interface ChangeSet {
  change_set_id: string;
  project_id: string;
  run_id: string;
  proposal_id: string;
  title: string;
  description: string;
  status: "applied" | "rejected" | "failed";
  validation: { iteration: number | null; passed: boolean | null };
  affected: string[];
  issue_ids: string[];
  created_at: string;
}

export interface ChangeSetSummary { changeSet: ChangeSet; projectName: string }

export interface ChangeSetDetail extends ChangeSetSummary {
  runDir: string;
  families: string[];
}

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

export interface VersionSummary { version: Version; projectName: string }

export interface VersionDetail extends VersionSummary {}

export interface Issue {
  issue_id: string;
  project_id: string;
  category: string;
  severity: string;
  status: string;
  title: string;
  description: string;
  source: { kind: string; ref_id: string; run_id: string | null };
  evidence: { run_id: string; document: string; citation: string }[];
  affected: { kind: string; id: string }[];
  created_at: string;
  updated_at: string;
  history: { ts: string; status: string; by: string }[];
}

export interface IssueEvidenceView {
  run_id: string;
  document: string;
  citation: string;
  matched: boolean;
  context_before: string;
  context_after: string;
}

export interface IssueDetail {
  issue: Issue;
  evidence: IssueEvidenceView[];
}

export interface Settings {
  baseUrl: string | null;
  model: string | null;
  contextWindow: number | null;
  thinking: string | null;
  timeoutMs: number | null;
}

export interface DeriveResult {
  created: number;
  updated: number;
  skipped: number;
  pruned: number;
  transitions: { applied: number; verified: number };
}

function errorText(body: unknown, status: number): string {
  const message = body !== null && typeof body === "object" && typeof (body as { error?: unknown }).error === "string"
    ? (body as { error: string }).error
    : "";
  return message === "" ? `リクエストが失敗しました (${status})` : message;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const text = await response.text();
  const body: unknown = text === "" ? null : JSON.parse(text);
  if (!response.ok) throw new Error(errorText(body, response.status));
  return body as T;
}

function postJson<T>(url: string, body: unknown): Promise<T> {
  return requestJson<T>(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

export const api = {
  listRuns: () => requestJson<RunSummary[]>("/api/runs"),
  runDetail: (runId: string) => requestJson<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`),
  chat: (runId: string) => requestJson<RunChat>(`/api/runs/${encodeURIComponent(runId)}/chat`),
  sendChat: (runId: string, message: string) => postJson<Record<string, unknown>>(`/api/runs/${encodeURIComponent(runId)}/chat`, { message }),
  applyProposal: (runId: string, pid: string) => postJson<Record<string, unknown>>(`/api/runs/${encodeURIComponent(runId)}/chat/proposals/${encodeURIComponent(pid)}/apply`, {}),
  rejectProposal: (runId: string, pid: string) => postJson<Record<string, unknown>>(`/api/runs/${encodeURIComponent(runId)}/chat/proposals/${encodeURIComponent(pid)}/reject`, {}),
  resumeRun: (runId: string) => postJson<{ runId: string }>(`/api/runs/${encodeURIComponent(runId)}/resume`, {}),
  reportRun: (runId: string) => postJson<{ runId: string }>(`/api/runs/${encodeURIComponent(runId)}/report`, {}),
  approveRun: (runId: string, answers: string[]) => postJson<{ runId: string }>(`/api/runs/${encodeURIComponent(runId)}/approve`, { answers }),
  listProjects: () => requestJson<ProjectSummary[]>("/api/projects"),
  project: (projectId: string) => requestJson<ProjectSummary>(`/api/projects/${encodeURIComponent(projectId)}`),
  createProject: (body: Record<string, unknown>) => postJson<{ projectId: string; runId: string }>("/api/projects", body),
  loadReview: async (runId: string): Promise<ReviewData | null> => {
    const response = await fetch(artifactUrl(runId, "review"));
    if (response.status === 404) return null;
    const data = await response.json() as { items?: unknown };
    if (!Array.isArray(data.items)) return null;
    return data as ReviewData;
  },
  listAllIssues: () => requestJson<Issue[]>("/api/issues"),
  listProjectIssues: (projectId: string) => requestJson<Issue[]>(`/api/projects/${encodeURIComponent(projectId)}/issues`),
  deriveIssues: (projectId: string) => postJson<DeriveResult>(`/api/projects/${encodeURIComponent(projectId)}/issues/derive`, {}),
  getSettings: () => requestJson<Settings>("/api/settings"),
  saveSettings: (body: Record<string, unknown>) => postJson<Settings>("/api/settings", body),
  createIssue: (projectId: string, body: Record<string, unknown>) => postJson<{ issue_id: string }>(`/api/projects/${encodeURIComponent(projectId)}/issues`, body),
  issue: (projectId: string, issueId: string) => requestJson<IssueDetail>(`/api/projects/${encodeURIComponent(projectId)}/issues/${encodeURIComponent(issueId)}`),
  setIssueStatus: (projectId: string, issueId: string, status: string) => postJson<{ status: string }>(`/api/projects/${encodeURIComponent(projectId)}/issues/${encodeURIComponent(issueId)}/status`, { status }),
  listChangeSets: () => requestJson<ChangeSetSummary[]>("/api/changesets"),
  changeSet: (id: string) => requestJson<ChangeSetDetail>(`/api/changesets/${encodeURIComponent(id)}`),
  changeSetFile: (id: string, family: string, side: "before" | "after") => requestText(`/api/changesets/${encodeURIComponent(id)}/files/${family}/${side}`),
  linkChangeSetIssues: (id: string, issueIds: string[]) => postJson<ChangeSet>(`/api/changesets/${encodeURIComponent(id)}/issues`, { issue_ids: issueIds }),
  listAllVersions: () => requestJson<VersionSummary[]>("/api/versions"),
  projectVersions: (projectId: string) => requestJson<Version[]>(`/api/projects/${encodeURIComponent(projectId)}/versions`),
  version: (versionId: string) => requestJson<VersionDetail>(`/api/versions/${encodeURIComponent(versionId)}`),
  versionFile: (versionId: string, family: string) => requestText(`/api/versions/${encodeURIComponent(versionId)}/files/${family}`),
  createVersion: (projectId: string, body: Record<string, unknown>) => postJson<Version>(`/api/projects/${encodeURIComponent(projectId)}/versions`, body),
  listImports: (projectId: string) => requestJson<ImportRecord[]>(`/api/projects/${encodeURIComponent(projectId)}/imports`),
  createImport: (projectId: string, body: { filename: string; contentBase64: string; note?: string }) => postJson<{ import_id: string }>(`/api/projects/${encodeURIComponent(projectId)}/imports`, body),
  importDiff: (projectId: string, importId: string, runId: string) => requestJson<ImportDiffResult>(`/api/projects/${encodeURIComponent(projectId)}/imports/${encodeURIComponent(importId)}/diff?run_id=${encodeURIComponent(runId)}`),
  importAnalysis: (projectId: string, importId: string) => requestJson<{ analysis: AnalysisResult | null }>(`/api/projects/${encodeURIComponent(projectId)}/imports/${encodeURIComponent(importId)}/analysis`),
  runImportAnalysis: (projectId: string, importId: string, runId: string) => postJson<{ analysis: AnalysisResult }>(`/api/projects/${encodeURIComponent(projectId)}/imports/${encodeURIComponent(importId)}/analyze`, { run_id: runId }),
  importIssue: (projectId: string, importId: string, body: { uri: string; direction: "added" | "removed" }) => postJson<{ issue_id: string }>(`/api/projects/${encodeURIComponent(projectId)}/imports/${encodeURIComponent(importId)}/issues`, body),
};

async function requestText(url: string): Promise<string> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`リクエストが失敗しました (${response.status})`);
  return response.text();
}

export function artifactUrl(runId: string, key: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/artifact/${key}`;
}