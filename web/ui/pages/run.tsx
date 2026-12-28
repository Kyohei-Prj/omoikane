import { useState, type ReactNode } from "react";
import { api, artifactUrl, type ReviewData, type ReviewItem } from "../api.js";
import { CountStat, ErrorNote, PageHeader, PassFail, StatusBadge } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { ARTIFACT_LINKS, REPORT_LINK, STAGE_ARTIFACTS, STAGE_LABELS, STAGE_ORDER, STATE_LABELS, TERMINAL_STATES } from "../states.js";
import { RunChatPanel } from "./run-chat.js";
import { RunArtifacts } from "./run-artifacts.js";
import type { ArtifactCounts } from "../api.js";
import type { Manifest, PipelineState } from "../../../cli/types.js";

export function RunPage({ runId }: { runId: string }): ReactNode {
  const { data, error } = useFetch(() => api.runDetail(runId), 3000);
  if (data === null) return error !== null ? <ErrorNote message={error} /> : <p className="hint">読み込み中…</p>;
  const { manifest, events, active, counts } = data;
  return (
    <>
      <PageHeader title={manifest.run_id} subtitle={STATE_LABELS[manifest.status]} action={<StatusBadge status={manifest.status} />} />
      {error !== null && <ErrorNote message={`最新の状態を取得できませんでした: ${error}`} />}
      <RunActions manifest={manifest} active={active} />
      {manifest.status === "AWAITING_APPROVAL" && <ReviewPanel runId={runId} />}
      {manifest.status === "FAILED" && <FailedBanner manifest={manifest} />}
      {manifest.status === "NEEDS_REVIEW" && <NeedsReviewBanner manifest={manifest} />}
      <StageProgress manifest={manifest} />
      {TERMINAL_STATES.has(manifest.status) && counts !== null && <CompletionSummary counts={counts} />}
      {counts === null && TERMINAL_STATES.has(manifest.status) && <p className="hint">生成成果物はまだありません。</p>}
      <RunArtifacts runId={manifest.run_id} projectId={data.project_id} />
      <RunChatPanel runId={manifest.run_id} status={manifest.status} />
      <ArtifactLinks manifest={manifest} />
      <EventLog events={events} />
    </>
  );
}

function RunActions({ manifest, active }: { manifest: Manifest; active: boolean }): ReactNode {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const act = async (label: string, run: () => Promise<unknown>) => {
    setBusy(label);
    setError(null);
    try {
      await run();
    } catch (actionError) {
      setError(errorText(actionError));
    } finally {
      setBusy(null);
    }
  };
  const resumable = !TERMINAL_STATES.has(manifest.status);
  const has = (key: string) => manifest.artifacts[key] !== undefined;
  const reportAvailable = has("report") || TERMINAL_STATES.has(manifest.status);
  return (
    <div className="actions-row">
      {resumable && <button type="button" disabled={busy !== null || active} onClick={() => void act("resume", () => api.resumeRun(manifest.run_id))}>{busy === "resume" ? "再開中…" : "再開する"}</button>}
      <button type="button" disabled={busy !== null} onClick={() => void act("report", () => api.reportRun(manifest.run_id))}>{busy === "report" ? "再生成中…" : "レポートを再生成する"}</button>
      {has("ontology_ttl") && <a className="button" href={artifactUrl(manifest.run_id, "ttl")} download>TTLをダウンロード</a>}
      {reportAvailable && <a className="button" href={artifactUrl(manifest.run_id, "report")} download>レポートをダウンロード</a>}
      {active && <span className="hint">実行中です。状態は自動的に更新されます。</span>}
      {error !== null && <ErrorNote message={error} />}
    </div>
  );
}

function FailedBanner({ manifest }: { manifest: Manifest }): ReactNode {
  return (
    <div className="card" style={{ borderColor: "#fecdca", background: "var(--color-error-soft)", marginBottom: 16 }}>
      <strong>✕ 生成に失敗しました</strong>
      <p style={{ margin: "8px 0 0" }}>{manifest.last_error ?? "理由が記録されていません。イベントログを確認してください。"}</p>
      <p className="hint" style={{ margin: "8px 0 0" }}>失敗したRunは再開できません。新しいプロジェクトとして再実行してください。</p>
    </div>
  );
}

function NeedsReviewBanner({ manifest }: { manifest: Manifest }): ReactNode {
  return (
    <div className="card" style={{ borderColor: "#fedf89", background: "var(--color-warning-soft)", marginBottom: 16 }}>
      <strong>⚠ 確認が必要です</strong>
      <p style={{ margin: "8px 0 0" }}>{manifest.last_error ?? "パイプラインは確認が必要な状態で停止しています。"} 確定済みの成果物は以下のリンクから閲覧できます。</p>
    </div>
  );
}

function StageProgress({ manifest }: { manifest: Manifest }): ReactNode {
  const currentIndex = STAGE_ORDER.indexOf(manifest.status);
  const doneByArtifact = (stage: PipelineState) => (STAGE_ARTIFACTS[stage] ?? []).some((key) => manifest.artifacts[key] !== undefined);
  return (
    <ol className="progress-list card" aria-label="処理の進捗">
      {STAGE_ORDER.map((stage, index) => {
        const done = doneByArtifact(stage) || (currentIndex >= 0 && index < currentIndex) || manifest.status === "COMPLETED";
        const current = manifest.status === stage;
        const cls = current ? "current" : done ? "done" : "";
        return (
          <li key={stage} className={cls}>
            <span className="mark">{done && !current ? "✓" : current ? "⟳" : ""}</span>
            {STAGE_LABELS[stage]}
          </li>
        );
      })}
    </ol>
  );
}

function CompletionSummary({ counts }: { counts: ArtifactCounts }): ReactNode {
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <strong>生成物と品質の要約</strong>
      <p className="hint" style={{ margin: "4px 0 0" }}>生成が完了していても、品質上の問題が残っている場合があります。</p>
      <div className="count-row">
        <CountStat label="業務ルール" value={counts.rules} />
        <CountStat label="用語" value={counts.glossary} />
        <CountStat label="業務上の質問" value={counts.cqs} />
        <CountStat label="公理" value={counts.axioms} />
      </div>
      <div className="meta-list" style={{ marginTop: 12 }}>
        <span>検証: <PassFail value={counts.validation_passed} /></span>
        <span>忠実性監査: <PassFail value={counts.fidelity_passed} /></span>
      </div>
    </div>
  );
}

function ArtifactLinks({ manifest }: { manifest: Manifest }): ReactNode {
  const links = ARTIFACT_LINKS.filter(({ manifestKey }) => manifest.artifacts[manifestKey] !== undefined);
  const withReport = TERMINAL_STATES.has(manifest.status) ? [...links, REPORT_LINK] : links;
  if (withReport.length === 0) return null;
  return (
    <div className="artifact-links" aria-label="成果物">
      {withReport.map(({ serveKey, label }) => <a key={serveKey} href={artifactUrl(manifest.run_id, serveKey)}>{label}</a>)}
    </div>
  );
}

function EventLog({ events }: { events: Record<string, unknown>[] }): ReactNode {
  if (events.length === 0) return null;
  return (
    <details className="event-log">
      <summary>イベントログ（{events.length}件）</summary>
      <pre>{events.map((event) => JSON.stringify(event)).join("\n")}</pre>
    </details>
  );
}

function ReviewPanel({ runId }: { runId: string }): ReactNode {
  const review = useFetch(() => api.loadReview(runId));
  const [drafts, setDrafts] = useState<Record<string, string>>(() => loadDrafts(runId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (review.data === null) return review.error !== null ? <ErrorNote message={review.error} /> : <div className="card">レビュー項目を読み込み中…</div>;
  const asked = askedItemsOf(review.data);
  const unanswered = asked.filter((item) => (drafts[item.item_id] ?? "").trim() === "").length;
  const submit = async (answers: string[]) => {
    setBusy(true);
    setError(null);
    try {
      await api.approveRun(runId, answers);
      sessionStorage.removeItem(draftsKey(runId));
    } catch (approveError) {
      setError(errorText(approveError));
    } finally {
      setBusy(false);
    }
  };
  const updateDraft = (itemId: string, value: string) => {
    setDrafts((prev) => {
      const next = { ...prev, [itemId]: value };
      sessionStorage.setItem(draftsKey(runId), JSON.stringify(next));
      return next;
    });
  };
  const approveAllUnspecified = () => {
    const hasDrafts = Object.values(drafts).some((value) => value.trim() !== "");
    if (hasDrafts && !window.confirm("入力済みの回答があります。全件UNSPECIFIEDで承認すると破棄されます。続行しますか？")) return;
    void submit([]);
  };
  return (
    <section className="card" style={{ marginBottom: 16 }} aria-label="業務上の判断">
      <strong>業務上の判断を確認しています</strong>
      <p className="hint">AIが判断できない曖昧点です。回答できない項目は空欄のままで「未規定（UNSPECIFIED）」として承認されます。入力済みの回答はブラウザ内に保存され、ページを離れても戻せます。</p>
      {asked.length === 0 && <p>確認項目はありません。そのまま承認できます。</p>}
      {asked.map((item) => (
        <div className="review-item" key={item.item_id}>
          <h4>{item.item_id} {item.summary ?? ""}</h4>
          {item.judgment_questions.map((question, index) => (
            <div key={`${item.item_id}-${index}`}>
              <p className="question">Q: {question.question}</p>
              {(question.interpretations ?? []).length > 0 && (
                <ol>{(question.interpretations ?? []).map((text) => <li key={text}>{text}</li>)}</ol>
              )}
            </div>
          ))}
          <div className="form-field" style={{ marginBottom: 0 }}>
            <label htmlFor={`answer-${item.item_id}`}>あなたの判断（任意・1行）</label>
            <textarea
              id={`answer-${item.item_id}`}
              rows={2}
              value={drafts[item.item_id] ?? ""}
              placeholder="未規定 (UNSPECIFIED)"
              onChange={(event) => updateDraft(item.item_id, event.target.value)}
            />
          </div>
        </div>
      ))}
      {error !== null && <ErrorNote message={error} />}
      <div className="wizard-actions">
        <span className="hint">未回答: {unanswered}件 / 確認項目: {asked.length}件</span>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" disabled={busy} onClick={approveAllUnspecified}>全件UNSPECIFIEDで承認する</button>
          <button type="button" className="primary" disabled={busy} onClick={() => void submit(asked.map((item) => drafts[item.item_id] ?? ""))}>
            {busy ? "送信中…" : "回答して次へ進む"}
          </button>
        </div>
      </div>
    </section>
  );
}

function askedItemsOf(review: ReviewData): ReviewItem[] {
  return review.items.filter((item) => Array.isArray(item.judgment_questions) && item.judgment_questions.length > 0);
}

function draftsKey(runId: string): string {
  return `review-drafts-${runId}`;
}

function loadDrafts(runId: string): Record<string, string> {
  try {
    const stored = JSON.parse(sessionStorage.getItem(draftsKey(runId)) ?? "{}") as unknown;
    return stored !== null && typeof stored === "object" ? stored as Record<string, string> : {};
  } catch {
    return {};
  }
}