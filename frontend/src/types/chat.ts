import type { ReviewItem } from "./agui";

export interface Thread {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export type ArtifactType = "markdown" | "code" | "html";

export interface Artifact {
  id: string;
  title: string;
  type: ArtifactType;
  language: string | null;
  content: string;
  created_at: string;
}

export type SurfaceStatus = "awaiting_input" | "answered";

export interface ChoiceOption {
  label: string;
  value: string;
}

export interface SurfaceState {
  id: string;
  status: SurfaceStatus;
  kind: "choice" | "review" | "manipulation";
  messages: unknown[];
  question: string;
  options: ChoiceOption[];
  items: ReviewItem[] | null;
  answerLabels: string[] | null;
}

export type ChatItem =
  | { kind: "message"; id: string; role: "user" | "assistant"; content: string; streaming?: boolean }
  | { kind: "tool"; id: string; name: string; args?: string; done: boolean }
  | { kind: "question"; id: string };

export type RunStatus = "idle" | "running" | "waiting_input" | "completed" | "error";

export interface ThreadDetail {
  thread: Thread;
  messages: { id: string; role: string; content: string; created_at: string }[];
  runs: { id: string; status: string }[];
  surfaces: {
    id: string;
    run_id: string;
    status: string;
    kind: "choice" | "review" | "manipulation";
    items: ReviewItem[] | null;
    definition: unknown[];
    options: ChoiceOption[];
    question: string;
    answer_labels: string[] | null;
    created_at: string;
  }[];
  artifacts: Artifact[];
}

export interface ActionOutcome {
  duplicate: boolean;
  run_id: string | null;
  thread_id: string;
  events_url: string | null;
}