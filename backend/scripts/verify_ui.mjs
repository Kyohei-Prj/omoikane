// UI check for the pipeline frontend touchpoints.
//
// Prerequisites: backend on :8000, `bun run dev` (vite) on :5173, and
// `uv run python scripts/seed_ui_check.py` from backend/ to seed the
// review-surface thread. Usage: node verify_ui.mjs [base_url]
// One-time setup in this directory: bun install && bunx playwright install chromium

import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const BASE = process.argv[2] ?? "http://localhost:5173";
const HERE = dirname(fileURLToPath(import.meta.url));
const FIXTURE = resolve(HERE, "../../tests/fixtures/sample_business_rules.txt");
const OUT = "/tmp/opencode/ui-evidence";
mkdirSync(OUT, { recursive: true });

const failures = [];
function check(ok, label, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}: ${label}${detail ? ` (${detail})` : ""}`);
  if (!ok) failures.push(label);
}

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
page.on("pageerror", (err) => console.log("PAGE ERROR:", String(err).slice(0, 200)));

const newChatButton = page.getByRole("button", { name: "+ New" });
const stopButton = page.getByRole("button", { name: "Stop" });

async function pollUntil(predicate, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await predicate()) return true;
    await new Promise((r) => setTimeout(r, 300));
  }
  return false;
}

try {
  await page.goto(BASE);

  await page.getByRole("navigation").getByText("UI check review").click();
  await page.waitForSelector(".a2ui-surface", { timeout: 15_000 });
  const radios = page.locator(".a2ui-surface input[type=radio]");
  check((await radios.count()) === 6, "review surface rendered 2 questions x 3 options");
  const summaries = await page.locator(".a2ui-surface").textContent();
  check(summaries.includes("承認者は申請を承認する"), "item summaries rendered");
  await page.screenshot({ path: `${OUT}/01-review.png` });

  await radios.nth(0).check();
  await radios.nth(3).check();
  await page.locator(".a2ui-surface button", { hasText: "Approve" }).click();
  check(await pollUntil(() => stopButton.isVisible(), 20_000), "resume run started after approval");
  await page.waitForSelector(".answered-card", { timeout: 20_000 });
  const digest = await page.locator(".answered-card").textContent();
  check(digest.includes("RI-001 AM-001: 決定を記録する"), "answered card shows the decision digest", digest.trim().slice(0, 80));
  check((await page.locator(".a2ui-surface").count()) === 0, "interactive card removed after answer");
  await stopButton.click();
  // cancel only takes effect at ADK event boundaries; wait for the run to
  // finalise so its LLM work cannot contend with the upload below.
  check(await pollUntil(async () => !(await stopButton.isVisible()), 180_000),
    "cancelled resume run finalised");
  await page.screenshot({ path: `${OUT}/02-answered.png` });

  await page.getByRole("button", { name: "Artifacts", exact: true }).click();
  await page.waitForSelector(".artifact-pane .markdown-body", { timeout: 10_000 });
  const report = await page.locator(".artifact-pane .markdown-body").first().textContent();
  check((report ?? "").includes("Seeded artifact"), "artifact pane shows report content");
  await page.screenshot({ path: `${OUT}/03-artifact.png` });

  await page.reload();
  await page.waitForSelector(".answered-card", { timeout: 15_000 });
  const restored = await page.locator(".answered-card").textContent();
  check(restored.includes("RI-002 AM-002: 却下を記録する"), "answered card survives reload");

  await newChatButton.click();
  await page.getByRole("heading", { name: "New Chat" }).waitFor({ timeout: 10_000 });
  const uploadButton = page.getByTestId("upload-button");
  check(await pollUntil(() => uploadButton.isEnabled(), 10_000),
    "new thread ready before upload (no stale running state)");
  await page.setInputFiles('[data-testid="document-upload"]', FIXTURE);
  const uploadBubble = page.locator(".bg-blue-600", { hasText: /Run the ontology pipeline on RUN-/ });
  check(await pollUntil(async () => (await uploadBubble.count()) > 0, 60_000),
    "upload sent the pipeline message");
  check(await pollUntil(() => stopButton.isVisible(), 30_000), "pipeline run observable as running");
  const labelled = await pollUntil(
    () => page.getByText(/Checking pipeline status|Opening run/).first().isVisible(), 120_000);
  check(labelled, "tool calls stream with friendly labels");
  await page.screenshot({ path: `${OUT}/04-upload.png` });
  if (await stopButton.isVisible()) await stopButton.click();
} catch (error) {
  check(false, "scenario completed without exception", String(error).slice(0, 200));
  await page.screenshot({ path: `${OUT}/failure.png` }).catch(() => {});
} finally {
  await browser.close();
}

console.log();
if (failures.length > 0) {
  console.log(`${failures.length} check(s) failed:`, failures);
  process.exit(1);
}
console.log("all UI checks passed");
