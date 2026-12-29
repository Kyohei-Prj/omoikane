import { useState, type ReactNode } from "react";
import { api, artifactUrl, type ReviewData, type ReviewItem } from "../api.js";
import { CountStat, ErrorNote, PassFail, StatusBadge } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { STAGE_ARTIFACTS, STAGE_LABELS, STAGE_ORDER, STATE_LABELS, TERMINAL_STATES } from "../states.js";
import { RunChatPanel } from "./run-chat.js";
import { RunArtifacts } from "./run-artifacts.js";
import { FindingsPanel } from "./workspace-findings.js";
import type { ArtifactCounts, Issue } from "../api.js";
import type { Manifest, PipelineState } from "../../../cli/types.js";

export function RunWorkspace({ runId }: { runId: string }): ReactNode {
  const { data, error } = useFetch(() => api.runDetail(runId), 3000);
  const [splitPct, setSplitPct] = usePaneSplit();
  const [chatDraft, setChatDraft] = useState("");
  if (data === null) return error !== null ? <ErrorNote message={error} /> : <p className="hint">読み込み中…</p>;
  const { manifest, events, active, counts, project_id } = data;
  return (
    <div className="workspace" style={{ gridTemplateColumns: `${splitPct}% 6px 1fr` }}>
      <div className="pane pane-left">
        <RunLeftPane manifest={manifest} events={events} active={active} counts={counts} projectId={project_id} chatDraft={chatDraft} setChatDraft={setChatDraft} fetchError={error} />
      </div>
      <div
        className="pane-divider"
        role="separator"
        aria-label="ペイン幅の調整"
        aria-orientation="vertical"
        aria-valuenow={Math.round(splitPct)}
        tabIndex={0}
        onMouseDown={(event) => startDrag(event, setSplitPct)}
        onKeyDown={(event) => {
          if (event.key === "ArrowLeft") setSplitPct(splitPct - 2);
          if (event.key === "ArrowRight") setSplitPct(splitPct + 2);
        }}
      />
      <div className="pane pane-right">
        <RunArtifacts runId={manifest.run_id} projectId={project_id} counts={counts} />
      </div>
    </div>
  );
}

function usePaneSplit(): [number, (pct: number) => void] {
  const [pct, setPct] = useState(() => clampSplit(Number(sessionStorage.getItem("workspace-split") ?? "40")) || 40);
  const update = (next: number) => {
    const clamped = clampSplit(next);
    setPct(clamped);
    sessionStorage.setItem("workspace-split", String(clamped));
  };
  return [pct, update];
}

function clampSplit(value: number): number {
  return Number.isFinite(value) ? Math.min(70, Math.max(25, value)) : 40;
}

function startDrag(event: React.MouseEvent, setSplitPct: (pct: number) => void): void {
  event.preventDefault();
  const container = (event.target as HTMLElement).parentElement;
  if (container === null) return;
  document.body.style.userSelect = "none";
  const move = (moveEvent: MouseEvent) => {
    const rect = container.getBoundingClientRect();
    setSplitPct(((moveEvent.clientX - rect.left) / rect.width) * 100);
  };
  const up = () => {
    document.body.style.userSelect = "";
    window.removeEventListener("mousemove", move);
    window.removeEventListener("mouseup", up);
  };
  window.addEventListener("mousemove", move);
  window.addEventListener("mouseup", up);
}

function RunLeftPane({ manifest, events, active, counts, projectId, chatDraft, setChatDraft, fetchError }: {
  manifest: Manifest; events: Record<string, unknown>[]; active: boolean; counts: ArtifactCounts | null; projectId: string;
  chatDraft: string; setChatDraft: (text: string) => void; fetchError: string | null;
}): ReactNode {
  return (
    <>
      <header className="workspace-head">
        <div>
          <h1>{manifest.run_id}</h1>
          <p className="subtitle">{STATE_LABELS[manifest.status]}</p>
        </div>
        <StatusBadge status={manifest.status} />
      </header>
      {fetchError !== null && <ErrorNote message={`最新の状態を取得できませんでした: ${fetchError}`} />}
      <RunActions manifest={manifest} active={active} />
      {manifest.status === "FAILED" && <FailedBanner manifest={manifest} />}
      {manifest.status === "NEEDS_REVIEW" && <NeedsReviewBanner manifest={manifest} />}
      <StageProgress manifest={manifest} />
      {manifest.status === "AWAITING_APPROVAL" && <ReviewPanel runId={manifest.run_id} />}
      {TERMINAL_STATES.has(manifest.status) && counts !== null && <CompletionSummary counts={counts} />}
      {(manifest.status === "COMPLETED" || manifest.status === "NEEDS_REVIEW") && projectId !== "" && (
        <FindingsPanel projectId={projectId} runId={manifest.run_id} onFix={(issue) => setChatDraft(fixDraftOf(issue))} />
      )}
      <RunChatPanel runId={manifest.run_id} status={manifest.status} draft={chatDraft} setDraft={setChatDraft} />
      <EventLog events={events} />
    </>
  );
}

function fixDraftOf(issue: Issue): string {
  const citation = issue.evidence[0]?.citation ?? "";
  const lines = [
    "次の確認事項について、業務上の正しい姿を説明して修正してください。",
    `問題: ${issue.title}`,
    `内容: ${issue.description}`,
  ];
  if (citation !== "") lines.push(`原文の引用: 「${citation}」`);
  lines.push("実際の業務では次のとおりです: ");
  return lines.join("\n");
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
    <div className="card banner-fail">
      <strong>✕ 生成に失敗しました</strong>
      <p>{manifest.last_error ?? "理由が記録されていません。イベントログを確認してください。"}</p>
      <p className="hint">失敗したRunは再開できません。新しいプロジェクトとして再実行してください。</p>
    </div>
  );
}

function NeedsReviewBanner({ manifest }: { manifest: Manifest }): ReactNode {
  return (
    <div className="card banner-warn">
      <strong>⚠ 確認が必要です</strong>
      <p>{manifest.last_error ?? "パイプラインは確認が必要な状態で停止しています。"} 確定済みの成果物は右ペインから閲覧できます。</p>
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
    <div className="card">
      <strong>生成物と品質の要約</strong>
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
    </div>
  );
}

function EventLog({ events }: { events: Record<string, unknown>[] }): ReactNode {
  if (events.length === 0) return null;
  return (
    <details className="event-log">
      <summary>実行ログ（{events.length}件）</summary>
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
    <section className="card" aria-label="業務上の判断">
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
          <div className="form-field">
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
        <div className="actions-row">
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