import { useState, type ReactNode } from "react";
import { api, type IssueDetail } from "../api.js";
import { ErrorNote, IssueStatusBadge, formatDateTime } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { CATEGORY_LABELS, SEVERITY_LABELS, SOURCE_KIND_LABELS, STATUS_LABELS } from "../states.js";

export function IssueDetailPage({ projectId, issueId }: { projectId: string; issueId: string }): ReactNode {
  const { data, error, loading, reload } = useFetch(() => api.issue(projectId, issueId));
  if (loading && data === null) return <p className="hint">読み込み中…</p>;
  if (data === null) return error !== null ? <ErrorNote message={error} /> : <div className="empty">問題が見つかりません。</div>;
  return (
    <>
      {error !== null && <ErrorNote message={`最新の状態を取得できませんでした: ${error}`} />}
      <IssueDetailBody detail={data} projectId={projectId} onStatusSaved={reload} />
    </>
  );
}

function IssueDetailBody({ detail, projectId, onStatusSaved }: { detail: IssueDetail; projectId: string; onStatusSaved: () => void }): ReactNode {
  const { issue } = detail;
  return (
    <div className="issue-grid">
      <section className="card" aria-label="問題の概要">
        <h2 style={{ marginTop: 0, fontSize: 16 }}>{issue.title}</h2>
        <div className="meta-list" style={{ marginBottom: 12 }}>
          <span>分類: {CATEGORY_LABELS[issue.category] ?? issue.category}</span>
          <span>重要度: {SEVERITY_LABELS[issue.severity] ?? issue.severity}</span>
          <span>発見元: {SOURCE_KIND_LABELS[issue.source.kind] ?? issue.source.kind} {issue.source.ref_id}</span>
        </div>
        <p>{issue.description}</p>
        <StatusControl projectId={projectId} issueId={issue.issue_id} status={issue.status} onSaved={onStatusSaved} />
        <AffectedList affected={issue.affected} />
        <HistoryList history={issue.history} />
      </section>
      <section className="card" aria-label="原文の根拠">
        <h3 style={{ marginTop: 0, fontSize: 14 }}>根拠・原文</h3>
        {detail.evidence.length === 0 && <p className="hint">原文の引用はまだありません。影響を受ける成果物と発見元から確認してください。</p>}
        {detail.evidence.map((entry, index) => <EvidenceCard key={`${entry.run_id}-${index}`} entry={entry} />)}
      </section>
    </div>
  );
}

function StatusControl({ projectId, issueId, status, onSaved }: { projectId: string; issueId: string; status: string; onSaved: () => void }): ReactNode {
  const [next, setNext] = useState(status);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.setIssueStatus(projectId, issueId, next);
      onSaved();
    } catch (saveError) {
      setError(errorText(saveError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="actions-row">
      <IssueStatusBadge status={status} />
      <select value={next} onChange={(event) => setNext(event.target.value)} aria-label="ステータスを変更">
        {Object.entries(STATUS_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      <button type="button" disabled={busy || next === status} onClick={() => void save()}>{busy ? "保存中…" : "状態を更新"}</button>
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

function AffectedList({ affected }: { affected: { kind: string; id: string }[] }): ReactNode {
  if (affected.length === 0) return null;
  return (
    <div style={{ marginTop: 12 }}>
      <strong style={{ fontSize: 13 }}>影響する成果物</strong>
      <div className="artifact-links">
        {affected.map((item) => <span key={`${item.kind}-${item.id}`} className="hint">{item.kind}: {item.id}</span>)}
      </div>
    </div>
  );
}

function HistoryList({ history }: { history: { ts: string; status: string; by: string }[] }): ReactNode {
  if (history.length === 0) return null;
  return (
    <div style={{ marginTop: 12 }}>
      <strong style={{ fontSize: 13 }}>履歴</strong>
      <ul className="hint" style={{ margin: "4px 0 0", paddingLeft: 18 }}>
        {history.map((entry, index) => (
          <li key={index}>{formatDateTime(entry.ts)} {STATUS_LABELS[entry.status] ?? entry.status}（{entry.by === "user" ? "ユーザー" : "システム"}）</li>
        ))}
      </ul>
    </div>
  );
}

function EvidenceCard({ entry }: { entry: { document: string; citation: string; matched: boolean; context_before: string; context_after: string; run_id: string } }): ReactNode {
  return (
    <div className="review-item">
      <p className="hint" style={{ margin: "0 0 6px" }}>{entry.document === "" ? "文書名不明" : entry.document} <a href={`#/runs/${encodeURIComponent(entry.run_id)}`}>Run を開く</a></p>
      {entry.matched ? (
        <p className="evidence-context">
          {entry.context_before}<mark>{entry.citation}</mark>{entry.context_after}
        </p>
      ) : (
        <>
          <p className="evidence-context"><mark>{entry.citation}</mark></p>
          <p className="error-text" style={{ margin: "4px 0 0" }}>原文と完全一致しません（引用が正規化や言い換えで異なる可能性）。原文ビューアーでの確認を推奨します。</p>
        </>
      )}
    </div>
  );
}