import { createRoot } from "react-dom/client";
import { Shell } from "./layout.js";
import { useHashRoute, type Route } from "./router.js";
import { HomePage } from "./pages/home.js";
import { NewProjectPage } from "./pages/new-project.js";
import { ProjectWorkspace } from "./pages/project.js";
import { RunWorkspace } from "./pages/workspace.js";
import { ChangeSetPage } from "./pages/changesets.js";
import { VersionPage } from "./pages/versions.js";
import { SettingsPage } from "./pages/settings.js";
import { NotFoundPage } from "./pages/not-found.js";
import type { ReactNode } from "react";
import "./styles.css";

function App(): ReactNode {
  const route = useHashRoute();
  return <Shell route={route}>{pageOf(route)}</Shell>;
}

function pageOf(route: Route): ReactNode {
  switch (route.name) {
    case "home": return <HomePage />;
    case "new-project": return <NewProjectPage />;
    case "project": return <ProjectWorkspace projectId={route.projectId} />;
    case "run": return <RunWorkspace key={route.runId} runId={route.runId} />;
    case "changeset": return <ChangeSetPage changeSetId={route.changeSetId} />;
    case "version": return <VersionPage versionId={route.versionId} />;
    case "settings": return <SettingsPage />;
    default: return <NotFoundPage />;
  }
}

const rootElement = document.getElementById("root");
if (rootElement !== null) createRoot(rootElement).render(<App />);