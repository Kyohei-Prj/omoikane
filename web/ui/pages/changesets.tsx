import { useState, type ReactNode } from "react";
import { api, type ChangeSet, type ChangeSetDetail } from "../api.js";
import { ErrorNote, formatDateTime } from "../components.js";
import { useFetch } from "../hooks.js";
import { DiffView, diffLines } from "../diff.js";
import { ValidationMark } from "./versions.js";

const STATUS_LABELS: Record<string, string> = { applied: "適用済み", failed: "失敗（復元済み）", rejected: "却下済み" };
const AFFECTED_LABELS: Record<string, string> = { rules: "業務ルール", cqs: "業務上の質問", glossary: "用語", ontology: "オントロジー", queries: "質問への回答方法" };

export interface ChangeSetWithFiles extends ChangeSetDetail {
  files: Record<string, { before: string; after: string }>;
}

export function ChangeSetsPage(): ReactNode {
  const { data, error, loading } = useFetch(() => api.listChangeSets(), 10000);
  const versions = useFetch(() => api.listAllVersions(), 10000);
  if (loading && data === null) return <p className="hint">読み込み中…</p>;
  if (error !== null && data === null) return <ErrorNote message={error} />;
  return (
    <>
      <header className="page-head">
        <div>
          <h1>変更・バージョン</h1>
          <p className="subtitle">AI修正案の記録と、確定済みVersionの比較・復元</p>
        </div>
      </header>
      {(data ?? []).length === 0
        ? <div className="empty">変更記録はありません。Runのチャットで修正提案を作り、適用または却下すると記録されます。</div>
        : (
          <table className="data">
            <thead><tr><th>ChangeSet</th><th>タイトル</th><th>状態</th><th>検証</th><th>プロジェクト</th><th>作成</th></tr></thead>
            <tbody>
              {(data ?? []).map(({ changeSet, projectName }) => (
                <tr key={changeSet.change_set_id}>
                  <td><a href={`#/changes/${encodeURIComponent(changeSet.change_set_id)}`}>{changeSet.change_set_id}</a></td>
                  <td>{changeSet.title}</td>
                  <td><ChangeSetStatusBadge status={changeSet.status} /></td>
                  <td><ValidationMark validation={changeSet.validation} /></td>
                  <td>{projectName}</td>
                  <td>{formatDateTime(changeSet.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      <h2 style={{ fontSize: 15, marginTop: 24 }}>Version</h2>
      {versions.error !== null && <ErrorNote message={versions.error} />}
      {(versions.data ?? []).length === 0
        ? <p className="hint">確定済みバージョンはありません。プロジェクト画面から検証passedのRunを確定できます。</p>
        : (
          <table className="data">
            <thead><tr><th>Version</th><th>プロジェクト</th><th>由来</th><th>検証</th><th>作成</th></tr></thead>
            <tbody>
              {(versions.data ?? []).map(({ version, projectName }) => (
                <tr key={`${version.project_id}/${version.version_id}`}>
                  <td><a href={`#/versions/${encodeURIComponent(version.version_id)}`}>{version.version_id}</a></td>
                  <td><a href={`#/projects/${encodeURIComponent(version.project_id)}`}>{projectName}</a></td>
                  <td>{version.created_from === "version" ? `${version.source_version_id} から復元` : `Run ${version.run_id}`}</td>
                  <td><ValidationMark validation={version.validation} /></td>
                  <td>{formatDateTime(version.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
    </>
  );
}

export function ChangeSetPage({ changeSetId }: { changeSetId: string }): ReactNode {
  const { data, error, loading, reload } = useFetch(() => loadDetailWithFiles(changeSetId));
  if (loading && data === null) return <p className="hint">読み込み中…</p>;
  if (error !== null && data === null) return <ErrorNote message={error} />;
  if (data === null) return <div className="empty">変更記録が見つかりません。</div>;
  return <ChangeSetBody detail={data} onIssuesChanged={reload} />;
}

async function loadDetailWithFiles(changeSetId: string): Promise<ChangeSetWithFiles> {
  const detail = await api.changeSet(changeSetId);
  const results = await Promise.all(detail.families.flatMap((family) => [
    api.changeSetFile(changeSetId, family, "before").catch(() => ""),
    api.changeSetFile(changeSetId, family, "after").catch(() => ""),
  ].map((promise, index) => promise.then((text): { family: string; side: "before" | "after"; text: string } => ({ family, side: index === 0 ? "before" : "after", text })))));
  const files: Record<string, { before: string; after: string }> = {};
  for (const entry of results) {
    files[entry.family] = files[entry.family] ?? { before: "", after: "" };
    files[entry.family][entry.side] = entry.text;
  }
  return { ...detail, files };
}

function ChangeSetBody({ detail, onIssuesChanged }: { detail: ChangeSetWithFiles; onIssuesChanged: () => void }): ReactNode {
  const { changeSet, projectName } = detail;
  const changedFamilies = detail.families.filter((family) => detail.files[family]?.before !== detail.files[family]?.after);
  const [family, setFamily] = useState(changedFamilies[0] ?? detail.families[0] ?? "");
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{changeSet.change_set_id}</h1>
          <p className="subtitle">{changeSet.title}</p>
        </div>
        <ChangeSetStatusBadge status={changeSet.status} />
      </header>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="meta-list">
          <span>プロジェクト: {changeSet.project_id === "" ? "（プロジェクト未所属のRun）" : <a href={`#/projects/${encodeURIComponent(changeSet.project_id)}`}>{projectName}</a>}</span>
          <span>Run: <a href={`#/runs/${encodeURIComponent(changeSet.run_id)}`}>{changeSet.run_id}</a></span>
          <span>提案: {changeSet.proposal_id}</span>
          <span>影響: {changeSet.affected.map((target) => AFFECTED_LABELS[target] ?? target).join(", ") || "—"}</span>
          <span>検証: <ValidationMark validation={changeSet.validation} /></span>
          <span>作成: {formatDateTime(changeSet.created_at)}</span>
        </div>
        <p style={{ marginBottom: 0 }}>{changeSet.description}</p>
      </div>
      <IssueLinks changeSet={changeSet} onIssuesChanged={onIssuesChanged} />
      <FamilyDiff detail={detail} family={family} onSelect={setFamily} changed={changedFamilies} />
    </>
  );
}

function IssueLinks({ changeSet, onIssuesChanged }: { changeSet: ChangeSet; onIssuesChanged: () => void }): ReactNode {
  const issues = useFetch(() => api.listProjectIssues(changeSet.project_id));
  const [selected, setSelected] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutate = async (next: string[]) => {
    setError(null);
    try {
      await api.linkChangeSetIssues(changeSet.change_set_id, next);
      onIssuesChanged();
    } catch (linkError) {
      setError(linkError instanceof Error ? linkError.message : String(linkError));
    }
  };
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <strong style={{ fontSize: 13 }}>関連する問題</strong>
      <div className="artifact-links">
        {changeSet.issue_ids.map((issueId) => (
          <span key={issueId} className="hint">
            {issueId}{" "}
            <button type="button" onClick={() => void mutate(changeSet.issue_ids.filter((id) => id !== issueId))}>×</button>
          </span>
        ))}
        {changeSet.issue_ids.length === 0 && <span className="hint">未リンク</span>}
      </div>
      <div className="actions-row">
        <select value={selected} onChange={(event) => setSelected(event.target.value)} aria-label="問題をリンク">
          <option value="">問題を選択</option>
          {(issues.data ?? []).filter((issue) => !changeSet.issue_ids.includes(issue.issue_id)).map((issue) => (
            <option key={issue.issue_id} value={issue.issue_id}>{issue.title}</option>
          ))}
        </select>
        <button type="button" disabled={selected === ""} onClick={() => { void mutate([...changeSet.issue_ids, selected]); setSelected(""); }}>リンク</button>
      </div>
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

function FamilyDiff({ detail, family, onSelect, changed }: { detail: ChangeSetWithFiles; family: string; onSelect: (family: string) => void; changed: string[] }): ReactNode {
  const files = detail.files[family];
  const lines = files === undefined ? [] : diffLines(files.before, files.after);
  const added = lines.filter((line) => line.kind === "add").length;
  const removed = lines.filter((line) => line.kind === "del").length;
  return (
    <div className="card">
      <div className="actions-row">
        {detail.families.map((item) => (
          <button key={item} type="button" className={item === family ? "primary" : ""} onClick={() => onSelect(item)}>
            {AFFECTED_LABELS[item] ?? item}{changed.includes(item) ? "（差分あり）" : ""}
          </button>
        ))}
      </div>
      {files === undefined || (files.before === "" && files.after === "")
        ? <p className="hint">この成果物のスナップショットはありません。</p>
        : added + removed === 0
          ? <p className="hint">差分はありません（変更はロールバック済み、または対象外です）。</p>
          : (
            <>
              <p className="hint">追加 {added} 行・削除 {removed} 行</p>
              <DiffView lines={lines} />
            </>
          )}
    </div>
  );
}

export function ChangeSetStatusBadge({ status }: { status: string }): ReactNode {
  const cls = status === "applied" ? "done" : status === "failed" ? "failed" : "closed";
  const icon = status === "applied" ? "✓" : status === "failed" ? "✕" : "−";
  return <span className={`badge status-${cls}`}>{icon} {STATUS_LABELS[status] ?? status}</span>;
}