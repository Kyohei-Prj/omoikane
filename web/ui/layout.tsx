import type { ReactNode } from "react";
import type { Route } from "./router.js";
import { api } from "./api.js";
import { useFetch } from "./hooks.js";
import { OPEN_STATUSES } from "./states.js";

export interface Crumb {
  label: string;
  href?: string;
}

export function Layout({ route, crumbs, children }: { route: Route; crumbs: Crumb[]; children: ReactNode }): ReactNode {
  return (
    <div className="shell">
      <Sidebar route={route} />
      <main className="main">
        <Breadcrumbs crumbs={crumbs} />
        {children}
      </main>
    </div>
  );
}

function Sidebar({ route }: { route: Route }): ReactNode {
  const homeActive = route.name === "home" || route.name === "new-project";
  const projectActive = route.name === "projects" || route.name === "project" || route.name === "run" || route.name === "issue";
  const issuesActive = route.name === "issues";
  const openCount = useFetch(() => api.listAllIssues(), 30000).data?.filter((issue) => OPEN_STATUSES.has(issue.status)).length ?? 0;
  return (
    <aside className="sidebar" aria-label="グローバルナビゲーション">
      <div className="brand">Knowledge Studio</div>
      <nav>
        <a href="#/" className={homeActive ? "active" : ""}>ホーム</a>
        <a href="#/projects" className={projectActive ? "active" : ""}>プロジェクト</a>
        <a href="#/issues" className={issuesActive ? "active" : ""}>問題・改善事項{openCount > 0 && <span className="nav-count">{openCount}</span>}</a>
        <a href="#/changes" className={route.name === "changes" || route.name === "changeset" || route.name === "version" ? "active" : ""}>変更・バージョン</a>
        <a href="#/settings" className={route.name === "settings" ? "active" : ""}>設定</a>
      </nav>
      <div className="spacer" />
    </aside>
  );
}

function Breadcrumbs({ crumbs }: { crumbs: Crumb[] }): ReactNode {
  return (
    <nav className="breadcrumbs" aria-label="パンくずリスト">
      {crumbs.map((crumb, index) => (
        <span key={`${crumb.label}-${index}`}>
          {index > 0 && <span className="sep"> / </span>}
          {crumb.href === undefined ? crumb.label : <a href={crumb.href}>{crumb.label}</a>}
        </span>
      ))}
    </nav>
  );
}