import type { ReactNode } from "react";
import { api, type ProjectSummary } from "../api.js";
import { CountStat, EmptyNote, ErrorNote, PageHeader, PassFail, StatusBadge, formatDateTime } from "../components.js";
import { useFetch } from "../hooks.js";
import { STAGE_LABELS } from "../states.js";

export function ProjectWorkspace({ projectId }: { projectId: string }): ReactNode {
  const { data, error, loading } = useFetch(() => api.project(projectId), 5000);
  if (error !== null && data === null) return <ErrorNote message={error} />;
  if (loading && data === null) return <p className="hint">読み込み中…</p>;
  if (data === null) return <EmptyNote>プロジェクトが見つかりません。</EmptyNote>;
  return <ProjectDetail summary={data} />;
}

function ProjectDetail({ summary }: { summary: ProjectSummary }): ReactNode {
  const { project, runs, counts } = summary;
  const latest = runs[0];
  return (
    <>
      <PageHeader
        title={project.name}
        subtitle={project.description === "" ? "説明は未設定です" : project.description}
        action={latest !== undefined ? <a className="button primary" href={`#/r/${encodeURIComponent(latest.run_id)}`}>ワークスペースを開く</a> : undefined}
      />
      <div className="meta-list" style={{ marginBottom: 16 }}>
        <span>元文書: {project.documents.join(", ") || "—"}</span>
        <span>作成: {formatDateTime(project.created_at)}</span>
      </div>
      {counts === null
        ? <EmptyNote>まだ生成成果物はありません。</EmptyNote>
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
      <h2 style={{ fontSize: 15, marginTop: 24 }}>実行</h2>
      {runs.length === 0
        ? <EmptyNote>実行がありません。</EmptyNote>
        : (
          <table className="data">
            <thead><tr><th>Run</th><th>状態</th><th>工程</th></tr></thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.run_id}>
                  <td><a href={`#/r/${encodeURIComponent(run.run_id)}`}>{run.run_id}</a></td>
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