import { ArtifactPane } from "../artifacts/ArtifactPane";
import { ChatPane } from "./ChatPane";
import { Sidebar } from "./Sidebar";
import { useLayoutStore } from "../../stores/layoutStore";

export function AppShell() {
  const sidebarOpen = useLayoutStore((state) => state.sidebarOpen);
  const artifactOpen = useLayoutStore((state) => state.artifactOpen);

  const classes = [
    "app-shell",
    sidebarOpen ? "" : "sidebar-collapsed",
    artifactOpen ? "" : "artifact-collapsed",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      <Sidebar />
      <ChatPane />
      <ArtifactPane />
    </div>
  );
}
