import { createInterface } from "node:readline";
import { appendEvent, readRunJson, readRunText, transition, writeRunJson, writeRunText } from "./gates.js";
import { asRecord, type JsonRecord, type PipelineCtx } from "./types.js";

export type ReviewOutcome = "approved" | "paused";

interface ReviewItem extends JsonRecord {
  item_id: string;
  status: string;
  judgment_questions: JsonRecord[];
}

interface ReviewData extends JsonRecord {
  run_id: string;
  approved_at: string | null;
  items: ReviewItem[];
}

function parseReview(value: unknown): ReviewData {
  const record = asRecord(value, "review");
  if (!Array.isArray(record.items)) throw new Error("review.items must be an array");
  return { ...record, run_id: String(record.run_id ?? ""), approved_at: typeof record.approved_at === "string" ? record.approved_at : null, items: record.items.map(parseReviewItem) };
}

function parseReviewItem(value: unknown): ReviewItem {
  const record = asRecord(value, "review item");
  const questions = Array.isArray(record.judgment_questions) ? record.judgment_questions.map((q) => asRecord(q, "judgment_question")) : [];
  return {
    ...record,
    item_id: typeof record.item_id === "string" ? record.item_id : "",
    status: typeof record.status === "string" ? record.status : "",
    judgment_questions: questions,
  };
}

function loadReview(ctx: PipelineCtx): ReviewData {
  return parseReview(readRunJson(ctx, "review/review.json"));
}

function printItem(item: ReviewItem): void {
  console.log(`\n[${item.item_id}] ${String(item.summary ?? "")}`);
  for (const question of item.judgment_questions) printQuestion(question);
}

function printQuestion(question: JsonRecord): void {
  console.log(`Q: ${String(question.question ?? "")}`);
  const interpretations = Array.isArray(question.interpretations) ? question.interpretations : [];
  interpretations.forEach((text, index) => console.log(`  ${index + 1}. ${String(text)}`));
}

async function readAnswers(items: ReviewItem[]): Promise<string[] | null> {
  const rl = createInterface({ input: process.stdin, terminal: false });
  const iterator = rl[Symbol.asyncIterator]();
  const answers: string[] = [];
  try {
    for (const item of items) {
      printItem(item);
      const next = await iterator.next();
      if (next.done) return null;
      answers.push(next.value);
    }
    return answers;
  } finally {
    rl.close();
  }
}

function applyAnswer(item: ReviewItem, answer: string): void {
  const trimmed = answer.trim();
  if (trimmed === "" || trimmed.toLowerCase() === "unspecified") {
    item.resolution = "UNSPECIFIED";
    item.resolution_status = "UNSPECIFIED";
  } else {
    item.resolution = trimmed;
    item.resolution_status = "RESOLVED";
  }
}

function applyProxy(item: ReviewItem): void {
  item.resolution = "UNSPECIFIED";
  item.resolution_status = "UNSPECIFIED";
}

function resolutionByAmbiguity(review: ReviewData): Map<string, string> {
  const map = new Map<string, string>();
  for (const item of review.items) {
    if (typeof item.resolution !== "string") continue;
    for (const question of item.judgment_questions) {
      if (typeof question.ambiguity_id === "string") map.set(question.ambiguity_id, item.resolution);
    }
  }
  return map;
}

function backfillRules(ctx: PipelineCtx, review: ReviewData): void {
  const byAmbiguity = resolutionByAmbiguity(review);
  if (byAmbiguity.size === 0) return;
  const rules = JSON.parse(readRunText(ctx, "rules/rules.json")) as unknown;
  if (!Array.isArray(rules)) throw new Error("rules/rules.json must be an array");
  for (const rule of rules) backfillRule(rule, byAmbiguity);
  writeRunJson(ctx, "rules/rules.json", rules);
}

function backfillRule(rule: unknown, byAmbiguity: Map<string, string>): void {
  if (typeof rule !== "object" || rule === null) return;
  const ambiguities = (rule as { ambiguities?: unknown }).ambiguities;
  if (!Array.isArray(ambiguities)) return;
  for (const ambiguity of ambiguities) backfillAmbiguity(ambiguity, byAmbiguity);
}

function backfillAmbiguity(ambiguity: unknown, byAmbiguity: Map<string, string>): void {
  if (typeof ambiguity !== "object" || ambiguity === null) return;
  const record = ambiguity as JsonRecord;
  const resolution = typeof record.ambiguity_id === "string" ? byAmbiguity.get(record.ambiguity_id) : undefined;
  if (resolution !== undefined) record.resolution = resolution;
}

function writeApproval(ctx: PipelineCtx, review: ReviewData, mode: string): void {
  const needs = review.items.filter((item) => item.judgment_questions.length > 0).map((item) => item.item_id);
  const text = [`approved_at=${String(review.approved_at)}`, `mode=${mode}`, `run_id=${ctx.runId}`, `items=${needs.join(",")}`, ""].join("\n");
  writeRunText(ctx, "logs/approval.txt", text);
}

async function finishReview(ctx: PipelineCtx, review: ReviewData, mode: string): Promise<"approved"> {
  review.approved_at = new Date().toISOString();
  writeRunJson(ctx, "review/review.json", review);
  backfillRules(ctx, review);
  writeApproval(ctx, review, mode);
  await transition(ctx, "approve");
  appendEvent(ctx, "review-approved", { status: "GENERATING_CQ", message: mode });
  return "approved";
}

export async function runReviewGate(ctx: PipelineCtx): Promise<ReviewOutcome> {
  const review = loadReview(ctx);
  if (ctx.opts.proxyApprove) {
    for (const item of review.items.filter((entry) => entry.status === "NEEDS_REVIEW")) applyProxy(item);
    return finishReview(ctx, review, "proxy-approve");
  }
  const asked = review.items.filter((item) => item.judgment_questions.length > 0);
  const answers = await readAnswers(asked);
  if (answers === null) {
    appendEvent(ctx, "review-paused", { message: "EOF at approval gate" });
    return "paused";
  }
  asked.forEach((item, index) => applyAnswer(item, answers[index]));
  return finishReview(ctx, review, "interactive");
}

export async function bulkApproveUnspecified(ctx: PipelineCtx): Promise<void> {
  const review = loadReview(ctx);
  for (const item of review.items.filter((entry) => entry.status === "NEEDS_REVIEW")) applyProxy(item);
  await finishReview(ctx, review, "approve-unspecified");
}
