import type { ChatItem } from "../../types/chat";

type ToolCallData = Extract<ChatItem, { kind: "tool" }>;

export function ToolCallView({ item }: { item: ToolCallData }) {
  return (
    <div className="self-start rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-400">
      🔧 {item.name} {item.done ? "✓" : "…"}
    </div>
  );
}
