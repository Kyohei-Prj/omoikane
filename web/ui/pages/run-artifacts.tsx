import { useState, type ReactNode } from "react";
import { api, artifactUrl, type ArtifactCounts, type ProjectSummary } from "../api.js";
import { CountStat, CreateIssueDialog, ErrorNote, formatDateTime, PassFail } from "../components.js";
import { useFetch } from "../hooks.js";
import { ValidationMark } from "./versions.js";
import { ChangeSetStatusBadge } from "./changesets.js";
import { VersionsSection } from "./versions.js";
import { ImportSection } from "./project-imports.js";

const TABS = [
  { key: "overview", label: "概要" },
  { key: "rules", label: "業務ルール" },
  { key: "cqs", label: "業務上の質問" },
  { key: "glossary", label: "用語" },
  { key: "ontology", label: "知識モデル" },
  { key: "queries", label: "回答方法" },
  { key: "source", label: "原文" },
  { key: "audit", label: "検証・監査" },
  { key: "history", label: "履歴" },
  { key: "imports", label: "取込" },
] as const;

type TabKey = (typeof TABS)[number]["key"];
const PROJECT_TABS: ReadonlySet<TabKey> = new Set(["history", "imports"]);

export function RunArtifacts({ runId, projectId, counts }: { runId: string; projectId: string; counts: ArtifactCounts | null }): ReactNode {
  const [tab, setTab] = useState<TabKey>("overview");
  const payload = useFetch(() => loadTab(runId, tab), undefined, `${runId}:${tab}`);
  const summary = useFetch(() => (projectId === "" ? Promise.resolve(null) : api.project(projectId)), undefined, `project:${projectId}`);
  return (
    <section className="card" aria-label="生成物">
      <div className="tab-bar">
        {TABS.map((item) => (
          <button key={item.key} type="button" className={item.key === tab ? "primary" : ""} onClick={() => setTab(item.key)}>{item.label}</button>
        ))}
      </div>
      {tab === "overview" && <OverviewTab runId={runId} counts={counts} />}
      {PROJECT_TABS.has(tab) && <ProjectTab tab={tab} projectId={projectId} summary={summary} />}
      {tab !== "overview" && !PROJECT_TABS.has(tab) && (
        <>
          {payload.error !== null && <ErrorNote message={payload.error} />}
          {payload.loading && <p className="hint">読み込み中…</p>}
          {!payload.loading && payload.data === null && <p className="hint">この成果物はまだ生成されていません。</p>}
          {!payload.loading && payload.data !== null && <TabBody tab={tab} runId={runId} projectId={projectId} data={payload.data} />}
        </>
      )}
    </section>
  );
}

function ProjectTab({ tab, projectId, summary }: { tab: TabKey; projectId: string; summary: ReturnType<typeof useFetch<ProjectSummary | null>> }): ReactNode {
  if (projectId === "") return <p className="hint">プロジェクト未所属のRunです。</p>;
  if (summary.error !== null) return <ErrorNote message={summary.error} />;
  if (summary.data === null) return <p className="hint">読み込み中…</p>;
  return tab === "history"
    ? <HistoryTab summary={summary.data} />
    : <ImportSection project={summary.data.project} runs={summary.data.runs} />;
}

function OverviewTab({ runId, counts }: { runId: string; counts: ArtifactCounts | null }): ReactNode {
  if (counts === null) return <p className="hint">生成が完了すると概要が表示されます。</p>;
  return (
    <div>
      <div className="count-row">
        <CountStat label="業務ルール" value={counts.rules} />
        <CountStat label="用語" value={counts.glossary} />
        <CountStat label="業務上の質問" value={counts.cqs} />
        <CountStat label="公理" value={counts.axioms} />
      </div>
      <div className="meta-list">
        <span>検証: <PassFail value={counts.validation_passed} /></span>
        <span>忠実性監査: <PassFail value={counts.fidelity_passed} /></span>
      </div>
      <div className="artifact-links">
        <a href={artifactUrl(runId, "ttl")} download>オントロジー (TTL)</a>
        <a href={artifactUrl(runId, "report")} download>レポート</a>
      </div>
    </div>
  );
}

function HistoryTab({ summary }: { summary: ProjectSummary }): ReactNode {
  const changesets = useFetch(() => api.listChangeSets(), 15000);
  const [versionNonce, setVersionNonce] = useState(0);
  const mine = (changesets.data ?? []).filter(({ changeSet }) => changeSet.project_id === summary.project.project_id);
  return (
    <div>
      <VersionConfirm summary={summary} onCreated={() => setVersionNonce((n) => n + 1)} />
      <VersionsSection projectId={summary.project.project_id} refreshKey={versionNonce} />
      <h3 style={{ fontSize: 14 }}>変更記録</h3>
      {mine.length === 0
        ? <p className="hint">変更記録はありません。チャットで修正提案を適用または却下すると記録されます。</p>
        : (
          <table className="data">
            <thead><tr><th>ChangeSet</th><th>タイトル</th><th>状態</th><th>検証</th><th>作成</th></tr></thead>
            <tbody>
              {mine.map(({ changeSet }) => (
                <tr key={changeSet.change_set_id}>
                  <td><a href={`#/changes/${encodeURIComponent(changeSet.change_set_id)}`}>{changeSet.change_set_id}</a></td>
                  <td>{changeSet.title}</td>
                  <td><ChangeSetStatusBadge status={changeSet.status} /></td>
                  <td><ValidationMark validation={changeSet.validation} /></td>
                  <td>{formatDateTime(changeSet.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
    </div>
  );
}

function VersionConfirm({ summary, onCreated }: { summary: ProjectSummary; onCreated: () => void }): ReactNode {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = summary.project.run_ids.at(-1);
  const confirm = async () => {
    if (latest === undefined) return;
    setBusy(true);
    try {
      const created = await api.createVersion(summary.project.project_id, { run_id: latest, note: `Run ${latest} から確定` });
      setMessage(`${created.version_id} を確定しました`);
      onCreated();
    } catch (confirmError) {
      setError(confirmError instanceof Error ? confirmError.message : String(confirmError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="actions-row">
      <button type="button" disabled={busy || latest === undefined} onClick={() => void confirm()}>{busy ? "確定中…" : `最新のRunをVersionとして確定（${latest ?? "Runなし"}）`}</button>
      {message !== null && <span className="hint">{message}</span>}
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

async function loadTab(runId: string, tab: TabKey): Promise<unknown | null> {
  if (tab === "audit") return loadAudit(runId);
  if (tab === "overview" || tab === "history" || tab === "imports") return {};
  const response = await fetch(artifactUrl(runId, artifactKeyOf(tab)));
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`成果物の読み込みに失敗しました (${response.status})`);
  if (tab === "source") return response.text();
  return response.json();
}

async function loadAudit(runId: string): Promise<{ validation: unknown; fidelity: unknown } | null> {
  const [validation, fidelity] = await Promise.all([fetchArtifact(runId, "validation"), fetchArtifact(runId, "fidelity")]);
  if (validation === null && fidelity === null) return null;
  return { validation, fidelity };
}

async function fetchArtifact(runId: string, key: string): Promise<unknown> {
  const response = await fetch(artifactUrl(runId, key));
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`成果物の読み込みに失敗しました (${response.status})`);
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
    case "audit": return <AuditBody value={data} />;
    default: return <SelectionSource projectId={projectId} runId={runId} text={String(data)} />;
  }
}

function AuditBody({ value }: { value: unknown }): ReactNode {
  const entry = value as { validation: unknown; fidelity: unknown };
  return (
    <>
      <h3 style={{ fontSize: 14 }}>検証</h3>
      <ValidationTable value={entry.validation} />
      <h3 style={{ fontSize: 14 }}>忠実性監査</h3>
      <FidelityTable value={entry.fidelity} />
    </>
  );
}

function SelectionSource({ projectId, runId, text }: { projectId: string; runId: string; text: string }): ReactNode {
  const [selection, setSelection] = useState("");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [createdNote, setCreatedNote] = useState<string | null>(null);
  const capture = () => {
    const selected = window.getSelection()?.toString().trim() ?? "";
    setSelection(selected);
  };
  return (
    <div onMouseUp={capture}>
      {selection !== "" && projectId !== "" && (
        <div className="actions-row">
          <button type="button" onClick={() => setDialogOpen(true)}>選択範囲から確認事項を作成</button>
          <span className="hint">{selection.slice(0, 40)}…</span>
        </div>
      )}
      {selection !== "" && projectId === "" && <p className="hint">プロジェクト未所属のRunでは確認事項を作成できません。</p>}
      {createdNote !== null && <p className="hint">{createdNote}</p>}
      <pre className="diff-view">{text}</pre>
      {dialogOpen && projectId !== "" && (
        <CreateIssueDialog
          projectId={projectId}
          runId={runId}
          initialCitation={selection}
          onClose={() => setDialogOpen(false)}
          onCreated={() => setCreatedNote("確認事項を作成しました。左ペインの「確認が必要な事項」に表示されます。")}
        />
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
  return <Table rows={rows} columns={[
    { label: "ID", get: (row) => textOf(row, "rule_id") },
    { label: "記述", get: (row) => textOf(row, "statement") },
    { label: "主体・行為", get: (row) => `${textOf(row, "subject")}・${textOf(row, "action")}` },
    { label: "条件", get: (row) => listOf(row.conditions) },
    { label: "根拠", get: (row) => listOf(row.evidence_ids) },
  ]} />;
}

function CqTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return <Table rows={rows} columns={[
    { label: "ID", get: (row) => textOf(row, "cq_id") },
    { label: "質問", get: (row) => textOf(row, "question") },
    { label: "関連ルール", get: (row) => listOf(row.related_rules) },
    { label: "期待する答えの型", get: (row) => textOf(row, "expected_answer_type") },
  ]} />;
}

function GlossaryTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return <Table rows={rows} columns={[
    { label: "用語", get: (row) => textOf(row, "term") },
    { label: "定義", get: (row) => textOf(row, "definition") },
    { label: "種別", get: (row) => textOf(row, "kind") },
    { label: "同義語", get: (row) => listOf(row.synonyms) },
  ]} />;
}

function AxiomTable({ rows }: { rows: Record<string, unknown>[] }): ReactNode {
  return <Table rows={rows} columns={[
    { label: "ID", get: (row) => textOf(row, "axiom_id") },
    { label: "種別", get: (row) => textOf(row, "axiom_type") },
    { label: "主語", get: (row) => textOf(row, "subject") },
    { label: "述語", get: (row) => textOf(row, "predicate") },
    { label: "目的語", get: (row) => textOf(row, "object") },
    { label: "由来", get: (row) => listOf(row.derived_from) },
  ]} />;
}

function QueryTable({ rows, runId }: { rows: Record<string, unknown>[]; runId: string }): ReactNode {
  return <Table rows={rows} columns={[
    { label: "ID", get: (row) => textOf(row, "query_id") },
    { label: "質問", get: (row) => textOf(row, "cq_id") },
    { label: "期待する結果", get: (row) => `${textOf(row, "expected_result_type")} ${listOf(row.expected_columns)}` },
    { label: "SPARQL", get: (row) => <a href={sparqlUrl(runId, textOf(row, "query_id"))}>{textOf(row, "query_id")}.rq</a> },
  ]} />;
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