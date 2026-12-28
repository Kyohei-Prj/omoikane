import { useState, type ReactNode } from "react";
import { api } from "../api.js";
import { ErrorNote, PageHeader } from "../components.js";
import { errorText } from "../hooks.js";

const ACCEPTED_EXTS = [".md", ".markdown", ".txt", ".pdf", ".docx"];
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const THINKING_OPTIONS = ["off", "minimal", "low", "medium", "high", "xhigh", "max"];

interface WizardState {
  step: number;
  name: string;
  description: string;
  file: File | null;
  thinking: string;
}

export function NewProjectPage(): ReactNode {
  const [state, setState] = useState<WizardState>({ step: 1, name: "", description: "", file: null, thinking: "low" });
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const patch = (changes: Partial<WizardState>) => setState((prev) => ({ ...prev, ...changes }));
  return (
    <>
      <PageHeader title="新しいプロジェクト" subtitle="業務文書を投入し、知識モデルの生成を開始します" />
      <StepIndicator step={state.step} />
      <div className="card" style={{ maxWidth: 640 }}>
        {state.step === 1 && <StepDocument state={state} patch={patch} />}
        {state.step === 2 && <StepSettings state={state} patch={patch} />}
        {state.step === 3 && <StepConfirm state={state} />}
        {error !== null && <ErrorNote message={error} />}
        <WizardActions
          step={state.step}
          submitting={submitting}
          onBack={() => patch({ step: state.step - 1 })}
          onNext={() => patch({ step: state.step + 1 })}
          onSubmit={async () => {
            setSubmitting(true);
            setError(null);
            try {
              const created = await submitProject(state);
              window.location.hash = `#/projects/${encodeURIComponent(created.projectId)}`;
            } catch (submitError) {
              setError(errorText(submitError));
            } finally {
              setSubmitting(false);
            }
          }}
          nextDisabled={state.step === 1 && (state.name.trim() === "" || state.file === null)}
        />
      </div>
    </>
  );
}

async function submitProject(state: WizardState): Promise<{ projectId: string; runId: string }> {
  if (state.file === null) throw new Error("文書を選択してください");
  return api.createProject({
    name: state.name.trim(),
    description: state.description.trim(),
    filename: state.file.name,
    contentBase64: await fileToBase64(state.file),
    thinking: state.thinking,
  });
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(reader.error ?? new Error("ファイルの読み込みに失敗しました"));
    reader.readAsDataURL(file);
  });
}

function StepIndicator({ step }: { step: number }): ReactNode {
  const labels = ["文書を投入", "生成設定", "確認・生成"];
  return (
    <div className="steps" aria-label="作成ステップ">
      {labels.map((label, index) => (
        <span key={label} className={`step ${index + 1 === step ? "current" : index + 1 < step ? "done" : ""}`}>
          {index + 1}. {label}
        </span>
      ))}
    </div>
  );
}

function StepDocument({ state, patch }: { state: WizardState; patch: (changes: Partial<WizardState>) => void }): ReactNode {
  return (
    <>
      <div className="form-field">
        <label htmlFor="project-name">プロジェクト名（必須）</label>
        <input id="project-name" type="text" value={state.name} onChange={(event) => patch({ name: event.target.value })} placeholder="受発注管理" />
      </div>
      <div className="form-field">
        <label htmlFor="project-desc">業務領域の説明（任意）</label>
        <textarea id="project-desc" value={state.description} onChange={(event) => patch({ description: event.target.value })} placeholder="企業間取引における受注、出荷、請求、入金管理に関する業務知識を整理する。" />
      </div>
      <DocumentDropzone file={state.file} onFile={(file) => patch({ file })} />
    </>
  );
}

function DocumentDropzone({ file, onFile }: { file: File | null; onFile: (file: File | null) => void }): ReactNode {
  const [over, setOver] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const accept = (candidate: File | null) => {
    setFileError(validateFile(candidate));
    if (candidate !== null && validateFile(candidate) === null) onFile(candidate);
    else onFile(null);
  };
  return (
    <div className="form-field">
      <label>業務文書（必須）</label>
      <div
        className={`dropzone ${over ? "over" : ""}`}
        role="button"
        tabIndex={0}
        onDragOver={(event) => { event.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(event) => { event.preventDefault(); setOver(false); accept(event.dataTransfer.files[0] ?? null); }}
        onClick={() => document.getElementById("project-file")?.click()}
        onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") document.getElementById("project-file")?.click(); }}
      >
        ドラッグ＆ドロップ、またはクリックしてファイルを選択
        <div className="hint">{ACCEPTED_EXTS.join(" / ")}・最大20MB</div>
        {file !== null && <div className="filename">{file.name}</div>}
      </div>
      <input id="project-file" type="file" accept={ACCEPTED_EXTS.join(",")} hidden onChange={(event) => accept(event.target.files?.[0] ?? null)} />
      {fileError !== null && <ErrorNote message={fileError} />}
    </div>
  );
}

function validateFile(file: File | null): string | null {
  if (file === null) return null;
  const lower = file.name.toLowerCase();
  if (!ACCEPTED_EXTS.some((ext) => lower.endsWith(ext))) return "対応していないファイル形式です";
  if (file.size > MAX_UPLOAD_BYTES) return "ファイルサイズが20MBの上限を超えています";
  if (file.size === 0) return "ファイルが空です";
  return null;
}

function StepSettings({ state, patch }: { state: WizardState; patch: (changes: Partial<WizardState>) => void }): ReactNode {
  return (
    <>
      <div className="form-field">
        <label htmlFor="thinking-level">推論レベル</label>
        <select id="thinking-level" value={state.thinking} onChange={(event) => patch({ thinking: event.target.value })}>
          {THINKING_OPTIONS.map((level) => <option key={level} value={level}>{level}</option>)}
        </select>
      </div>
      <p className="hint">基本設定は自動です。モデルや接続先など詳細な生成設定は、現時点ではCLIで指定します。</p>
    </>
  );
}

function StepConfirm({ state }: { state: WizardState }): ReactNode {
  return (
    <table className="data">
      <tbody>
        <tr><th>プロジェクト名</th><td>{state.name}</td></tr>
        <tr><th>業務領域の説明</th><td>{state.description === "" ? "—（未設定）" : state.description}</td></tr>
        <tr><th>業務文書</th><td>{state.file?.name ?? "—"}</td></tr>
        <tr><th>推論レベル</th><td>{state.thinking}</td></tr>
      </tbody>
    </table>
  );
}

interface WizardActionsProps {
  step: number;
  submitting: boolean;
  nextDisabled: boolean;
  onBack: () => void;
  onNext: () => void;
  onSubmit: () => void;
}

function WizardActions({ step, submitting, nextDisabled, onBack, onNext, onSubmit }: WizardActionsProps): ReactNode {
  return (
    <div className="wizard-actions">
      <button type="button" onClick={onBack} disabled={step === 1 || submitting}>戻る</button>
      {step < 3
        ? <button type="button" className="primary" onClick={onNext} disabled={nextDisabled}>次へ</button>
        : <button type="button" className="primary" onClick={onSubmit} disabled={submitting}>{submitting ? "開始中…" : "生成を開始"}</button>}
    </div>
  );
}