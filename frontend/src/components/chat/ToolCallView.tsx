import type { ChatItem } from "../../types/chat";

type ToolCallData = Extract<ChatItem, { kind: "tool" }>;

const STAGE_LABELS: Record<string, string> = {
  extract_rules: "Extracting rules",
  generate_cq: "Generating competency questions",
  define_terms: "Defining terms",
  design_ontology: "Designing ontology",
  audit_fidelity: "Auditing fidelity",
  generate_sparql: "Generating SPARQL queries",
};

const TOOL_LABELS: Record<string, string> = {
  pipeline_status: "Checking pipeline status",
  open_run: "Opening run",
  run_validation_cycle: "Running validation cycle",
  diagnose_validation_failure: "Diagnosing validation failure",
  run_repair: "Repairing",
  request_approval: "Requesting approval",
  request_human_review: "Asking for a decision",
  record_review_decision: "Recording review decision",
  generate_report: "Generating report",
  fail_run: "Marking run failed",
};

export function ToolCallView({ item }: { item: ToolCallData }) {
  return (
    <div className="self-start rounded-full border border-zinc-700 px-3 py-1 text-xs text-zinc-400">
      🔧 {toolLabel(item)} {item.done ? "✓" : "…"}
    </div>
  );
}

function toolLabel(item: ToolCallData): string {
  if (item.name === "run_stage") return stageLabel(item.args);
  return TOOL_LABELS[item.name] ?? item.name;
}

function stageLabel(args?: string): string {
  const stage = stageFromArgs(args);
  return stage === null ? "Running pipeline stage" : STAGE_LABELS[stage] ?? `Running ${stage}`;
}

function stageFromArgs(args?: string): string | null {
  if (args === undefined || args === "") return null;
  try {
    const parsed = JSON.parse(args) as { stage?: unknown };
    return typeof parsed.stage === "string" ? parsed.stage : null;
  } catch {
    return null;
  }
}
