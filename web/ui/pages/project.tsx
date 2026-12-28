import { useState, type ChangeEvent, type ReactNode } from "react";
import { api, type Issue, type ProjectSummary } from "../api.js";
import { CountStat, EmptyNote, ErrorNote, IssueStatusBadge, PageHeader, PassFail, StatusBadge, formatDateTime } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { CATEGORY_LABELS, SEVERITY_LABELS, STAGE_LABELS } from "../states.js";
import { VersionsSection } from "./versions.js";
import { ImportSection } from "./project-imports.js";

export function ProjectPage({ projectId }: { projectId: string }): ReactNode {
  const { data, error, loading } = useFetch(() => api.project(projectId), 5000);
  if (error !== null && data === null) return <ErrorNote message={error} />;
  if (loading && data === null) return <p className="hint">読み込み中…</p>;
  if (data === null) return <EmptyNote>プロジェクトが見つかりません。</EmptyNote>;
  return <ProjectDetail summary={data} />;
}

function ProjectDetail({ summary }: { summary: ProjectSummary }): ReactNode {
  const { project, runs, counts } = summary;
  const issues = useFetch(() => api.listProjectIssues(project.project_id), 10000);
  const [deriveResult, setDeriveResult] = useState<string | null>(null);
  const [deriveBusy, setDeriveBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const [versionNonce, setVersionNonce] = useState(0);
  const derive = async () => {
    setDeriveBusy(true);
    try {
      const result = await api.deriveIssues(project.project_id);
      setDeriveResult(`取り出し完了: 新規 ${result.created} 件、更新 ${result.updated} 件、スキップ ${result.skipped} 件、消失した導出Issue ${result.pruned} 件、状態の自動遷移 ${result.transitions.applied + result.transitions.verified} 件`);
      issues.reload();
    } catch (deriveError) {
      setDeriveResult(errorText(deriveError));
    } finally {
      setDeriveBusy(false);
    }
  };
  return (
    <>
      <PageHeader title={project.name} subtitle={project.description === "" ? "説明は未設定です" : project.description} />
      <div className="meta-list" style={{ marginBottom: 16 }}>
        <span>元文書: {project.documents.join(", ") || "—"}</span>
        <span>作成: {formatDateTime(project.created_at)}</span>
      </div>
      {counts === null
        ? <p className="hint">まだ生成成果物はありません。</p>
        : (
          <div className="card">
            <strong>生成物の状況</strong>
            <div className="count-row">
              <CountStat label="業務ルール" value={counts.rules} />
              <CountStat label="用語" value={counts.glossary} />
              <CountStat label="業務上の質問" value={counts.cqs} />
              <CountStat label="公理" value={counts.axioms} />
            </div>
            <div className="meta-list" style={{ marginTop: 12 }}>
              <span>検証: <PassFail value={counts.validation_passed} /></span>
              <span>忠実性監査: <PassFail value={counts.fidelity_passed} /></span>
            </div>
          </div>
        )}
      <IssueSection
        issues={issues}
        deriveBusy={deriveBusy}
        deriveResult={deriveResult}
        onDerive={() => void derive()}
        onCreate={() => setCreating(true)}
        creating={creating}
        projectId={project.project_id}
        onCloseCreate={() => setCreating(false)}
      />
      <VersionConfirm project={project} onCreated={() => setVersionNonce((n) => n + 1)} />
      <VersionsSection projectId={project.project_id} refreshKey={versionNonce} />
      <ImportSection project={project} runs={runs} />
      <h2 style={{ fontSize: 15, marginTop: 24 }}>実行</h2>
      {runs.length === 0
        ? <EmptyNote>実行がありません。</EmptyNote>
        : (
          <table className="data">
            <thead><tr><th>Run</th><th>状態</th><th>工程</th></tr></thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.run_id}>
                  <td><a href={`#/runs/${encodeURIComponent(run.run_id)}`}>{run.run_id}</a></td>
                  <td><StatusBadge status={run.status} /></td>
                  <td>{STAGE_LABELS[run.status]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
    </>
  );
}

interface IssueSectionProps {
  issues: { data: Issue[] | null; error: string | null; reload: () => void };
  deriveBusy: boolean;
  deriveResult: string | null;
  creating: boolean;
  projectId: string;
  onDerive: () => void;
  onCreate: () => void;
  onCloseCreate: () => void;
}

function IssueSection({ issues, deriveBusy, deriveResult, creating, onDerive, onCreate, onCloseCreate, projectId }: IssueSectionProps): ReactNode {
  return (
    <>
      <div className="actions-row">
        <h2 style={{ fontSize: 15, margin: 0 }}>問題・改善事項</h2>
        <button type="button" disabled={deriveBusy} onClick={onDerive}>{deriveBusy ? "取り出し中…" : "監査・検証から問題を取り出す"}</button>
        <button type="button" onClick={onCreate}>問題を新規作成</button>
        {deriveResult !== null && <span className="hint">{deriveResult}</span>}
      </div>
      {issues.error !== null && <ErrorNote message={issues.error} />}
      {(issues.data ?? []).length === 0
        ? <p className="hint">問題はありません。「監査・検証から問題を取り出す」で忠実性監査や検証の所見を取り込めます。</p>
        : (
          <table className="data">
            <thead><tr><th>タイトル</th><th>分類</th><th>重要度</th><th>状態</th><th>更新</th></tr></thead>
            <tbody>
              {(issues.data ?? []).map((issue) => (
                <tr key={issue.issue_id}>
                  <td><a href={`#/projects/${encodeURIComponent(issue.project_id)}/issues/${encodeURIComponent(issue.issue_id)}`}>{issue.title}</a></td>
                  <td>{CATEGORY_LABELS[issue.category] ?? issue.category}</td>
                  <td>{SEVERITY_LABELS[issue.severity] ?? issue.severity}</td>
                  <td><IssueStatusBadge status={issue.status} /></td>
                  <td>{formatDateTime(issue.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      {creating && <CreateIssueDialog projectId={projectId} onClose={onCloseCreate} />}
    </>
  );
}

function VersionConfirm({ project, onCreated }: { project: ProjectSummary["project"]; onCreated: () => void }): ReactNode {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = project.run_ids.at(-1);
  const confirm = async () => {
    if (latest === undefined) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createVersion(project.project_id, { run_id: latest, note: `Run ${latest} から確定` });
      setMessage(`${created.version_id} を確定しました`);
      onCreated();
    } catch (confirmError) {
      setError(errorText(confirmError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="actions-row" style={{ marginTop: 24 }}>
      <button type="button" disabled={busy || latest === undefined} onClick={() => void confirm()}>{busy ? "確定中…" : `最新のRunをVersionとして確定（${latest ?? "Runなし"}）`}</button>
      {message !== null && <span className="hint">{message}</span>}
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

export function CreateIssueDialog({ projectId, onClose, initialCitation = "" }: { projectId: string; onClose: () => void; initialCitation?: string }): ReactNode {
  const [form, setForm] = useState({ title: "", description: "", category: "AMBIGUOUS_KNOWLEDGE", severity: "medium", citation: initialCitation });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (key: keyof typeof form) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setForm({ ...form, [key]: event.target.value });
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await api.createIssue(projectId, form);
      window.location.hash = `#/projects/${encodeURIComponent(projectId)}/issues/${encodeURIComponent(created.issue_id)}`;
      onClose();
    } catch (createError) {
      setError(errorText(createError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="modal-overlay" role="dialog" aria-label="問題を新規作成" onKeyDown={(event) => { if (event.key === "Escape") onClose(); }}>
      <div className="modal">
        <h3 style={{ marginTop: 0 }}>問題を新規作成</h3>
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
        {error !== null && <ErrorNote message={error} />}
        <div className="wizard-actions">
          <button type="button" onClick={onClose} disabled={busy}>キャンセル</button>
          <button type="button" className="primary" onClick={() => void submit()} disabled={busy || form.title.trim() === ""}>{busy ? "作成中…" : "作成する"}</button>
        </div>
      </div>
    </div>
  );
}