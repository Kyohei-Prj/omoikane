import { appendFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createAgentSession, DefaultResourceLoader, ModelRuntime, SessionManager, SettingsManager } from "@earendil-works/pi-coding-agent";
import { asRecord, type AgentRequest, type CliOpts, type PipelineCtx } from "./types.js";

export interface AgentHandle {
  runtime: ModelRuntime;
  model: NonNullable<ReturnType<ModelRuntime["getModel"]>>;
}

export async function createLlamaRuntime(opts: CliOpts, contextWindow: number): Promise<AgentHandle> {
  const runtime = await ModelRuntime.create();
  runtime.registerProvider("llama-local", providerConfig(opts, contextWindow));
  return { runtime, model: requireModel(runtime, opts.model) };
}

function providerConfig(opts: CliOpts, contextWindow: number): Parameters<ModelRuntime["registerProvider"]>[1] {
  return {
    baseUrl: opts.baseUrl,
    api: "openai-completions",
    apiKey: "llama-local",
    models: [{
      id: opts.model,
      name: opts.model,
      reasoning: true,
      input: ["text"],
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
      contextWindow,
      maxTokens: 65536,
      thinkingLevelMap: { minimal: "low", medium: "high", max: "xhigh" },
      samplingParams: { temperature: 0 },
    }],
  };
}

function requireModel(runtime: ModelRuntime, modelId: string): AgentHandle["model"] {
  const model = runtime.getModel("llama-local", modelId);
  if (!model) throw new Error(`model not found after registerProvider: llama-local/${modelId}`);
  return model;
}

function stripFrontmatter(text: string): { body: string; skills: string[] } {
  if (!text.startsWith("---")) return { body: text.trim(), skills: [] };
  const end = text.indexOf("\n---", 3);
  if (end < 0) return { body: text.trim(), skills: [] };
  return { body: text.slice(end + 4).trim(), skills: skillsOf(text.slice(0, end)) };
}

function skillsOf(frontmatter: string): string[] {
  const line = frontmatter.split("\n").find((entry) => entry.startsWith("skills:"));
  return line ? line.slice("skills:".length).split(",").map((name) => name.trim()).filter(Boolean) : [];
}

function readSkillBody(repoRoot: string, name: string): string {
  return stripFrontmatter(readFileSync(join(repoRoot, ".pi", "skills", name, "SKILL.md"), "utf-8")).body;
}

export function assembleSystemPrompt(repoRoot: string, agent: string, extraSkills: string[] = []): string {
  const agentFile = stripFrontmatter(readFileSync(join(repoRoot, ".pi", "agents", `${agent}.md`), "utf-8"));
  const skillNames = [...new Set([...agentFile.skills, ...extraSkills])];
  return [agentFile.body, ...skillNames.map((name) => readSkillBody(repoRoot, name))].join("\n\n");
}

export function minimalRepairContractText(repoRoot: string): string {
  const body = readSkillBody(repoRoot, "minimal-repair");
  const heading = "## 公理・オントロジー修復の返答契約";
  const index = body.indexOf(heading);
  return index >= 0 ? body.slice(index) : body;
}

export async function runAgentOnce(handle: AgentHandle, repoRoot: string, runDir: string, opts: CliOpts, req: AgentRequest): Promise<string> {
  const agentDir = mkdtempSync(join(tmpdir(), "omoikane-pi-"));
  try {
    return await runAgentInDir(handle, repoRoot, runDir, opts, req, agentDir);
  } finally {
    rmSync(agentDir, { recursive: true, force: true });
  }
}

async function runAgentInDir(handle: AgentHandle, repoRoot: string, runDir: string, opts: CliOpts, req: AgentRequest, agentDir: string): Promise<string> {
  const session = await createSession(handle, repoRoot, opts, req, agentDir);
  session.subscribe((event) => appendPiEvent(runDir, event));
  try {
    return await promptSession(session, opts, req);
  } finally {
    session.dispose();
  }
}

async function createSession(handle: AgentHandle, repoRoot: string, opts: CliOpts, req: AgentRequest, agentDir: string) {
  const loader = new DefaultResourceLoader({
    cwd: repoRoot,
    agentDir,
    settingsManager: SettingsManager.create(repoRoot, agentDir, { projectTrusted: true }),
    systemPromptOverride: () => assembleSystemPrompt(repoRoot, req.agent, req.extraSkills ?? []),
    appendSystemPromptOverride: () => [],
  });
  await loader.reload({ resolveProjectTrust: async () => true });
  const { session } = await createAgentSession({
    cwd: repoRoot,
    model: handle.model,
    modelRuntime: handle.runtime,
    thinkingLevel: opts.thinking,
    sessionManager: SessionManager.inMemory(repoRoot),
    resourceLoader: loader,
    noTools: "all",
  });
  return session;
}

function appendPiEvent(runDir: string, event: unknown): void {
  mkdirSync(join(runDir, "logs"), { recursive: true });
  appendFileSync(join(runDir, "logs", "pi-events.jsonl"), `${eventLine(event)}\n`, "utf-8");
}

function eventLine(event: unknown): string {
  try {
    return JSON.stringify(event);
  } catch {
    return JSON.stringify({ type: "unserializable-event" });
  }
}

async function promptSession(session: Awaited<ReturnType<typeof createSession>>, opts: CliOpts, req: AgentRequest): Promise<string> {
  let timedOut = false;
  const timer = setTimeout(() => { timedOut = true; void session.abort(); }, opts.timeoutMs);
  try {
    await session.prompt(req.userText);
  } finally {
    clearTimeout(timer);
  }
  if (timedOut) throw new Error(`agent timeout after ${opts.timeoutMs}ms stage=${req.stage} agent=${req.agent}`);
  return session.getLastAssistantText() ?? missingReply(req);
}

function missingReply(req: AgentRequest): string {
  throw new Error(`empty agent reply stage=${req.stage} agent=${req.agent}`);
}

export function makeRunAgent(handle: AgentHandle, repoRoot: string, runDir: string, opts: CliOpts): PipelineCtx["runAgent"] {
  return (req) => runAgentOnce(handle, repoRoot, runDir, opts, req);
}

function modelsUrl(baseUrl: string): string {
  return `${baseUrl.replace(/\/$/, "")}/models`;
}

function propsUrl(baseUrl: string): string {
  const url = new URL(baseUrl);
  url.pathname = `${url.pathname.replace(/\/$/, "").replace(/\/v1$/, "")}/props`;
  return url.toString();
}

async function fetchJson(url: string): Promise<unknown> {
  const response = await fetch(url, { signal: AbortSignal.timeout(10000) });
  if (!response.ok) throw new Error(`GET ${url} failed: ${response.status}`);
  return response.json() as Promise<unknown>;
}

function modelIds(payload: unknown): string[] {
  const record = asRecord(payload, "models response");
  if (!Array.isArray(record.data)) throw new Error("models response missing data array");
  return record.data.flatMap((entry) => typeof entry === "object" && entry !== null && typeof (entry as { id?: unknown }).id === "string" ? [(entry as { id: string }).id] : []);
}

function propsContextWindow(payload: unknown): number | undefined {
  if (typeof payload !== "object" || payload === null) return undefined;
  const nCtx = (payload as { n_ctx?: unknown }).n_ctx;
  return typeof nCtx === "number" && nCtx > 0 ? nCtx : undefined;
}

export async function preflightModel(opts: CliOpts): Promise<number> {
  const models = modelIds(await fetchJson(modelsUrl(opts.baseUrl)));
  if (!models.includes(opts.model)) throw new Error(`model ${opts.model} not listed by ${opts.baseUrl}/models (have: ${models.join(", ")})`);
  const fromProps = await fetchJson(propsUrl(opts.baseUrl)).then(propsContextWindow).catch(() => undefined);
  return fromProps ?? opts.contextWindow ?? 1048576;
}
