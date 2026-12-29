import { useState, type ReactNode } from "react";
import { api, type ChatMessage, type ProposalRecord, type RunChat } from "../api.js";
import { ErrorNote } from "../components.js";
import { errorText, useFetch } from "../hooks.js";

const TARGET_LABELS: Record<string, string> = { rules: "業務ルール", cqs: "業務上の質問", glossary: "用語", ontology: "オントロジー", queries: "質問への回答方法" };
const PROPOSAL_STATUS_LABELS: Record<string, string> = { pending: "承認待ち", applied: "反映済み", failed: "失敗（復元済み）", rejected: "破棄済み" };
const CHAT_STATES: ReadonlySet<string> = new Set(["COMPLETED", "NEEDS_REVIEW"]);

export function RunChatPanel({ runId, status, draft, setDraft }: { runId: string; status: string; draft: string; setDraft: (text: string) => void }): ReactNode {
  const chat = useFetch(() => api.chat(runId), 8000);
  if (!CHAT_STATES.has(status)) {
    return (
      <div className="card">
        <strong style={{ fontSize: 13 }}>AIチャット</strong>
        <p className="hint" style={{ marginBottom: 0 }}>Runが完了（COMPLETED / NEEDS_REVIEW）した状態で利用できます。</p>
      </div>
    );
  }
  return <ChatBody runId={runId} chat={chat} draft={draft} setDraft={setDraft} />;
}

function ChatBody({ runId, chat, draft, setDraft }: { runId: string; chat: ReturnType<typeof useFetch<RunChat>>; draft: string; setDraft: (text: string) => void }): ReactNode {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const proposals = new Map((chat.data?.proposals ?? []).map((item) => [item.proposal_id, item]));
  const send = async () => {
    const message = draft.trim();
    if (message === "") return;
    setBusy(true);
    setError(null);
    try {
      await api.sendChat(runId, message);
      setDraft("");
      chat.reload();
    } catch (sendError) {
      setError(errorText(sendError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card" aria-label="AIチャット">
      <strong style={{ fontSize: 13 }}>AIチャット</strong>
      <p className="hint">業務上の正しい姿を説明してください。修正指示は構造化された提案になり、承認すると検証を再実行して反映されます。</p>
      {chat.error !== null && <ErrorNote message={chat.error} />}
      {(chat.data?.messages ?? []).map((message, index) => (
        <MessageCard key={index} message={message} proposal={proposals.get(String(message.proposal_id))} runId={runId} onChanged={chat.reload} />
      ))}
      <div className="form-field">
        <textarea rows={3} value={draft} disabled={busy} placeholder="例: 契約の更新には双方の合意が必要で、自動更新はない。このルールを反映してください" onChange={(event) => setDraft(event.target.value)} aria-label="チャットメッセージ" />
      </div>
      {error !== null && <ErrorNote message={error} />}
      <div className="wizard-actions">
        <span className="hint">{busy ? "送信中…" : ""}</span>
        <button type="button" className="primary" disabled={busy || draft.trim() === ""} onClick={() => void send()}>送信</button>
      </div>
    </section>
  );
}

function MessageCard({ message, proposal, runId, onChanged }: { message: ChatMessage; proposal?: ProposalRecord; runId: string; onChanged: () => void }): ReactNode {
  if (message.kind === "apply") return <SystemApplyLine message={message} />;
  if (message.kind === "proposal") return <ProposalCard runId={runId} message={message} proposal={proposal} onChanged={onChanged} />;
  const label = message.role === "user" ? "ユーザー" : "アシスタント";
  return (
    <div className="review-item">
      <p className="hint" style={{ margin: "0 0 4px" }}>{label}</p>
      <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{message.text ?? ""}</p>
    </div>
  );
}

function SystemApplyLine({ message }: { message: ChatMessage }): ReactNode {
  const passed = message.passed === true ? "検証合格" : message.passed === false ? "検証不合格" : "";
  const iteration = message.iteration === undefined ? "" : ` iteration ${message.iteration}`;
  const failed = message.result === "failed";
  return (
    <p className={`hint ${failed ? "error-text" : ""}`} style={{ margin: "8px 0" }}>
      {failed ? "✕" : "✓"} {message.proposal_id}: {message.result ?? ""}{iteration} {passed}{message.summary !== undefined ? ` — ${message.summary}` : ""}
    </p>
  );
}

function ProposalCard({ runId, message, proposal, onChanged }: { runId: string; message: ChatMessage; proposal?: ProposalRecord; onChanged: () => void }): ReactNode {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = proposal?.status ?? "pending";
  const act = async (action: "apply" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      await (action === "apply" ? api.applyProposal(runId, message.proposal_id ?? "") : api.rejectProposal(runId, message.proposal_id ?? ""));
      onChanged();
    } catch (actError) {
      setError(errorText(actError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="review-item">
      <p className="hint" style={{ margin: "0 0 4px" }}>修正提案 {message.proposal_id}・{TARGET_LABELS[proposal?.target ?? ""] ?? proposal?.target ?? ""}</p>
      <p style={{ margin: "0 0 8px" }}>{proposal?.summary ?? message.summary ?? ""}</p>
      {proposal !== undefined && (
        <details>
          <summary className="hint">指示と差分対象</summary>
          <p className="hint" style={{ margin: "4px 0" }}>{proposal.instruction}</p>
        </details>
      )}
      <div className="actions-row">
        <ProposalStatusBadge status={status} />
        {status === "pending" && <button type="button" className="primary" disabled={busy} onClick={() => void act("apply")}>承認して適用</button>}
        {status === "pending" && <button type="button" disabled={busy} onClick={() => void act("reject")}>却下</button>}
        {proposal?.result !== undefined && <span className="hint">{proposal.result}</span>}
      </div>
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

function ProposalStatusBadge({ status }: { status: string }): ReactNode {
  const cls = status === "applied" ? "done" : status === "failed" ? "failed" : status === "rejected" ? "closed" : "proposed";
  return <span className={`badge status-${cls}`}>{PROPOSAL_STATUS_LABELS[status] ?? status}</span>;
}