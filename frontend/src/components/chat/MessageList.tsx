import { useChatStore } from "../../stores/chatStore";
import { MessageItem } from "./MessageItem";
import { QuestionCard } from "../a2ui/QuestionCard";
import { ToolCallView } from "./ToolCallView";

export function MessageList() {
  const items = useChatStore((state) => state.items);
  const activeThreadId = useChatStore((state) => state.activeThreadId);

  if (activeThreadId === null) {
    return <div className="p-6 text-sm text-zinc-500">Start a conversation from the sidebar.</div>;
  }

  return (
    <div className="flex flex-col gap-3 p-4">
      {items.map((item) => {
        if (item.kind === "message") return <MessageItem key={item.id} item={item} />;
        if (item.kind === "tool") return <ToolCallView key={item.id} item={item} />;
        return <QuestionCard key={item.id} surfaceId={item.id} />;
      })}
    </div>
  );
}