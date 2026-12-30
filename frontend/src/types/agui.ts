export type AguiEvent =
  | { type: "RUN_STARTED"; threadId: string; runId: string }
  | { type: "RUN_FINISHED"; threadId: string; runId: string }
  | { type: "RUN_ERROR"; message: string; code?: string }
  | { type: "TEXT_MESSAGE_START"; messageId: string; role: string }
  | { type: "TEXT_MESSAGE_CONTENT"; messageId: string; delta: string }
  | { type: "TEXT_MESSAGE_END"; messageId: string }
  | { type: "TOOL_CALL_START"; toolCallId: string; toolCallName: string }
  | { type: "TOOL_CALL_ARGS"; toolCallId: string; delta: string }
  | { type: "TOOL_CALL_END"; toolCallId: string }
  | { type: "TOOL_CALL_RESULT"; messageId?: string; toolCallId: string; content: string; role?: string }
  | { type: "CUSTOM"; name: string; value: unknown };

export interface A2uiMessageValue {
  surfaceId: string;
  messages: unknown[];
  question: string;
  options: { label: string; value: string }[];
}

export interface ArtifactCreatedValue {
  artifactId: string;
  title: string;
  type: string;
  language: string | null;
  content: string;
}
