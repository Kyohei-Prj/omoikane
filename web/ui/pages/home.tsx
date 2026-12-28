import type { ReactNode } from "react";
import { api, type ProjectSummary } from "../api.js";
import { CountStat, EmptyNote, ErrorNote, PageHeader, StatusBadge, formatDateTime } from "../components.js";
import { useFetch } from "../hooks.js";
import { STAGE_LABELS } from "../states.js";

export function HomePage(): ReactNode {
  const projects = useFetch(() => api.listProjects());
  const runs = useFetch(() => api.listRuns());
  const memberRunIds = new Set((projects.data ?? []).flatMap((p) => p.project.run_ids));
  const looseRuns = (runs.data ?? []).filter((r) => !memberRunIds.has(r.run_id));
  return (
    <>
      <PageHeader
        title="ホーム"
        subtitle="プロジェクトの状況と、次に取るべき行動"
        action={<a className="button primary" href="#/projects/new">新しいプロジェクトを作成</a>}
      />
      {projects.error !== null && <ErrorNote message={projects.error} />}
      {projects.loading && projects.data === null && <p className="hint">読み込み中…</p>}
      {projects.data !== null && projects.data.length === 0 && (
        <EmptyNote>まだプロジェクトがありません。「新しいプロジェクトを作成」から業務文書を投入してください。</EmptyNote>
      )}
      <div className="card-grid">
        {(projects.data ?? []).map((summary) => <ProjectCard key={summary.project.project_id} summary={summary} />)}
      </div>
      {looseRuns.length > 0 && (
        <>
          <h2 style={{ marginTop: 32, fontSize: 15 }}>プロジェクトに属さない実行</h2>
          <table className="data">
            <thead><tr><th>Run</th><th>状態</th><th>工程</th></tr></thead>
            <tbody>
              {looseRuns.map((run) => (
                <tr key={run.run_id}>
                  <td>{run.run_id}</td>
                  <td><StatusBadge status={run.status} /></td>
                  <td>{STAGE_LABELS[run.status]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </>
  );
}

function ProjectCard({ summary }: { summary: ProjectSummary }): ReactNode {
  const { project, runs, counts } = summary;
  const latest = runs[0];
  return (
    <div className="card project-card">
      <h2><a href={`#/projects/${encodeURIComponent(project.project_id)}`}>{project.name}</a></h2>
      <p className="desc">{project.description === "" ? "説明は未設定です" : project.description}</p>
      <div className="meta-list">
        <span>元文書: {project.documents.join(", ") || "—"}</span>
        <span>実行: {runs.length}件</span>
        <span>更新: {formatDateTime(project.created_at)}</span>
        {latest !== undefined && <span><StatusBadge status={latest.status} /></span>}
      </div>
      {counts !== null && (
        <div className="count-row">
          <CountStat label="ルール" value={counts.rules} />
          <CountStat label="用語" value={counts.glossary} />
          <CountStat label="質問" value={counts.cqs} />
          <CountStat label="公理" value={counts.axioms} />
        </div>
      )}
    </div>
  );
}