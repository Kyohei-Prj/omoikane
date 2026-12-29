import { join } from "node:path";
import { GateError, schemaGate, transition, writeRunJson } from "./gates.js";
import { firstFailureId, numberedDirCount, parseFailuresValue, writeNeedsReview } from "./repair.js";
import { AttemptError } from "./stages.js";
import type { Manifest, PipelineCtx } from "./types.js";

const AXIOM_LINE = /^(AX-\d{4}): (.+)$/;

export function designGateFailureOf(error: unknown, script?: string): GateError | null {
  const cause = error instanceof AttemptError ? error.cause : error;
  if (!(cause instanceof GateError)) return null;
  return script === undefined || cause.script === script ? cause : null;
}

export function parseProvenanceGateFailures(output: string): Record<string, unknown>[] {
  const lines = output.split("\n").map((line) => AXIOM_LINE.exec(line.trim()));
  return lines
    .filter((match): match is RegExpExecArray => match !== null)
    .map((match) => provenanceFailure(match[1], match[2]));
}

export async function routeDesignGateFailure(ctx: PipelineCtx, failures: Record<string, unknown>[]): Promise<void> {
  const roundRel = designRoundRel(ctx);
  writeRunJson(ctx, `${roundRel}/failures.json`, { failures });
  writeRunJson(ctx, "logs/design-failures.json", failures);
  await schemaGate(ctx, "schemas/failure.schema.json", "logs/design-failures.json", "validate-design-failures");
  const manifest = await transitionDesignFailed(ctx, firstFailureId(parseFailuresValue(failures)));
  if (manifest.status === "NEEDS_REVIEW") writeNeedsReview(ctx, parseFailuresValue(failures));
}

async function transitionDesignFailed(ctx: PipelineCtx, failureId: string | undefined): Promise<Manifest> {
  return failureId === undefined ? transition(ctx, "design_failed") : transition(ctx, "design_failed", failureId);
}

function provenanceFailure(axiomId: string, message: string): Record<string, unknown> {
  return {
    failure_id: `DFG-${axiomId}`,
    failure_type: "ASSERTION_FAILED",
    root_cause: { category: "ONTOLOGY_ISSUE", confidence: 0.9, reason: message },
    affected_artifact: { type: "AXIOM", id: axiomId },
    evidence: [message],
    repair: {
      agent: "ontology-engineer",
      scope: "ENTITY",
      target: axiomId,
      change_type: "REPLACE_ENTITY",
      instruction: `${message} を最小パッチで修正する。BUSINESS_EVIDENCE の citation が原因の場合は裏付けルール statement または原文の verbatim 引用を使い、レビュー解決や解釈の注記を付加しない。`,
      invariants: ["対象外公理の維持", "derived_from の維持", "rule_id / cq_id の維持"],
    },
    regression_tests: ["check_provenance"],
  };
}

export function designRoundRel(ctx: PipelineCtx): string {
  return `validation/design-repair-${String(numberedDirCount(join(ctx.runDir, "validation"), "design-repair") + 1).padStart(2, "0")}`;
}