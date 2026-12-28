import type { ReactNode } from "react";
import type { Route } from "./router.js";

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
  const projectActive = route.name === "projects" || route.name === "project" || route.name === "run";
  return (
    <aside className="sidebar" aria-label="グローバルナビゲーション">
      <div className="brand">Knowledge Studio</div>
      <nav>
        <a href="#/" className={homeActive ? "active" : ""}>ホーム</a>
        <a href="#/projects" className={projectActive ? "active" : ""}>プロジェクト</a>
      </nav>
      <div className="spacer" />
      <a className="legacy-link" href="/console">実行コンソール（旧）</a>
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