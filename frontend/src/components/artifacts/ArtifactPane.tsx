import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useChatStore } from "../../stores/chatStore";
import { useLayoutStore } from "../../stores/layoutStore";
import type { Artifact } from "../../types/chat";

export function ArtifactPane() {
  const artifacts = useChatStore((state) => state.artifacts);
  const activeArtifactId = useChatStore((state) => state.activeArtifactId);
  const setActiveArtifact = useChatStore((state) => state.setActiveArtifact);
  const setArtifactOpen = useLayoutStore((state) => state.setArtifactOpen);

  const active = artifacts.find((artifact) => artifact.id === activeArtifactId) ?? artifacts.at(-1) ?? null;

  return (
    <aside className="artifact-pane flex h-full flex-col border-l border-zinc-800 bg-zinc-950 text-zinc-100">
      <header className="flex items-center justify-between border-b border-zinc-800 px-3 py-2">
        <span className="text-sm font-medium">Artifacts</span>
        <button
          onClick={() => setArtifactOpen(false)}
          className="rounded px-2 py-1 text-xs text-zinc-400 hover:bg-zinc-800"
          aria-label="close artifacts"
        >
          ✕
        </button>
      </header>

      {artifacts.length > 1 && (
        <div className="flex gap-1 overflow-x-auto border-b border-zinc-800 p-2">
          {artifacts.map((artifact) => (
            <button
              key={artifact.id}
              onClick={() => setActiveArtifact(artifact.id)}
              className={`whitespace-nowrap rounded-full px-3 py-1 text-xs ${
                artifact.id === active?.id ? "bg-zinc-700" : "bg-zinc-800/60 hover:bg-zinc-800"
              }`}
            >
              {artifact.title}
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-3">
        {active === null ? (
          <div className="text-sm text-zinc-500">No artifacts yet.</div>
        ) : (
          <ArtifactViewer artifact={active} />
        )}
      </div>
    </aside>
  );
}

function ArtifactViewer({ artifact }: { artifact: Artifact }) {
  const [showSource, setShowSource] = useState(false);

  return (
    <div className="flex h-full flex-col gap-2">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-sm font-medium">{artifact.title}</div>
          <div className="text-xs text-zinc-500">
            {artifact.type}
            {artifact.language !== null ? ` · ${artifact.language}` : ""}
          </div>
        </div>
        {artifact.type !== "html" && (
          <button
            onClick={() => setShowSource((value) => !value)}
            className="shrink-0 rounded border border-zinc-700 px-2 py-1 text-xs text-zinc-300 hover:bg-zinc-800"
          >
            {showSource ? "Preview" : "Source"}
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-zinc-800 bg-white p-3 text-zinc-900">
        <ArtifactContent artifact={artifact} showSource={showSource} />
      </div>
    </div>
  );
}

function ArtifactContent({ artifact, showSource }: { artifact: Artifact; showSource: boolean }) {
  if (artifact.type === "html" && !showSource) {
    return (
      <iframe
        title={artifact.title}
        sandbox=""
        srcDoc={artifact.content}
        className="h-[70vh] w-full rounded border-0"
      />
    );
  }
  if (artifact.type === "markdown" && !showSource) {
    return (
      <div className="markdown-body">
        <Markdown remarkPlugins={[remarkGfm]}>{artifact.content}</Markdown>
      </div>
    );
  }
  return (
    <pre className="whitespace-pre-wrap break-words text-xs">
      <code>{artifact.content}</code>
    </pre>
  );
}
