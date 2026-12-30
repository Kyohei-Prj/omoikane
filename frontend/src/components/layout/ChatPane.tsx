import { ChatInput } from "../chat/ChatInput";
import { MessageList } from "../chat/MessageList";
import { useChatStore } from "../../stores/chatStore";
import { useLayoutStore } from "../../stores/layoutStore";

export function ChatPane() {
  const activeThreadId = useChatStore((state) => state.activeThreadId);
  const runStatus = useChatStore((state) => state.runStatus);
  const errorMessage = useChatStore((state) => state.errorMessage);
  const cancelRun = useChatStore((state) => state.cancelRun);
  const threads = useChatStore((state) => state.threads);
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
  const setArtifactOpen = useLayoutStore((state) => state.setArtifactOpen);

  const title = threads.find((thread) => thread.id === activeThreadId)?.title ?? "Agent Chat";

  return (
    <main className="chat-pane flex h-full min-w-0 flex-col bg-zinc-900 text-zinc-100">
      <header className="flex items-center gap-2 border-b border-zinc-800 px-3 py-2">
        <button
          onClick={toggleSidebar}
          className="rounded px-2 py-1 text-xs text-zinc-400 hover:bg-zinc-800"
          aria-label="toggle sidebar"
        >
          ☰
        </button>
        <h1 className="flex-1 truncate text-sm font-medium">{title}</h1>
        {runStatus === "running" && (
          <button
            onClick={() => void cancelRun()}
            className="rounded border border-zinc-700 px-2 py-1 text-xs text-zinc-300 hover:bg-zinc-800"
          >
            Stop
          </button>
        )}
        <button
          onClick={() => setArtifactOpen(true)}
          className="rounded px-2 py-1 text-xs text-zinc-400 hover:bg-zinc-800"
        >
          Artifacts
        </button>
      </header>

      {errorMessage !== null && (
        <div className="border-b border-red-900 bg-red-950 px-3 py-2 text-xs text-red-300">
          {errorMessage}
        </div>
      )}

      <div className="flex-1 overflow-y-auto">
        <MessageList />
      </div>

      <ChatInput />
    </main>
  );
}
