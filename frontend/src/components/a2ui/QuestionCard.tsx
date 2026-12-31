import { useEffect, useRef, useState } from "react";
import { A2uiSurface } from "@a2ui/react";
import { MessageProcessor, type ProcessableMessage } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import { useChatStore } from "../../stores/chatStore";
import type { SurfaceState } from "../../types/chat";

export function QuestionCard({ surfaceId }: { surfaceId: string }) {
  const surface = useChatStore((state) => state.surfaces.find((candidate) => candidate.id === surfaceId));
  if (surface === undefined) return null;
  return surface.status === "answered" ? (
    <AnsweredCard surface={surface} />
  ) : (
    <InteractiveCard surface={surface} />
  );
}

type SurfaceModel = Parameters<typeof A2uiSurface>[0]["surface"];

function InteractiveCard({ surface }: { surface: SurfaceState }) {
  const processorRef = useRef<MessageProcessor | null>(null);
  const fedCountRef = useRef(0);
  const [model, setModel] = useState<SurfaceModel | null>(null);

  useEffect(() => {
    const processor = new MessageProcessor([basicCatalog], undefined, {
      outboundListener: handleOutboundMessage,
      unifiedOutbound: true,
    });
    processorRef.current = processor;
    return () => {
      processor.dispose();
      processorRef.current = null;
      fedCountRef.current = 0;
      setModel(null);
    };
  }, [surface.id]);

  useEffect(() => {
    const processor = processorRef.current;
    if (processor === null || surface.messages.length <= fedCountRef.current) return;
    processor.processMessages(surface.messages.slice(fedCountRef.current) as readonly ProcessableMessage[]);
    fedCountRef.current = surface.messages.length;
    setModel((processor.model.surfacesMap.get(surface.id) as SurfaceModel | undefined) ?? null);
  }, [surface]);

  if (model === null) return null;
  return (
    <section className="a2ui-card self-start max-w-[85%] rounded-xl border border-zinc-700 bg-zinc-800/60 p-3 text-zinc-100">
      <div className="a2ui-surface">
        <A2uiSurface surface={model} />
      </div>
    </section>
  );
}

function AnsweredCard({ surface }: { surface: SurfaceState }) {
  return (
    <section className="answered-card self-start max-w-[85%] rounded-xl border border-zinc-700 bg-zinc-800/60 px-3 py-2 text-sm">
      <div className="mb-1 text-xs text-zinc-400">回答済み</div>
      <div className="mb-2 text-zinc-200">{surface.question}</div>
      <ul className="flex flex-col gap-1">
        {answeredRows(surface).map((row) => (
          <li key={row.key} className={row.chosen ? "text-zinc-100" : "text-zinc-500"}>
            {row.chosen ? "✓ " : ""}
            {row.text}
          </li>
        ))}
      </ul>
    </section>
  );
}

interface AnswerRow {
  key: string;
  text: string;
  chosen: boolean;
}

function answeredRows(surface: SurfaceState): AnswerRow[] {
  const picked = (label: string) => surface.answerLabels?.includes(label) ?? false;
  return surface.kind === "review"
    ? (surface.answerLabels ?? []).map((text) => ({ key: text, text, chosen: true }))
    : surface.options.map((o) => ({ key: o.value, text: o.label, chosen: picked(o.label) }));
}

function handleOutboundMessage(message: unknown) {
  if (typeof message !== "object" || message === null || !("action" in message)) return;
  const action = (message as { action: { name?: string; surfaceId?: string; context?: Record<string, unknown> } })
    .action;
  if ((action.name !== "submit_choice" && action.name !== "submit_review")
      || action.surfaceId === undefined) {
    return;
  }
  void useChatStore
    .getState()
    .submitSurfaceAction(action.surfaceId, { name: action.name, context: action.context ?? {} });
}