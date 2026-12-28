import { useRef, useState, type ReactNode } from "react";
import { api, type ImportDiffResult, type ImportRecord, type ProjectSummary, type RunSummary } from "../api.js";
import { ErrorNote, formatDateTime } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { fileToBase64 } from "../base64.js";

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
      {diff.data !== null && <DiffTables result={diff.data} projectId={projectId} importId={importId} onIssued={() => diff.reload()} />}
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