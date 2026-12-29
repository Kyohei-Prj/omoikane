import type { ReactNode } from "react";
import { useState, type ChangeEvent } from "react";
import type { PipelineState } from "../../cli/types.js";
import { api } from "./api.js";
import { GROUP_META, STATE_LABELS, STATUS_LABELS, VIEW_GROUPS, CATEGORY_LABELS, SEVERITY_LABELS } from "./states.js";
import { errorText } from "./hooks.js";

export function StatusBadge({ status }: { status: PipelineState }): ReactNode {
  const group = VIEW_GROUPS[status];
  return <span className={`badge ${group}`}>{GROUP_META[group].icon} {STATE_LABELS[status]}</span>;
}

export function PassFail({ value, passLabel = "合格", failLabel = "不合格" }: { value: boolean | null; passLabel?: string; failLabel?: string }): ReactNode {
  if (value === null) return <span className="pass-fail unknown">—</span>;
  return <span className={`pass-fail ${value ? "pass" : "fail"}`}>{value ? `✓ ${passLabel}` : `✕ ${failLabel}`}</span>;
}

export function CountStat({ label, value }: { label: string; value: number | null }): ReactNode {
  return (
    <div className="count">
      <span className="value">{value ?? "—"}</span>
      <span className="label">{label}</span>
    </div>
  );
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }): ReactNode {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle !== undefined && <p className="subtitle">{subtitle}</p>}
      </div>
      {action !== undefined && <div>{action}</div>}
    </header>
  );
}

export function ErrorNote({ message }: { message: string }): ReactNode {
  return <p className="error-text" role="alert">{message}</p>;
}

export function EmptyNote({ children }: { children: ReactNode }): ReactNode {
  return <div className="empty">{children}</div>;
}

export function IssueStatusBadge({ status }: { status: string }): ReactNode {
  const cls = status === "APPLIED" || status === "VERIFIED" ? "done"
    : status === "PROPOSED" ? "proposed"
    : status === "DEFERRED" || status === "ACCEPTED" ? "closed"
    : "open";
  return <span className={`badge status-${cls}`}>{STATUS_LABELS[status] ?? status}</span>;
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString("ja-JP", { dateStyle: "short", timeStyle: "short" });
}

export function CreateIssueDialog({ projectId, runId, onClose, onCreated, initialCitation = "" }: { projectId: string; runId?: string; onClose: () => void; onCreated?: () => void; initialCitation?: string }): ReactNode {
  const [form, setForm] = useState({ title: "", description: "", category: "AMBIGUOUS_KNOWLEDGE", severity: "medium", citation: initialCitation });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (key: keyof typeof form) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setForm({ ...form, [key]: event.target.value });
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.createIssue(projectId, runId === undefined ? form : { ...form, run_id: runId });
      onCreated?.();
      onClose();
    } catch (createError) {
      setError(errorText(createError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="modal-overlay" role="dialog" aria-label="確認事項を新規作成" onKeyDown={(event) => { if (event.key === "Escape") onClose(); }}>
      <div className="modal">
        <h3 style={{ marginTop: 0 }}>確認事項を新規作成</h3>
        <div className="form-field">
          <label htmlFor="issue-title">タイトル（必須）</label>
          <input id="issue-title" type="text" value={form.title} onChange={set("title")} autoFocus />
        </div>
        <div className="form-field">
          <label htmlFor="issue-desc">説明</label>
          <textarea id="issue-desc" rows={3} value={form.description} onChange={set("description")} />
        </div>
        <div className="form-field">
          <label htmlFor="issue-category">分類</label>
          <select id="issue-category" value={form.category} onChange={set("category")}>
            {Object.entries(CATEGORY_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </div>
        <div className="form-field">
          <label htmlFor="issue-severity">重要度</label>
          <select id="issue-severity" value={form.severity} onChange={set("severity")}>
            {Object.entries(SEVERITY_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </div>
        <div className="form-field">
          <label htmlFor="issue-citation">原文の引用（任意）</label>
          <textarea id="issue-citation" rows={2} value={form.citation} onChange={set("citation")} placeholder="原文から貼り付けた一文" />
        </div>
        {error !== null && <p className="error-text" role="alert">{error}</p>}
        <div className="wizard-actions">
          <button type="button" onClick={onClose} disabled={busy}>キャンセル</button>
          <button type="button" className="primary" onClick={() => void submit()} disabled={busy || form.title.trim() === ""}>{busy ? "作成中…" : "作成する"}</button>
        </div>
      </div>
    </div>
  );
}