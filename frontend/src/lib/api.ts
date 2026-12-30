import type { ActionOutcome, Thread, ThreadDetail } from "../types/chat";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    throw new Error(`API ${response.status}: ${await response.text()}`);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json();
}

export const api = {
  listThreads: () => request<Thread[]>("/api/threads"),
  createThread: (title = "New Chat") =>
    request<Thread>("/api/threads", { method: "POST", body: JSON.stringify({ title }) }),
  deleteThread: (id: string) => request<void>(`/api/threads/${id}`, { method: "DELETE" }),
  getThread: (id: string) => request<ThreadDetail>(`/api/threads/${id}`),
  startRun: (threadId: string, message: string) =>
    request<{ run_id: string; thread_id: string; events_url: string }>(`/api/threads/${threadId}/runs`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  cancelRun: (runId: string) => request<void>(`/api/runs/${runId}/cancel`, { method: "POST" }),
  submitAction: (threadId: string, body: unknown) =>
    request<ActionOutcome>(`/api/threads/${threadId}/actions`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  uploadDocument: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch("/api/documents", { method: "POST", body: form });
    if (!response.ok) {
      throw new Error(`API ${response.status}: ${await response.text()}`);
    }
    return response.json() as Promise<{ run_id: string; state: string; run_dir: string }>;
  },
};
