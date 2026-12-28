import assert from "node:assert/strict";

const BASE = process.env.WEB_BASE ?? "http://localhost:4399";
const PROJECT = process.env.WEB_PROJECT ?? "PROJ-20261228-002";
const RUN = process.env.WEB_RUN ?? "RUN-20261228-005";

async function get(path) {
  const response = await fetch(`${BASE}${path}`);
  return { status: response.status, body: await response.json().catch(() => null) };
}

async function post(path, body) {
  const response = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
  return { status: response.status, body: await response.json().catch(() => null) };
}

const checks = [];
function check(name, condition) {
  checks.push([name, condition]);
  console.log(`${condition ? "ok" : "FAIL"} ${name}`);
}

const projects = await get("/api/projects");
check("projects list 200", projects.status === 200 && Array.isArray(projects.body));

const issues = await get(`/api/projects/${PROJECT}/issues`);
check("issues list 200", issues.status === 200 && Array.isArray(issues.body));

const changesets = await get("/api/changesets");
check("changesets list 200", changesets.status === 200 && Array.isArray(changesets.body));

const versions = await get(`/api/projects/${PROJECT}/versions`);
check("versions list 200", versions.status === 200 && Array.isArray(versions.body));
const versionId = versions.body?.[0]?.version_id;
check("version id present", typeof versionId === "string");

for (const family of ["rules", "cqs", "glossary", "ontology", "queries"]) {
  const file = await get(`/api/versions/${versionId}/files/${family}`);
  check(`version file ${family} 200`, file.status === 200);
}

const detail = await get(`/api/projects/${PROJECT}/issues/${issues.body?.[0]?.issue_id ?? ""}`);
check("issue detail 200 with evidence", detail.status === 200 && Array.isArray(detail.body?.evidence));

const diff = await get(`/api/projects/${PROJECT}/imports/IMP-001/diff?run_id=${RUN}`);
check("import diff 200", diff.status === 200);
check("import diff has classes diff", Array.isArray(diff.body?.diff?.classes?.added));

const derive1 = await post(`/api/projects/${PROJECT}/issues/derive`);
const derive2 = await post(`/api/projects/${PROJECT}/issues/derive`);
check("derive idempotent", derive2.body?.created === 0 && derive2.body?.updated === 0);

const foreign = await post(`/api/projects/${PROJECT}/versions`, { run_id: "RUN-20261227-E2E" });
check("version from foreign run 400", foreign.status === 400);

const noValidation = await post("/api/projects/PROJ-20261228-001/versions", { run_id: "RUN-20261228-004" });
check("version without passed validation 409", noValidation.status === 409);

const staleApply = await post(`/api/runs/${RUN}/chat/proposals/PROP-005/apply`);
check("apply on non-pending proposal 409", staleApply.status === 409);

const traversal = await get(`/api/versions/${versionId}/files/rules%2f..%2fetc`);
check("traversal probe on family 404", traversal.status === 404);
const idTraversal = await get("/api/changesets/%2e%2e%2f%2e%2e");
check("traversal probe on id 404", idTraversal.status === 404);

const derived = await post(`/api/projects/${PROJECT}/issues/derive`);
check("derive includes transition counts", derived.status === 200 && derived.body?.transitions !== undefined);
const fid001 = await get(`/api/projects/${PROJECT}/issues/ISSUE-20261228-005-FID-001`);
check("changeset-linked issue advanced", fid001.status === 404 || ["APPLIED", "VERIFIED"].includes(fid001.body?.issue?.status));

const settings0 = await get("/api/settings");
check("settings get 200", settings0.status === 200 && typeof settings0.body === "object");
const badThinking = await post("/api/settings", { thinking: "bogus" });
check("settings invalid thinking 400", badThinking.status === 400);
const badUrl = await post("/api/settings", { baseUrl: "not-a-url" });
check("settings invalid baseUrl 400", badUrl.status === 400);
const badKey = await post("/api/settings", { nope: 1 });
check("settings unknown key 400", badKey.status === 400);
const badInt = await post("/api/settings", { timeoutMs: -5 });
check("settings negative timeout 400", badInt.status === 400);
const cleared = await post("/api/settings", { model: null, thinking: null, baseUrl: null, contextWindow: null, timeoutMs: null });
check("settings clear 200", cleared.status === 200 && cleared.body?.model === null);

const analysis = await get(`/api/projects/${PROJECT}/imports/IMP-001/analysis`);
check("import analysis endpoint 200", analysis.status === 200 && (analysis.body?.analysis === null || Array.isArray(analysis.body?.analysis?.findings)));

const failed = checks.filter(([, ok]) => !ok);
console.log(`${checks.length - failed.length}/${checks.length} checks passed`);
process.exit(failed.length === 0 ? 0 : 1);