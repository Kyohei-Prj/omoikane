import { useState, type ReactNode } from "react";
import { api, type Version, type VersionDetail } from "../api.js";
import { ErrorNote, formatDateTime } from "../components.js";
import { useFetch } from "../hooks.js";
import { DiffView, diffLines } from "../diff.js";

const FAMILY_LABELS: Record<string, string> = { rules: "業務ルール", cqs: "業務上の質問", glossary: "用語", ontology: "オントロジー (TTL)", queries: "質問への回答方法" };
const FAMILIES = Object.keys(FAMILY_LABELS);

export function VersionsSection({ projectId, refreshKey }: { projectId: string; refreshKey?: number }): ReactNode {
  const versions = useFetch(() => api.projectVersions(projectId), 10000, `${projectId}:${refreshKey ?? 0}`);
  return (
    <div style={{ marginTop: 24 }}>
      <h2 style={{ fontSize: 15 }}>バージョン</h2>
      {versions.error !== null && <ErrorNote message={versions.error} />}
      {(versions.data ?? []).length === 0
        ? <p className="hint">確定済みバージョンはありません。検証passedのRunから確定できます。</p>
        : (
          <table className="data">
            <thead><tr><th>Version</th><th>由来</th><th>検証</th><th>メモ</th><th>作成</th></tr></thead>
            <tbody>
              {(versions.data ?? []).map((version) => <VersionRow key={version.version_id} version={version} />)}
            </tbody>
          </table>
        )}
    </div>
  );
}

function VersionRow({ version }: { version: Version }): ReactNode {
  const origin = version.created_from === "version" ? `${version.source_version_id} から復元` : `Run ${version.run_id}`;
  return (
    <tr>
      <td><a href={`#/versions/${encodeURIComponent(version.version_id)}`}>{version.version_id}</a></td>
      <td>{origin}</td>
      <td><ValidationMark validation={version.validation} /></td>
      <td>{version.note === "" ? "—" : version.note}</td>
      <td>{formatDateTime(version.created_at)}</td>
    </tr>
  );
}

export function VersionPage({ versionId }: { versionId: string }): ReactNode {
  const { data, error, loading } = useFetch(() => api.version(versionId));
  if (loading && data === null) return <p className="hint">読み込み中…</p>;
  if (error !== null && data === null) return <ErrorNote message={error} />;
  if (data === null) return <div className="empty">バージョンが見つかりません。</div>;
  return <VersionBody detail={data} />;
}

function VersionBody({ detail }: { detail: VersionDetail }): ReactNode {
  const { version, projectName } = detail;
  const siblings = useFetch(() => api.projectVersions(version.project_id));
  const [compareId, setCompareId] = useState("");
  const [family, setFamily] = useState("glossary");
  const [restoring, setRestoring] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const files = useFetch(() => loadFamilyFiles(version.version_id, compareId, family), undefined, `${compareId}:${family}`);
  const restore = async () => {
    setRestoring(true);
    setRestoreError(null);
    try {
      const created = await api.createVersion(version.project_id, { from_version_id: version.version_id, note: `${version.version_id} から復元` });
      window.location.hash = `#/versions/${encodeURIComponent(created.version_id)}`;
    } catch (restoreFail) {
      setRestoreError(restoreFail instanceof Error ? restoreFail.message : String(restoreFail));
    } finally {
      setRestoring(false);
    }
  };
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{version.version_id}</h1>
          <p className="subtitle">{projectName}・{version.created_from === "version" ? `${version.source_version_id} から復元` : `Run ${version.run_id}`}</p>
        </div>
        <button type="button" disabled={restoring} onClick={() => void restore()}>{restoring ? "復元中…" : "このVersionから新しいVersionを作成（復元）"}</button>
      </header>
      {restoreError !== null && <ErrorNote message={restoreError} />}
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="meta-list">
          <span>検証: <ValidationMark validation={version.validation} /></span>
          <span>作成: {formatDateTime(version.created_at)}</span>
          <span>Run: <a href={`#/runs/${encodeURIComponent(version.run_id)}`}>{version.run_id}</a></span>
          <span>プロジェクト: <a href={`#/projects/${encodeURIComponent(version.project_id)}`}>{projectName}</a></span>
        </div>
        {version.note !== "" && <p style={{ marginBottom: 0 }}>{version.note}</p>}
      </div>
      <div className="card">
        <div className="actions-row">
          {FAMILIES.map((item) => (
            <button key={item} type="button" className={item === family ? "primary" : ""} onClick={() => setFamily(item)}>{FAMILY_LABELS[item]}</button>
          ))}
          <select value={compareId} onChange={(event) => setCompareId(event.target.value)} aria-label="比較対象のVersion">
            <option value="">単一View</option>
            {(siblings.data ?? []).filter((item) => item.version_id !== version.version_id).map((item) => (
              <option key={item.version_id} value={item.version_id}>{item.version_id}</option>
            ))}
          </select>
        </div>
        <VersionFiles compareId={compareId} files={files} />
      </div>
    </>
  );
}

interface FamilyFiles { before: string; after: string }

function VersionFiles({ compareId, files }: { compareId: string; files: ReturnType<typeof useFetch<FamilyFiles>> }): ReactNode {
  const data = files.data;
  if (data === null || data === undefined) return <p className="hint">読み込み中…</p>;
  if (compareId === "") return <pre className="diff-view">{data.after === "" ? "スナップショットはありません。" : data.after}</pre>;
  const lines = diffLines(data.before, data.after);
  if (!lines.some((line) => line.kind !== "same")) return <p className="hint">このFamilyに差分はありません。</p>;
  return <DiffView lines={lines} />;
}

async function loadFamilyFiles(versionId: string, compareId: string, family: string): Promise<FamilyFiles> {
  if (compareId === "") return { before: "", after: await api.versionFile(versionId, family).catch(() => "") };
  const [before, after] = await Promise.all([
    api.versionFile(compareId, family).catch(() => ""),
    api.versionFile(versionId, family).catch(() => ""),
  ]);
  return { before, after };
}

export function ValidationMark({ validation }: { validation: { iteration: number | null; passed: boolean | null } }): ReactNode {
  if (validation.passed === null) return <span className="pass-fail unknown">未実行</span>;
  const iteration = validation.iteration === null ? "" : ` (iteration ${validation.iteration})`;
  return <span className={`pass-fail ${validation.passed ? "pass" : "fail"}`}>{validation.passed ? `✓ 合格${iteration}` : `✕ 不合格${iteration}`}</span>;
}