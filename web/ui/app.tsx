import { createRoot } from "react-dom/client";
import { Layout, type Crumb } from "./layout.js";
import { useHashRoute, type Route } from "./router.js";
import { HomePage } from "./pages/home.js";
import { ProjectsPage } from "./pages/projects.js";
import { NewProjectPage } from "./pages/new-project.js";
import { ProjectPage } from "./pages/project.js";
import { RunPage } from "./pages/run.js";
import { IssuesPage } from "./pages/issues.js";
import { IssueDetailPage } from "./pages/issue-detail.js";
import { ChangeSetsPage, ChangeSetPage } from "./pages/changesets.js";
import { VersionPage } from "./pages/versions.js";
import { SettingsPage } from "./pages/settings.js";
import { NotFoundPage } from "./pages/not-found.js";
import type { ReactNode } from "react";
import "./styles.css";

function App(): ReactNode {
  const route = useHashRoute();
  const { page, crumbs } = viewFor(route);
  return <Layout route={route} crumbs={crumbs}>{page}</Layout>;
}

function viewFor(route: Route): { page: ReactNode; crumbs: Crumb[] } {
  switch (route.name) {
    case "home": return { page: <HomePage />, crumbs: [{ label: "ホーム" }] };
    case "projects": return { page: <ProjectsPage />, crumbs: [{ label: "ホーム", href: "#/" }, { label: "プロジェクト" }] };
    case "new-project": return { page: <NewProjectPage />, crumbs: homeProjectCrumbs().concat([{ label: "新規プロジェクト" }]) };
    case "project": return { page: <ProjectPage projectId={route.projectId} />, crumbs: homeProjectCrumbs().concat([{ label: "プロジェクト詳細" }]) };
    case "run": return { page: <RunPage runId={route.runId} />, crumbs: homeProjectCrumbs().concat([{ label: route.runId }]) };
    case "issues": return { page: <IssuesPage />, crumbs: [{ label: "ホーム", href: "#/" }, { label: "問題・改善事項" }] };
    case "issue": return { page: <IssueDetailPage projectId={route.projectId} issueId={route.issueId} />, crumbs: homeProjectCrumbs().concat([{ label: "問題・改善事項", href: "#/issues" }, { label: route.issueId }]) };
    case "changes": return { page: <ChangeSetsPage />, crumbs: [{ label: "ホーム", href: "#/" }, { label: "変更" }] };
    case "changeset": return { page: <ChangeSetPage changeSetId={route.changeSetId} />, crumbs: [{ label: "ホーム", href: "#/" }, { label: "変更", href: "#/changes" }, { label: route.changeSetId }] };
    case "version": return { page: <VersionPage versionId={route.versionId} />, crumbs: [{ label: "ホーム", href: "#/" }, { label: "変更・バージョン", href: "#/changes" }, { label: route.versionId }] };
    case "settings": return { page: <SettingsPage />, crumbs: [{ label: "ホーム", href: "#/" }, { label: "設定" }] };
    default: return { page: <NotFoundPage />, crumbs: [{ label: "ホーム", href: "#/" }] };
  }
}

function homeProjectCrumbs(): Crumb[] {
  return [{ label: "ホーム", href: "#/" }, { label: "プロジェクト", href: "#/projects" }];
}

const rootElement = document.getElementById("root");
if (rootElement !== null) createRoot(rootElement).render(<App />);