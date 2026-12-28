import { useEffect, useState } from "react";

export type Route =
  | { name: "home" }
  | { name: "projects" }
  | { name: "new-project" }
  | { name: "project"; projectId: string }
  | { name: "run"; runId: string }
  | { name: "issues" }
  | { name: "issue"; projectId: string; issueId: string }
  | { name: "changes" }
  | { name: "changeset"; changeSetId: string }
  | { name: "version"; versionId: string }
  | { name: "settings" }
  | { name: "not-found" };

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts.length === 0) return { name: "home" };
  if (parts[0] === "issues" && parts.length === 1) return { name: "issues" };
  if (parts[0] === "changes") return parts.length === 1 ? { name: "changes" } : parts.length === 2 ? { name: "changeset", changeSetId: safeDecode(parts[1]) } : { name: "not-found" };
  if (parts[0] === "versions" && parts.length === 2) return { name: "version", versionId: safeDecode(parts[1]) };
  if (parts[0] === "settings" && parts.length === 1) return { name: "settings" };
  if (parts[0] === "projects") return projectsRoute(parts);
  if (parts[0] === "runs" && parts.length === 2) return { name: "run", runId: safeDecode(parts[1]) };
  return { name: "not-found" };
}

function projectsRoute(parts: string[]): Route {
  if (parts.length === 1) return { name: "projects" };
  if (parts[1] === "new" && parts.length === 2) return { name: "new-project" };
  if (parts.length === 4 && parts[2] === "issues") return { name: "issue", projectId: safeDecode(parts[1]), issueId: safeDecode(parts[3]) };
  if (parts.length === 2) return { name: "project", projectId: safeDecode(parts[1]) };
  return { name: "not-found" };
}

function safeDecode(value: string): string {
  try { return decodeURIComponent(value); } catch { return value; }
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}