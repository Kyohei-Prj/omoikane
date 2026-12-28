import type { ReactNode } from "react";
import { api, type ProjectSummary } from "../api.js";
import { EmptyNote, ErrorNote, PageHeader, StatusBadge, formatDateTime } from "../components.js";
import { useFetch } from "../hooks.js";

export function ProjectsPage(): ReactNode {
  const projects = useFetch(() => api.listProjects());
  return (
    <>
      <PageHeader
        title="プロジェクト"
        subtitle="業務領域・知識体系を管理する単位"
        action={<a className="button primary" href="#/projects/new">新しいプロジェクトを作成</a>}
      />
      {projects.error !== null && <ErrorNote message={projects.error} />}
      {projects.loading && projects.data === null && <p className="hint">読み込み中…</p>}
      {projects.data !== null && projects.data.length === 0 && <EmptyNote>プロジェクトがありません。</EmptyNote>}
      {projects.data !== null && projects.data.length > 0 && <ProjectTable summaries={projects.data} />}
    </>
  );
}

function ProjectTable({ summaries }: { summaries: ProjectSummary[] }): ReactNode {
  return (
    <table className="data">
      <thead>
        <tr><th>プロジェクト名</th><th>元文書</th><th>実行</th><th>最新の状態</th><th>作成日</th></tr>
      </thead>
      <tbody>
        {summaries.map((summary) => <ProjectRow key={summary.project.project_id} summary={summary} />)}
      </tbody>
    </table>
  );
}

function ProjectRow({ summary }: { summary: ProjectSummary }): ReactNode {
  const { project, runs } = summary;
  const latest = runs[0];
  return (
    <tr>
      <td><a href={`#/projects/${encodeURIComponent(project.project_id)}`}>{project.name}</a></td>
      <td>{project.documents.join(", ") || "—"}</td>
      <td>{runs.length}件</td>
      <td>{latest === undefined ? "—" : <StatusBadge status={latest.status} />}</td>
      <td>{formatDateTime(project.created_at)}</td>
    </tr>
  );
}