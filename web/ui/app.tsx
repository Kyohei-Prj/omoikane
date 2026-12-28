import { createRoot } from "react-dom/client";
import { Layout, type Crumb } from "./layout.js";
import { useHashRoute, type Route } from "./router.js";
import { HomePage } from "./pages/home.js";
import { ProjectsPage } from "./pages/projects.js";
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
    default: return { page: <NotFoundPage />, crumbs: [{ label: "ホーム", href: "#/" }] };
  }
}

const rootElement = document.getElementById("root");
if (rootElement !== null) createRoot(rootElement).render(<App />);