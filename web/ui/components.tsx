import type { ReactNode } from "react";
import type { PipelineState } from "../../cli/types.js";
import { GROUP_META, STATE_LABELS, STATUS_LABELS, VIEW_GROUPS } from "./states.js";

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