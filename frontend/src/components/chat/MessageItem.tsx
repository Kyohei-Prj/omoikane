import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ChatItem } from "../../types/chat";

type MessageItemData = Extract<ChatItem, { kind: "message" }>;

export function MessageItem({ item }: { item: MessageItemData }) {
  if (item.role === "user") {
    return (
      <div className="self-end max-w-[85%] rounded-2xl rounded-br-sm bg-blue-600 px-3 py-2 text-sm whitespace-pre-wrap">
        {item.content}
      </div>
    );
  }
  return (
    <div className="self-start max-w-[85%] rounded-2xl rounded-bl-sm bg-zinc-800 px-3 py-2 text-sm">
      <div className="markdown-body">
        <Markdown remarkPlugins={[remarkGfm]}>{item.content}</Markdown>
      </div>
      {item.streaming === true && <span className="animate-pulse">▍</span>}
    </div>
  );
}
