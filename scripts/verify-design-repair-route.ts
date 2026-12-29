// RUN-20261228-008 の診断で追加した設計 gate 修復路由（front half）の検証。
// 使い方: bun run scripts/verify-design-repair-route.ts
import { cpSync, mkdtempSync, readFileSync, rmSync, existsSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { GateError } from "../cli/gates.js";
import { designGateFailureOf, parseProvenanceGateFailures, routeDesignGateFailure } from "../cli/design-repair.js";
import { AttemptError } from "../cli/stages.js";
import type { Manifest, RunId } from "../cli/types.js";

const repoRoot = process.cwd();
const sourceRun = join(repoRoot, "workspace/runs/RUN-20261228-008");
const results: string[] = [];
const check = (name: string, ok: boolean, detail = "") => {
  results.push(`${ok ? "ok" : "FAIL"} ${name}${detail === "" ? "" : ` (${detail})`}`);
  if (!ok) process.exitCode = 1;
};

const gate = readFileSync(join(sourceRun, "logs/check-provenance.txt"), "utf-8");
const failures = parseProvenanceGateFailures(gate);
check("parser yields one failure per gate line", failures.length === 15, String(failures.length));
check("failure ids are per-axiom", failures.every((f) => f.failure_id === `DFG-${(f.affected_artifact as { id: string }).id}`));

const wrapped = new AttemptError("gate failed", "raw", new GateError("scripts/check_provenance.py", gate));
check("designGateFailureOf unwraps AttemptError cause", designGateFailureOf(wrapped) !== null);
check("designGateFailureOf ignores plain errors", designGateFailureOf(new Error("x")) === null);
check("designGateFailureOf rejects other gates", designGateFailureOf(new GateError("scripts/check_references.py", gate), "scripts/check_provenance.py") === null);

const runDir = mkdtempSync("/tmp/opencode/design-route-");
cpSync(sourceRun, join(runDir, "run"), { recursive: true });
const manifestPath = join(runDir, "run", "manifest.json");
const manifest = JSON.parse(readFileSync(manifestPath, "utf-8")) as Manifest;
manifest.status = "DESIGNING_ONTOLOGY";
manifest.current_stage = "designing_ontology";
writeFileSync(manifestPath, JSON.stringify(manifest, null, 2));

const ctx = {
  repoRoot,
  runDir: join(runDir, "run"),
  runId: "RUN-20261228-008" as RunId,
  opts: undefined as never,
  runAgent: async () => "",
};
await routeDesignGateFailure(ctx, failures);

const after = JSON.parse(readFileSync(manifestPath, "utf-8")) as Manifest;
check("route lands in REPAIRING with design context", after.status === "REPAIRING" && after.retry.context === "design", `${after.status}/${after.retry.context}`);
check("round failures.json written", existsSync(join(runDir, "run/validation/design-repair-01/failures.json")));
check("schema-gated instance written", existsSync(join(runDir, "run/logs/design-failures.json")));

rmSync(runDir, { recursive: true, force: true });
console.log(results.join("\n"));