import { useEffect, useState } from "react";

export type Route =
  | { name: "home" }
  | { name: "new-project" }
  | { name: "project"; projectId: string }
  | { name: "run"; runId: string }
  | { name: "changeset"; changeSetId: string }
  | { name: "version"; versionId: string }
  | { name: "settings" }
  | { name: "not-found" };

export function parseHash(hash: string): Route {
  const parts = redirectOf(hash.replace(/^#\/?/, "").split("/").filter(Boolean));
  if (parts.length === 0) return { name: "home" };
  if (parts[0] === "new" && parts.length === 1) return { name: "new-project" };
  if (parts[0] === "settings" && parts.length === 1) return { name: "settings" };
  if (parts[0] === "p" && parts.length === 2) return { name: "project", projectId: safeDecode(parts[1]) };
  if (parts[0] === "r" && parts.length === 2) return { name: "run", runId: safeDecode(parts[1]) };
  if (parts[0] === "changes" && parts.length === 2) return { name: "changeset", changeSetId: safeDecode(parts[1]) };
  if (parts[0] === "versions" && parts.length === 2) return { name: "version", versionId: safeDecode(parts[1]) };
  return { name: "not-found" };
}

const LEGACY_REDIRECTS: Record<string, (rest: string[]) => string[]> = {
  projects: (rest) => (rest[0] === "new" ? ["new"] : rest.length >= 1 ? ["p", rest[0]] : []),
  runs: (rest) => (rest.length >= 1 ? ["r", rest[0]] : []),
  issues: () => [],
  changes: (rest) => (rest.length >= 1 ? ["changes", rest[0]] : []),
};

function redirectOf(parts: string[]): string[] {
  const [head, ...rest] = parts;
  const redirect = head !== undefined ? LEGACY_REDIRECTS[head] : undefined;
  return redirect === undefined ? parts : redirect(rest);
}

function safeDecode(value: string): string {
  try { return decodeURIComponent(value); } catch { return value; }
}

function canonicalizeHash(): void {
  const raw = window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const next = `#/${redirectOf(raw).join("/")}`;
  if (next !== window.location.hash) window.history.replaceState(null, "", next);
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState(() => { canonicalizeHash(); return parseHash(window.location.hash); });
  useEffect(() => {
    const onChange = () => { canonicalizeHash(); setRoute(parseHash(window.location.hash)); };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}