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

export interface RunDetail {
  manifest: Manifest;
  events: Record<string, unknown>[];
  active: boolean;
  counts: ArtifactCounts | null;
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
};

export function artifactUrl(runId: string, key: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/artifact/${key}`;
}