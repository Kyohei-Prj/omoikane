import type { AguiEvent } from "../types/agui";

const TERMINAL_TYPES = new Set(["RUN_FINISHED", "RUN_ERROR"]);
const RECONNECT_DELAY_MS = 1000;
const MAX_CONNECT_FAILURES = 5;
const NON_RETRYABLE_STATUSES = new Set([403, 404, 409]);

class FatalStreamError extends Error {}

export function subscribeToRun(
  runId: string,
  handlers: {
    onEvent: (event: AguiEvent) => void;
    onDone: () => void;
    onError?: (message: string) => void;
  },
): () => void {
  const controller = new AbortController();
  let stopped = false;
  let closedByTerminal = false;
  let lastSeq = 0;

  void runLoop();

  return () => {
    stopped = true;
    closedByTerminal = true;
    controller.abort();
  };

  async function runLoop() {
    let failures = 0;
    while (!stopped && !closedByTerminal) {
      try {
        if (await connectAndRead()) break;
        failures += 1;
      } catch (error) {
        if (stopped || closedByTerminal) break;
        failures += 1;
        if (error instanceof FatalStreamError) {
          handlers.onError?.(error.message);
          return;
        }
      }
      if (stopped || closedByTerminal) break;
      if (failures >= MAX_CONNECT_FAILURES) {
        handlers.onError?.(`run stream disconnected after ${failures} attempts`);
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, RECONNECT_DELAY_MS));
    }
    if (!stopped && !closedByTerminal) handlers.onDone();
  }

  async function connectAndRead(): Promise<boolean> {
    const query = lastSeq > 0 ? `?last_event_id=${lastSeq}` : "";
    const response = await fetch(`/api/runs/${runId}/events${query}`, {
      signal: controller.signal,
      headers: { Accept: "text/event-stream" },
    });
    if (!response.ok || !response.body) {
      const message = `SSE connect failed: ${response.status}`;
      if (NON_RETRYABLE_STATUSES.has(response.status)) throw new FatalStreamError(message);
      throw new Error(message);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (!stopped && !closedByTerminal) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let frameEnd = buffer.indexOf("\n\n");
      while (frameEnd >= 0 && !stopped && !closedByTerminal) {
        const frame = buffer.slice(0, frameEnd);
        buffer = buffer.slice(frameEnd + 2);
        consumeFrame(frame);
        frameEnd = buffer.indexOf("\n\n");
      }
    }
    return closedByTerminal;
  }

  function consumeFrame(frame: string) {
    if (frame.startsWith(":")) return;
    let seq = lastSeq;
    let data: string | null = null;
    for (const line of frame.split("\n")) {
      if (line.startsWith("id: ")) seq = Number(line.slice(4));
      if (line.startsWith("data: ")) data = line.slice(6);
    }
    if (data === null || !Number.isFinite(seq)) return;
    if (seq <= lastSeq) return;
    lastSeq = seq;
    const event = JSON.parse(data) as AguiEvent;
    if (TERMINAL_TYPES.has(event.type)) closedByTerminal = true;
    handlers.onEvent(event);
  }
}
