import { useState } from "react";
import { useChatStore } from "../../stores/chatStore";

export function ChatInput() {
  const [text, setText] = useState("");
  const runStatus = useChatStore((state) => state.runStatus);
  const activeThreadId = useChatStore((state) => state.activeThreadId);
  const sendMessage = useChatStore((state) => state.sendMessage);

  const canSend = activeThreadId !== null && runStatus !== "running";

  const submit = () => {
    const trimmed = text.trim();
    if (trimmed === "" || !canSend) return;
    setText("");
    void sendMessage(trimmed);
  };

  return (
    <div className="border-t border-zinc-800 p-3">
      <div className="flex items-end gap-2">
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              submit();
            }
          }}
          rows={2}
          placeholder={runStatus === "running" ? "Agent is running…" : "メッセージを入力…"}
          className="flex-1 resize-none rounded-lg border border-zinc-700 bg-zinc-800 px-3 py-2 text-sm outline-none focus:border-zinc-500"
        />
        <button
          onClick={submit}
          disabled={!canSend || text.trim() === ""}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium disabled:opacity-40"
        >
          Send
        </button>
      </div>
    </div>
  );
}
