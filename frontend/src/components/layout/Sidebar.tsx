import { useChatStore } from "../../stores/chatStore";

export function Sidebar() {
  const threads = useChatStore((state) => state.threads);
  const activeThreadId = useChatStore((state) => state.activeThreadId);
  const createThread = useChatStore((state) => state.createThread);
  const selectThread = useChatStore((state) => state.selectThread);
  const deleteThread = useChatStore((state) => state.deleteThread);

  return (
    <aside className="sidebar-pane flex h-full flex-col border-r border-zinc-800 bg-zinc-950 text-zinc-100">
      <div className="flex items-center justify-between p-3">
        <span className="text-sm font-semibold">Agent Chat</span>
        <button
          onClick={() => void createThread()}
          className="rounded-md bg-zinc-800 px-2 py-1 text-xs hover:bg-zinc-700"
        >
          + New
        </button>
      </div>
      <nav className="flex-1 overflow-y-auto">
        {threads.map((thread) => (
          <div
            key={thread.id}
            onClick={() => void selectThread(thread.id)}
            className={`group flex cursor-pointer items-center justify-between gap-1 px-3 py-2 text-sm hover:bg-zinc-900 ${
              thread.id === activeThreadId ? "bg-zinc-900" : ""
            }`}
          >
            <span className="truncate">{thread.title}</span>
            <button
              onClick={(event) => {
                event.stopPropagation();
                void deleteThread(thread.id);
              }}
              className="hidden text-xs text-zinc-500 hover:text-red-400 group-hover:block"
              aria-label={`delete ${thread.title}`}
            >
              ✕
            </button>
          </div>
        ))}
      </nav>
    </aside>
  );
}
