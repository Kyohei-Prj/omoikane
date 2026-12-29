import { useState, type ReactNode } from "react";
import type { Route } from "./router.js";
import { api, type ProjectSummary } from "./api.js";
import { useFetch } from "./hooks.js";
import { GROUP_META, VIEW_GROUPS } from "./states.js";
import type { PipelineState } from "../../cli/types.js";

export function Shell({ route, children }: { route: Route; children: ReactNode }): ReactNode {
  return (
    <div className="shell">
      <Sidebar route={route} />
      <main className={`main${route.name === "run" ? " main-flush" : ""}`}>{children}</main>
    </div>
  );
}

function Sidebar({ route }: { route: Route }): ReactNode {
  const projects = useFetch(() => api.listProjects(), 15000);
  const [collapsed, setCollapsed] = useState(() => sessionStorage.getItem("sidebar-collapsed") === "1");
  const toggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    sessionStorage.setItem("sidebar-collapsed", next ? "1" : "0");
  };
  return (
    <aside className={`sidebar${collapsed ? " collapsed" : ""}`} aria-label="プロジェクトナビゲーション">
      <div className="brand">
        <a href="#/">omoikane</a>
        <button type="button" className="sidebar-toggle" onClick={toggle} aria-label={collapsed ? "サイドバーを開く" : "サイドバーを閉じる"}>{collapsed ? "»" : "«"}</button>
      </div>
      <a className="button primary sidebar-new" href="#/new">＋ 新しいプロジェクト</a>
      <nav className="tree-nav" aria-label="プロジェクトとRun">
        {(projects.data ?? []).map((summary) => <ProjectNode key={summary.project.project_id} summary={summary} route={route} />)}
      </nav>
      <div className="spacer" />
      <nav>
        <a href="#/settings" className={route.name === "settings" ? "active" : ""}>設定</a>
      </nav>
    </aside>
  );
}

function ProjectNode({ summary, route }: { summary: ProjectSummary; route: Route }): ReactNode {
  const { project, runs } = summary;
  const active = route.name === "project" && route.projectId === project.project_id;
  return (
    <div className="tree-project">
      <a href={`#/p/${encodeURIComponent(project.project_id)}`} className={active ? "active" : ""} title={project.name}>{project.name}</a>
      {runs.map((run) => (
        <RunNode key={run.run_id} runId={run.run_id} status={run.status} active={route.name === "run" && route.runId === run.run_id} />
      ))}
    </div>
  );
}

function RunNode({ runId, status, active }: { runId: string; status: PipelineState; active: boolean }): ReactNode {
  const group = GROUP_META[VIEW_GROUPS[status]];
  return (
    <a href={`#/r/${encodeURIComponent(runId)}`} className={`tree-run${active ? " active" : ""}`} title={`${runId}・${group.label}`}>
      <span className="tree-dot" aria-hidden>{group.icon}</span>
      {runId.replace(/^RUN-/, "")}
    </a>
  );
}