import { useEffect, useState, type ChangeEvent, type ReactNode } from "react";
import { api } from "../api.js";
import { ErrorNote, PageHeader } from "../components.js";
import { errorText, useFetch } from "../hooks.js";
import { THINKING_LEVELS } from "../../../cli/types.js";

const CLI_DEFAULTS = {
  baseUrl: "http://localhost:9931/v1",
  model: "unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL",
  contextWindow: "",
  timeoutMs: "1800000",
};

type FormState = { baseUrl: string; model: string; contextWindow: string; thinking: string; timeoutMs: string };

export function SettingsPage(): ReactNode {
  const settings = useFetch(() => api.getSettings());
  const [form, setForm] = useState<FormState | null>(null);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (settings.data !== null && form === null) setForm(formFrom(settings.data));
  }, [settings.data, form]);
  if (settings.error !== null && form === null) return <ErrorNote message={settings.error} />;
  if (form === null) return <p className="hint">読み込み中…</p>;
  const set = (key: keyof FormState) => (event: ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setSaved(false);
    setForm({ ...form, [key]: event.target.value });
  };
  const save = async () => {
    setBusy(true);
    setSaveError(null);
    setSaved(false);
    try {
      await api.saveSettings(bodyOf(form));
      setSaved(true);
      settings.reload();
    } catch (error) {
      setSaveError(errorText(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <PageHeader title="設定" subtitle="LLM の接続先と実行設定。空欄の項目は CLI の既定値を使います。設定は Run の実行・再開・チャット・レポートに引き継がれます。" />
      <div className="card" style={{ maxWidth: 560, display: "grid", gap: 12 }}>
        <Field label="API接続先 (base URL)" value={form.baseUrl} placeholder={CLI_DEFAULTS.baseUrl} onChange={set("baseUrl")} />
        <Field label="モデルID" value={form.model} placeholder={CLI_DEFAULTS.model} onChange={set("model")} />
        <label>
          思考レベル
          <select value={form.thinking} onChange={set("thinking")}>
            <option value="">CLI 既定</option>
            {THINKING_LEVELS.map((level) => <option key={level} value={level}>{level}</option>)}
          </select>
        </label>
        <Field label="コンテキストウィンドウ（トークン数）" value={form.contextWindow} placeholder={CLI_DEFAULTS.contextWindow || "自動"} onChange={set("contextWindow")} type="number" />
        <Field label="タイムアウト（ミリ秒）" value={form.timeoutMs} placeholder={CLI_DEFAULTS.timeoutMs} onChange={set("timeoutMs")} type="number" />
        <div className="actions-row">
          <button type="button" disabled={busy} onClick={() => void save()}>{busy ? "保存中…" : "保存"}</button>
          {saved && <span className="hint">保存しました。次の実行から適用されます。</span>}
        </div>
      </div>
      {saveError !== null && <ErrorNote message={saveError} />}
    </>
  );
}

function Field({ label, value, placeholder, onChange, type = "text" }: { label: string; value: string; placeholder: string; onChange: (event: ChangeEvent<HTMLInputElement>) => void; type?: string }): ReactNode {
  return (
    <label>
      {label}
      <input type={type} value={value} placeholder={placeholder} onChange={onChange} />
    </label>
  );
}

function formFrom(data: { baseUrl: string | null; model: string | null; contextWindow: number | null; thinking: string | null; timeoutMs: number | null }): FormState {
  return {
    baseUrl: data.baseUrl ?? "",
    model: data.model ?? "",
    contextWindow: data.contextWindow === null ? "" : String(data.contextWindow),
    thinking: data.thinking ?? "",
    timeoutMs: data.timeoutMs === null ? "" : String(data.timeoutMs),
  };
}

function bodyOf(form: FormState): Record<string, unknown> {
  const text = (value: string) => (value.trim() === "" ? null : value.trim());
  const num = (value: string) => (value.trim() === "" ? null : Number(value));
  return { baseUrl: text(form.baseUrl), model: text(form.model), thinking: text(form.thinking), contextWindow: num(form.contextWindow), timeoutMs: num(form.timeoutMs) };
}
