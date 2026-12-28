import { useRef, useState, type ReactNode } from "react";
import { api, type ImportDiffResult, type ImportRecord, type ProjectSummary, type RunSummary } from "../api.js";
import { ErrorNote, formatDateTime } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { fileToBase64 } from "../base64.js";
import { SEVERITY_LABELS } from "../states.js";

const KIND_LABELS: Record<string, string> = {
  granularity: "粒度の差", constraint: "制約・公理の差", domain_shift: "ドメインの乖離", rename: "リネームの疑い", other: "その他",
};

export function ImportSection({ project, runs }: { project: ProjectSummary["project"]; runs: RunSummary[] }): ReactNode {
  const imports = useFetch(() => api.listImports(project.project_id), 10000);
  const [openDiffId, setOpenDiffId] = useState<string | null>(null);
  const ontologyRuns = runs.filter((run) => run.artifact_keys.includes("ontology_ttl"));
  return (
    <section style={{ marginTop: 24 }}>
      <h2 style={{ fontSize: 15 }}>外部TTLインポート</h2>
      <p className="hint">GraphRAGなどの外部モデル（TTL）を取り込み、現行モデルとの構造差分からIssueを作ります。比較が標準で、自動統合は行いません。</p>
      <ImportUpload projectId={project.project_id} onImported={imports.reload} />
      {imports.error !== null && <ErrorNote message={imports.error} />}
      {(imports.data ?? []).length === 0
        ? <p className="hint">インポートはありません。</p>
        : (
          <table className="data">
            <thead><tr><th>ID</th><th>ファイル</th><th>メモ</th><th>作成</th><th></th></tr></thead>
            <tbody>
              {(imports.data ?? []).map((record) => (
                <tr key={record.import_id}>
                  <td>{record.import_id}</td>
                  <td>{record.filename}</td>
                  <td>{record.note === "" ? "—" : record.note}</td>
                  <td>{formatDateTime(record.created_at)}</td>
                  <td><button type="button" disabled={ontologyRuns.length === 0} onClick={() => setOpenDiffId(openDiffId === record.import_id ? null : record.import_id)}>{openDiffId === record.import_id ? "差分を閉じる" : "比較"}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      {ontologyRuns.length === 0 && (imports.data ?? []).length > 0 && <p className="hint">比較には ontology.ttl を持つRunが必要です。</p>}
      {openDiffId !== null && <ImportDiffPanel projectId={project.project_id} importId={openDiffId} runs={ontologyRuns} />}
    </section>
  );
}

function ImportUpload({ projectId, onImported }: { projectId: string; onImported: () => void }): ReactNode {
  const fileInput = useRef<HTMLInputElement | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const upload = async () => {
    const file = fileInput.current?.files?.[0];
    if (file === undefined) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const created = await api.createImport(projectId, { filename: file.name, contentBase64: await fileToBase64(file), note });
      setMessage(`${created.import_id} を取り込みました`);
      setNote("");
      if (fileInput.current !== null) fileInput.current.value = "";
      onImported();
    } catch (uploadError) {
      setError(errorText(uploadError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="actions-row">
      <input ref={fileInput} type="file" accept=".ttl" aria-label="TTLファイル" />
      <input type="text" value={note} placeholder="メモ（任意）" onChange={(event) => setNote(event.target.value)} aria-label="インポートメモ" />
      <button type="button" disabled={busy} onClick={() => void upload()}>{busy ? "取り込み中…" : "TTLを取り込む"}</button>
      {message !== null && <span className="hint">{message}</span>}
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

function ImportDiffPanel({ projectId, importId, runs }: { projectId: string; importId: string; runs: RunSummary[] }): ReactNode {
  const [runId, setRunId] = useState(runs[0]?.run_id ?? "");
  const diff = useFetch(() => api.importDiff(projectId, importId, runId), undefined, `${projectId}:${importId}:${runId}`);
  return (
    <div className="card" style={{ marginTop: 12 }}>
      <div className="actions-row">
        <span className="hint">比較対象Run:</span>
        <select value={runId} onChange={(event) => setRunId(event.target.value)} aria-label="比較対象のRun">
          {runs.map((run) => <option key={run.run_id} value={run.run_id}>{run.run_id}</option>)}
        </select>
      </div>
      {diff.error !== null && <ErrorNote message={diff.error} />}
      {diff.loading && <p className="hint">比較中…</p>}
      {diff.data !== null && (
        <>
          <DiffTables result={diff.data} projectId={projectId} importId={importId} onIssued={() => diff.reload()} />
          <AnalysisPanel projectId={projectId} importId={importId} runId={runId} />
        </>
      )}
    </div>
  );
}

function AnalysisPanel({ projectId, importId, runId }: { projectId: string; importId: string; runId: string }): ReactNode {
  const saved = useFetch(() => api.importAnalysis(projectId, importId), undefined, `${projectId}:${importId}`);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.runImportAnalysis(projectId, importId, runId);
      saved.reload();
    } catch (runError) {
      setError(errorText(runError));
    } finally {
      setBusy(false);
    }
  };
  const analysis = saved.data?.analysis ?? null;
  return (
    <div style={{ marginTop: 12 }}>
      <div className="actions-row">
        <strong style={{ fontSize: 13 }}>意味的差分の分析（AI）</strong>
        <button type="button" disabled={busy || runId === ""} onClick={() => void run()}>{busy ? "分析中…（数分かかります）" : analysis === null ? "分析を実行" : "再実行"}</button>
        {analysis !== null && <span className="hint">{formatDateTime(analysis.created_at)} / {analysis.model} / 比較Run: {analysis.run_id}</span>}
      </div>
      {error !== null && <ErrorNote message={error} />}
      {saved.loading && <p className="hint">読み込み中…</p>}
      {!saved.loading && analysis === null && !busy && <p className="hint">分析結果はありません。「分析を実行」で構造差分と両方のTTLをAIに渡し、結果を保存します。</p>}
      {analysis !== null && analysis.findings.length === 0 && <p className="hint">意味的変化は検出されませんでした（構造的な差分のみ）。</p>}
      {analysis !== null && analysis.findings.length > 0 && (
        <table className="data">
          <thead><tr><th>分類</th><th>重要度</th><th>内容</th></tr></thead>
          <tbody>
            {analysis.findings.map((finding, index) => (
              <tr key={index}>
                <td>{KIND_LABELS[finding.kind] ?? finding.kind}</td>
                <td>{SEVERITY_LABELS[finding.severity] ?? finding.severity}</td>
                <td>{finding.summary}{finding.detail !== "" && (<><br /><span className="hint">{finding.detail}</span></>)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function DiffTables({ result, projectId, importId, onIssued }: { result: ImportDiffResult; projectId: string; importId: string; onIssued: () => void }): ReactNode {
  const { classes, properties } = result.diff;
  return (
    <>
      <p className="hint">Triple数: {result.diff.axiom_count.before} → {result.diff.axiom_count.after}（外部 {result.import.filename}）</p>
      <DiffTable title="クラス" rows={classes} projectId={projectId} importId={importId} onIssued={onIssued} />
      <DiffTable title="プロパティ" rows={properties} projectId={projectId} importId={importId} onIssued={onIssued} />
    </>
  );
}

function DiffTable({ title, rows, projectId, importId, onIssued }: { title: string; rows: { added: string[]; removed: string[] }; projectId: string; importId: string; onIssued: () => void }): ReactNode {
  const entries = [...rows.added.map((uri) => ({ uri, direction: "added" as const })), ...rows.removed.map((uri) => ({ uri, direction: "removed" as const }))];
  if (entries.length === 0) return <p className="hint">{title}: 差分なし</p>;
  return (
    <>
      <strong style={{ fontSize: 13 }}>{title}の差分（{entries.length}件）</strong>
      <table className="data">
        <tbody>
          {entries.map((entry) => (
            <tr key={`${entry.direction}-${entry.uri}`}>
              <td>{entry.direction === "added" ? "＋外部のみ" : "−現行のみ"}</td>
              <td>{entry.uri}</td>
              <td><IssueFromDiffButton projectId={projectId} importId={importId} entry={entry} onIssued={onIssued} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function IssueFromDiffButton({ projectId, importId, entry, onIssued }: { projectId: string; importId: string; entry: { uri: string; direction: "added" | "removed" }; onIssued: () => void }): ReactNode {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.importIssue(projectId, importId, entry);
      onIssued();
    } catch (createError) {
      setError(errorText(createError));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" disabled={busy} onClick={() => void create()}>{busy ? "…" : "Issue化"}</button>
      {error !== null && <span className="error-text">{error}</span>}
    </>
  );
}