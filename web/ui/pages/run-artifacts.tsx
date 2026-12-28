import { useState, type ReactNode } from "react";
import { artifactUrl } from "../api.js";
import { ErrorNote } from "../components.js";
import { useFetch } from "../hooks.js";
import { CreateIssueDialog } from "./project.js";

const TABS = [
  { key: "rules", label: "業務ルール" },
  { key: "cqs", label: "業務上の質問" },
  { key: "glossary", label: "用語" },
  { key: "ontology", label: "知識モデル" },
  { key: "queries", label: "回答方法" },
  { key: "validation", label: "検証" },
  { key: "fidelity", label: "忠実性監査" },
  { key: "source", label: "原文" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export function RunArtifacts({ runId, projectId }: { runId: string; projectId: string }): ReactNode {
  const [tab, setTab] = useState<TabKey>("rules");
  const payload = useFetch(() => loadTab(runId, tab), undefined, `${runId}:${tab}`);
  return (
    <section className="card" style={{ marginTop: 16 }} aria-label="成果物">
      <div className="actions-row">
        {TABS.map((item) => (
          <button key={item.key} type="button" className={item.key === tab ? "primary" : ""} onClick={() => setTab(item.key)}>{item.label}</button>
        ))}
      </div>
      {payload.error !== null && <ErrorNote message={payload.error} />}
      {payload.data === undefined && payload.error === null && <p className="hint">読み込み中…</p>}
      {payload.data !== undefined && payload.data === null && <p className="hint">この成果物はまだ生成されていません。</p>}
      {payload.data !== undefined && payload.data !== null && <TabBody tab={tab} runId={runId} projectId={projectId} data={payload.data} />}
    </section>
  );
}

async function loadTab(runId: string, tab: TabKey): Promise<unknown | null> {
  const response = await fetch(artifactUrl(runId, artifactKeyOf(tab)));
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`成果物の読み込みに失敗しました (${response.status})`);
  if (tab === "source") return response.text();
  return response.json();
}

function artifactKeyOf(tab: TabKey): string {
  return tab === "ontology" ? "assertions" : tab;
}

function TabBody({ tab, runId, projectId, data }: { tab: TabKey; runId: string; projectId: string; data: unknown }): ReactNode {
  switch (tab) {
    case "rules": return <RulesTable rows={rowsOf(data)} />;
    case "cqs": return <CqTable rows={rowsOf(data)} />;
    case "glossary": return <GlossaryTable rows={rowsOf(data)} />;
    case "ontology": return <AxiomTable rows={rowsOf(data)} />;
    case "queries": return <QueryTable rows={rowsOf(data)} runId={runId} />;
    case "validation": return <ValidationTable value={data} />;
    case "fidelity": return <FidelityTable value={data} />;
    default: return <SelectionSource projectId={projectId} text={String(data)} />;
  }
}

function SelectionSource({ projectId, text }: { projectId: string; text: string }): ReactNode {
  const [selection, setSelection] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const capture = () => {
    const selected = window.getSelection()?.toString().trim() ?? "";
    setSelection(selected);
  };
  return (
    <div onMouseUp={capture}>
      {selection !== "" && projectId !== "" && (
        <div className="actions-row">
          <button type="button" onClick={() => setDialogOpen(true)}>選択範囲からIssueを作成</button>
          <span className="hint">{selection.slice(0, 40)}…</span>
        </div>
      )}
      {selection !== "" && projectId === "" && <p className="hint">プロジェクト未所属のRunではIssueを作成できません。</p>}
      <pre className="diff-view">{text}</pre>
      {dialogOpen && projectId !== "" && (
        <CreateIssueDialog projectId={projectId} initialCitation={selection} onClose={() => setDialogOpen(false)} />
      )}
    </div>
  );
}

function rowsOf(data: unknown): Record<string, unknown>[] {
  return Array.isArray(data) ? data.filter((item): item is Record<string, unknown> => item !== null && typeof item === "object") : [];
}

interface Column { label: string; get: (row: Record<string, unknown>) => ReactNode }

function Table({ rows, columns }: { rows: Record<string, unknown>[]; columns: Column[] }): ReactNode {
  if (rows.length === 0) return <p className="hint">行はありません。</p>;
  return (
    <table className="data">
      <thead><tr>{columns.map((column) => <th key={column.label}>{column.label}</th>)}</tr></thead>
      <tbody>
        {rows.map((row, index) => (
          <tr key={index}>{columns.map((column) => <td key={column.label}>{column.get(row)}</td>)}</tr>
        ))}
      </tbody>
    </table>
  );
}

function textOf(row: Record<string, unknown>, key: string): string {
  const value = row[key];
  return typeof value === "string" ? value : "";
}

function listOf(value: unknown): string {
  return Array.isArray(value) ? value.map((item) => String(item)).join("、") : "";
}

function RulesTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return (
    <Table rows={rows} columns={[
      { label: "ID", get: (row) => textOf(row, "rule_id") },
      { label: "記述", get: (row) => textOf(row, "statement") },
      { label: "主体・行為", get: (row) => `${textOf(row, "subject")}・${textOf(row, "action")}` },
      { label: "条件", get: (row) => listOf(row.conditions) },
      { label: "根拠", get: (row) => listOf(row.evidence_ids) },
    ]} />
  );
}

function CqTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return (
    <Table rows={rows} columns={[
      { label: "ID", get: (row) => textOf(row, "cq_id") },
      { label: "質問", get: (row) => textOf(row, "question") },
      { label: "関連ルール", get: (row) => listOf(row.related_rules) },
      { label: "期待する答えの型", get: (row) => textOf(row, "expected_answer_type") },
    ]} />
  );
}

function GlossaryTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return (
    <Table rows={rows} columns={[
      { label: "用語", get: (row) => textOf(row, "term") },
      { label: "定義", get: (row) => textOf(row, "definition") },
      { label: "種別", get: (row) => textOf(row, "kind") },
      { label: "同義語", get: (row) => listOf(row.synonyms) },
    ]} />
  );
}

function AxiomTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return (
    <Table rows={rows} columns={[
      { label: "ID", get: (row) => textOf(row, "axiom_id") },
      { label: "種別", get: (row) => textOf(row, "axiom_type") },
      { label: "主語", get: (row) => textOf(row, "subject") },
      { label: "述語", get: (row) => textOf(row, "predicate") },
      { label: "目的語", get: (row) => textOf(row, "object") },
      { label: "由来", get: (row) => listOf(row.derived_from) },
    ]} />
  );
}

function QueryTable({ rows, runId }: { rows: Record<string, unknown>[]; runId: string }): ReactNode {
  return (
    <Table rows={rows} columns={[
      { label: "ID", get: (row) => textOf(row, "query_id") },
      { label: "質問", get: (row) => textOf(row, "cq_id") },
      { label: "期待する結果", get: (row) => `${textOf(row, "expected_result_type")} ${listOf(row.expected_columns)}` },
      { label: "SPARQL", get: (row) => <a href={sparqlUrl(runId, textOf(row, "query_id"))}>{textOf(row, "query_id")}.rq</a> },
    ]} />
  );
}

function sparqlUrl(runId: string, queryId: string): string {
  return `/api/runs/${encodeURIComponent(runId)}/sparql/${queryId}.rq`;
}

function ValidationTable({ value }: { value: unknown }): ReactNode {
  const results = value !== null && typeof value === "object" && Array.isArray((value as { results?: unknown }).results)
    ? (value as { results: Record<string, unknown>[] }).results
    : [];
  const passed = value !== null && typeof value === "object" ? (value as { passed?: unknown }).passed : undefined;
  return (
    <>
      <p className="hint">passed: {passed === undefined ? "不明" : passed ? "✓ 合格" : "✕ 不合格"}</p>
      <Table rows={results} columns={[
        { label: "検証器", get: (row) => textOf(row, "validator") },
        { label: "対象", get: (row) => textOf(row, "target_id") },
        { label: "結果", get: (row) => textOf(row, "status") === "PASSED" ? "✓ PASSED" : `✕ ${textOf(row, "status")}` },
        { label: "失敗型", get: (row) => textOf(row, "failure_type") },
      ]} />
    </>
  );
}

function FidelityTable({ value }: { value: unknown }): ReactNode {
  const findings = value !== null && typeof value === "object" && Array.isArray((value as { findings?: unknown }).findings)
    ? (value as { findings: Record<string, unknown>[] }).findings
    : [];
  const passed = value !== null && typeof value === "object" ? (value as { passed?: unknown }).passed : undefined;
  return (
    <>
      <p className="hint">passed: {passed === undefined ? "不明" : passed ? "✓ 合格" : "✕ 不合格"}・所見 {findings.length}件</p>
      <Table rows={findings} columns={[
        { label: "ID", get: (row) => textOf(row, "finding_id") },
        { label: "種別", get: (row) => textOf(row, "kind") },
        { label: "詳細", get: (row) => <span title={textOf(row, "detail")}>{textOf(row, "detail").slice(0, 60)}</span> },
        { label: "影響", get: (row) => {
          const affected = row.affected_artifact;
          return affected !== null && typeof affected === "object" ? `${String((affected as { type?: unknown }).type ?? "")} ${String((affected as { id?: unknown }).id ?? "")}` : "";
        } },
      ]} />
    </>
  );
}