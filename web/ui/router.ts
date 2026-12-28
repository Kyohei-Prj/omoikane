import { useEffect, useState } from "react";

export type Route =
  | { name: "home" }
  | { name: "projects" }
  | { name: "new-project" }
  | { name: "project"; projectId: string }
  | { name: "run"; runId: string }
  | { name: "not-found" };

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts.length === 0) return { name: "home" };
  if (parts[0] === "projects") return projectsRoute(parts);
  if (parts[0] === "runs" && parts.length === 2) return { name: "run", runId: safeDecode(parts[1]) };
  return { name: "not-found" };
}

function projectsRoute(parts: string[]): Route {
  if (parts.length === 1) return { name: "projects" };
  if (parts.length !== 2) return { name: "not-found" };
  if (parts[1] === "new") return { name: "new-project" };
  return { name: "project", projectId: safeDecode(parts[1]) };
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