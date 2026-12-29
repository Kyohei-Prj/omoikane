import { useState, type ReactNode } from "react";
import { api, type Issue, type IssueDetail } from "../api.js";
import { ErrorNote, IssueStatusBadge, formatDateTime } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { CATEGORY_LABELS, OPEN_STATUSES, SEVERITY_LABELS, SOURCE_KIND_LABELS, STATUS_LABELS } from "../states.js";

export function FindingsPanel({ projectId, runId, onFix }: { projectId: string; runId: string; onFix: (issue: Issue) => void }): ReactNode {
  const issues = useFetch(() => api.listProjectIssues(projectId), 10000);
  const [deriveBusy, setDeriveBusy] = useState(false);
  const [deriveNote, setDeriveNote] = useState<string | null>(null);
  const [showResolved, setShowResolved] = useState(false);
  const relevant = (issues.data ?? []).filter((issue) => belongsToRun(issue, runId));
  const open = relevant.filter((issue) => OPEN_STATUSES.has(issue.status));
  const shown = showResolved ? relevant : open;
  const derive = async () => {
    setDeriveBusy(true);
    try {
      const result = await api.deriveIssues(projectId);
      setDeriveNote(`取り出し: 新規 ${result.created}・更新 ${result.updated}・スキップ ${result.skipped}`);
      issues.reload();
    } catch (deriveError) {
      setDeriveNote(errorText(deriveError));
    } finally {
      setDeriveBusy(false);
    }
  };
  return (
    <section className="card" aria-label="確認が必要な事項">
      <div className="findings-head">
        <strong>確認が必要な事項（{open.length}件）</strong>
        <div className="actions-row">
          <label className="hint"><input type="checkbox" checked={showResolved} onChange={(event) => setShowResolved(event.target.checked)} /> 解決済みも表示</label>
          <button type="button" disabled={deriveBusy} onClick={() => void derive()}>{deriveBusy ? "取り出し中…" : "監査・検証から取り出す"}</button>
        </div>
      </div>
      {deriveNote !== null && <p className="hint">{deriveNote}</p>}
      {issues.error !== null && <ErrorNote message={issues.error} />}
      {shown.length === 0 && <p className="hint">未解決の確認事項はありません。「監査・検証から取り出す」で忠実性監査や検証の所見を取り込めます。</p>}
      {shown.map((issue) => <FindingCard key={issue.issue_id} projectId={projectId} issue={issue} onFix={onFix} />)}
    </section>
  );
}

function belongsToRun(issue: Issue, runId: string): boolean {
  if (issue.source.run_id === runId) return true;
  return issue.source.kind === "USER" && issue.evidence.some((entry) => entry.run_id === runId);
}

function FindingCard({ projectId, issue, onFix }: { projectId: string; issue: Issue; onFix: (issue: Issue) => void }): ReactNode {
  const [open, setOpen] = useState(false);
  const severity = issue.severity === "high" ? "badge status-failed" : "badge status-proposed";
  return (
    <div className="review-item finding-card">
      <div className="findings-head">
        <span className={severity}>{SEVERITY_LABELS[issue.severity] ?? issue.severity}</span>
        <span className="hint">{CATEGORY_LABELS[issue.category] ?? issue.category}・{SOURCE_KIND_LABELS[issue.source.kind] ?? issue.source.kind}</span>
        <IssueStatusBadge status={issue.status} />
      </div>
      <p className="finding-title">{issue.title}</p>
      <p className="hint">{issue.description}</p>
      <div className="actions-row">
        <button type="button" className="primary" onClick={() => onFix(issue)}>修正する</button>
        <button type="button" onClick={() => setOpen(!open)}>{open ? "詳細を閉じる" : "根拠と履歴"}</button>
      </div>
      {open && <FindingDetail projectId={projectId} issueId={issue.issue_id} />}
    </div>
  );
}

function FindingDetail({ projectId, issueId }: { projectId: string; issueId: string }): ReactNode {
  const { data, error, reload } = useFetch(() => api.issue(projectId, issueId));
  if (data === null) return error !== null ? <ErrorNote message={error} /> : <p className="hint">読み込み中…</p>;
  return (
    <div className="finding-detail">
      <EvidenceList detail={data} />
      <StatusControl projectId={projectId} issueId={issueId} status={data.issue.status} onSaved={reload} />
      <AffectedList affected={data.issue.affected} />
      <HistoryList history={data.issue.history} />
    </div>
  );
}

function EvidenceList({ detail }: { detail: IssueDetail }): ReactNode {
  if (detail.evidence.length === 0) return <p className="hint">原文の引用はまだありません。</p>;
  return (
    <>
      <strong className="hint">原文の根拠</strong>
      {detail.evidence.map((entry, index) => (
        <div className="review-item" key={`${entry.run_id}-${index}`}>
          <p className="hint">{entry.document === "" ? "文書名不明" : entry.document}</p>
          {entry.matched
            ? <p className="evidence-context">{entry.context_before}<mark>{entry.citation}</mark>{entry.context_after}</p>
            : <p className="evidence-context"><mark>{entry.citation}</mark></p>}
        </div>
      ))}
    </>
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
    <div>
      <strong className="hint">影響する成果物</strong>
      <div className="artifact-links">
        {affected.map((item) => <span key={`${item.kind}-${item.id}`} className="hint">{item.kind}: {item.id}</span>)}
      </div>
    </div>
  );
}

function HistoryList({ history }: { history: { ts: string; status: string; by: string }[] }): ReactNode {
  if (history.length === 0) return null;
  return (
    <div>
      <strong className="hint">履歴</strong>
      <ul className="hint">
        {history.map((entry, index) => (
          <li key={index}>{formatDateTime(entry.ts)} {STATUS_LABELS[entry.status] ?? entry.status}（{entry.by === "user" ? "ユーザー" : "システム"}）</li>
        ))}
      </ul>
    </div>
  );
}