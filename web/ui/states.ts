import type { PipelineState } from "../../cli/types.js";

export type ViewGroup = "running" | "awaiting" | "needs-review" | "failed" | "completed";

export const VIEW_GROUPS: Record<PipelineState, ViewGroup> = {
  INGESTING: "running", EXTRACTING_RULES: "running", GENERATING_CQ: "running", DEFINING_TERMS: "running",
  DESIGNING_ONTOLOGY: "running", GENERATING_SPARQL: "running", VALIDATING: "running", REPAIRING: "running",
  AUDITING_FIDELITY: "running", AWAITING_APPROVAL: "awaiting", NEEDS_REVIEW: "needs-review",
  FAILED: "failed", COMPLETED: "completed",
};

export const STATE_LABELS: Record<PipelineState, string> = {
  INGESTING: "文書を読み込んでいます",
  EXTRACTING_RULES: "業務ルールを抽出しています",
  AWAITING_APPROVAL: "業務上の判断を確認しています",
  GENERATING_CQ: "業務上の質問を整理しています",
  DEFINING_TERMS: "用語を定義しています",
  DESIGNING_ONTOLOGY: "知識モデルを構築しています",
  GENERATING_SPARQL: "質問への回答方法を生成しています",
  VALIDATING: "知識モデルを検証しています",
  REPAIRING: "検出された問題を修復しています",
  AUDITING_FIDELITY: "原文との整合性を確認しています",
  COMPLETED: "生成が完了しました",
  FAILED: "生成に失敗しました",
  NEEDS_REVIEW: "確認が必要です",
};

export const GROUP_META: Record<ViewGroup, { label: string; icon: string }> = {
  running: { label: "実行中", icon: "⟳" },
  awaiting: { label: "判断待ち", icon: "⏸" },
  "needs-review": { label: "要確認", icon: "⚠" },
  failed: { label: "失敗", icon: "✕" },
  completed: { label: "完了", icon: "✓" },
};

export const TERMINAL_STATES: ReadonlySet<PipelineState> = new Set(["COMPLETED", "FAILED", "NEEDS_REVIEW"]);

export const STAGE_ARTIFACTS: Partial<Record<PipelineState, string[]>> = {
  EXTRACTING_RULES: ["rules"],
  GENERATING_CQ: ["cqs"],
  DEFINING_TERMS: ["glossary"],
  DESIGNING_ONTOLOGY: ["assertions", "ontology_ttl"],
  GENERATING_SPARQL: ["queries"],
  VALIDATING: ["validation"],
  AUDITING_FIDELITY: ["fidelity"],
  COMPLETED: ["report"],
};

export const ARTIFACT_LINKS: { manifestKey: string; serveKey: string; label: string }[] = [
  { manifestKey: "rules", serveKey: "rules", label: "業務ルール" },
  { manifestKey: "cqs", serveKey: "cqs", label: "業務上の質問" },
  { manifestKey: "glossary", serveKey: "glossary", label: "用語" },
  { manifestKey: "assertions", serveKey: "assertions", label: "公理の根拠" },
  { manifestKey: "ontology_ttl", serveKey: "ttl", label: "オントロジー (TTL)" },
  { manifestKey: "queries", serveKey: "queries", label: "質問への回答方法" },
  { manifestKey: "validation", serveKey: "validation", label: "検証結果" },
  { manifestKey: "fidelity", serveKey: "fidelity", label: "忠実性監査" },
];

export const REPORT_LINK = { manifestKey: "report", serveKey: "report", label: "レポート" };

export const CATEGORY_LABELS: Record<string, string> = {
  MISSING_KNOWLEDGE: "知識の不足",
  INCORRECT_KNOWLEDGE: "知識の内容違い",
  AMBIGUOUS_KNOWLEDGE: "解釈の曖昧さ",
  SOURCE_MISMATCH: "原文との不整合",
  UNANSWERABLE_QUESTION: "答えられない質問",
  STRUCTURAL_PROBLEM: "構造上の問題",
  EXTERNAL_FINDING: "外部システムの指摘",
  PROVENANCE_PROBLEM: "根拠の問題",
};

export const SEVERITY_LABELS: Record<string, string> = { high: "高", medium: "中", low: "低" };

export const STATUS_LABELS: Record<string, string> = {
  OPEN: "未対応",
  INVESTIGATING: "確認中",
  NEEDS_DECISION: "判断待ち",
  PROPOSED: "修正提案あり",
  APPLIED: "適用済み",
  VERIFIED: "検証済み",
  DEFERRED: "対応保留",
  ACCEPTED: "受容済み",
};

export const OPEN_STATUSES: ReadonlySet<string> = new Set(["OPEN", "INVESTIGATING", "NEEDS_DECISION", "PROPOSED"]);

export const SOURCE_KIND_LABELS: Record<string, string> = {
  FIDELITY: "忠実性監査",
  VALIDATION: "検証",
  USER: "ユーザーの指摘",
};

export const STAGE_ORDER: PipelineState[] = [
  "INGESTING", "EXTRACTING_RULES", "AWAITING_APPROVAL", "GENERATING_CQ", "DEFINING_TERMS",
  "DESIGNING_ONTOLOGY", "GENERATING_SPARQL", "VALIDATING", "REPAIRING", "AUDITING_FIDELITY", "COMPLETED",
];

export const STAGE_LABELS: Record<PipelineState, string> = {
  INGESTING: "文書を読み込む",
  EXTRACTING_RULES: "業務ルールを抽出する",
  AWAITING_APPROVAL: "業務上の判断を確認する",
  GENERATING_CQ: "業務上の質問を整理する",
  DEFINING_TERMS: "用語を定義する",
  DESIGNING_ONTOLOGY: "知識モデルを構築する",
  GENERATING_SPARQL: "質問への回答方法を生成する",
  VALIDATING: "知識モデルを検証する",
  REPAIRING: "検出された問題を修復する",
  AUDITING_FIDELITY: "原文との整合性を確認する",
  COMPLETED: "生成が完了した",
  FAILED: "失敗",
  NEEDS_REVIEW: "確認が必要",
};