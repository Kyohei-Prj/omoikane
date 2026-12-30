import type { AguiEvent, ArtifactCreatedValue, A2uiMessageValue } from "../types/agui";
import type { Artifact, ArtifactType, ChatItem, RunStatus, SurfaceState } from "../types/chat";

export interface EventReducedState {
  items: ChatItem[];
  surfaces: SurfaceState[];
  artifacts: Artifact[];
  runStatus: RunStatus;
  errorMessage: string | null;
}

export function applyAguiEvent(state: EventReducedState, event: AguiEvent): EventReducedState {
  switch (event.type) {
    case "RUN_STARTED":
      return { ...state, runStatus: "running", errorMessage: null };
    case "TEXT_MESSAGE_START":
      return {
        ...state,
        items: upsertMessage(state.items, event.messageId, ""),
      };
    case "TEXT_MESSAGE_CONTENT":
      return { ...state, items: appendDelta(state.items, event.messageId, event.delta) };
    case "TEXT_MESSAGE_END":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "message" && item.id === event.messageId ? { ...item, streaming: false } : item,
        ),
      };
    case "TOOL_CALL_START":
      return {
        ...state,
        items: [...state.items, { kind: "tool", id: event.toolCallId, name: event.toolCallName, done: false }],
      };
    case "TOOL_CALL_ARGS":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "tool" && item.id === event.toolCallId
            ? { ...item, args: (item.args ?? "") + event.delta }
            : item),
      };
    case "TOOL_CALL_RESULT":
      return {
        ...state,
        items: state.items.map((item) =>
          item.kind === "tool" && item.id === event.toolCallId ? { ...item, done: true } : item,
        ),
      };
    case "CUSTOM":
      return applyCustomEvent(state, event);
    case "RUN_FINISHED":
      return { ...state, runStatus: state.runStatus === "waiting_input" ? "waiting_input" : "completed" };
    case "RUN_ERROR":
      return { ...state, runStatus: "error", errorMessage: event.message };
    default:
      return state;
  }
}

function applyCustomEvent(state: EventReducedState, event: Extract<AguiEvent, { type: "CUSTOM" }>): EventReducedState {
  if (event.name === "a2ui.message") {
    const value = event.value as A2uiMessageValue;
    const exists = state.surfaces.some((surface) => surface.id === value.surfaceId);
    const surfaces = exists
      ? state.surfaces.map((surface) =>
          surface.id === value.surfaceId ? { ...surface, messages: value.messages } : surface,
        )
      : [
          ...state.surfaces,
          {
            id: value.surfaceId,
            status: "awaiting_input" as const,
            kind: value.kind,
            messages: value.messages,
            question: value.question,
            options: value.options,
            items: value.items ?? null,
            answerLabels: null,
          },
        ];
    const items = state.items.some((item) => item.kind === "question" && item.id === value.surfaceId)
      ? state.items
      : [...state.items, { kind: "question" as const, id: value.surfaceId }];
    return { ...state, items, surfaces, runStatus: "waiting_input" };
  }
  if (event.name === "artifact.created") {
    const value = event.value as ArtifactCreatedValue;
    if (state.artifacts.some((artifact) => artifact.id === value.artifactId)) return state;
    const artifact: Artifact = {
      id: value.artifactId,
      title: value.title,
      type: value.type as ArtifactType,
      language: value.language,
      content: value.content,
      created_at: new Date().toISOString(),
    };
    return { ...state, artifacts: [...state.artifacts, artifact] };
  }
  return state;
}

function upsertMessage(items: ChatItem[], messageId: string, content: string): ChatItem[] {
  const exists = items.some((item) => item.kind === "message" && item.id === messageId);
  if (exists) {
    return items.map((item) =>
      item.kind === "message" && item.id === messageId ? { ...item, content, streaming: true } : item,
    );
  }
  return [...items, { kind: "message", id: messageId, role: "assistant", content, streaming: true }];
}

function appendDelta(items: ChatItem[], messageId: string, delta: string): ChatItem[] {
  const target = items.find((item) => item.kind === "message" && item.id === messageId);
  if (target === undefined) {
    return [...items, { kind: "message", id: messageId, role: "assistant", content: delta, streaming: true }];
  }
  return items.map((item) =>
    item.kind === "message" && item.id === messageId ? { ...item, content: item.content + delta } : item,
  );
}
