import { chromium } from "playwright-core";
import { mkdirSync } from "node:fs";

const BASE = "http://localhost:4399";
const SHOTS = "/tmp/opencode/uiverify/shots";
mkdirSync(SHOTS, { recursive: true });

const results: string[] = [];
function check(name: string, ok: boolean, detail = "") {
  results.push(`${ok ? "ok" : "FAIL"} ${name}${detail === "" ? "" : ` (${detail})`}`);
  if (!ok) process.exitCode = 1;
}

const browser = await chromium.launch({ executablePath: process.env.HOME + "/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome", args: ["--no-sandbox"] });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors: string[] = [];
page.on("pageerror", (error) => errors.push(String(error)));

await page.goto(`${BASE}/#/`);
await page.waitForSelector(".card.project-card", { timeout: 5000 });
check("home shows project cards", (await page.locator(".card.project-card").count()) > 0);
await page.screenshot({ path: `${SHOTS}/01-home.png` });

await page.goto(`${BASE}/#/projects/PROJ-20261228-002`);
await page.waitForSelector("text=ワークスペースを開く", { timeout: 5000 });
check("legacy #/projects redirect lands on project workspace", page.url().includes("#/p/PROJ-20261228-002"), page.url());

await page.goto(`${BASE}/#/runs/RUN-20261228-005`);
await page.waitForSelector(".workspace", { timeout: 5000 });
check("legacy #/runs redirect lands on run workspace", page.url().includes("#/r/RUN-20261228-005"), page.url());

const sidebar = await page.locator(".sidebar").innerText();
check("sidebar shows settings link", sidebar.includes("設定"), sidebar.slice(0, 60).replace(/\n/g, "|"));
const treeText = await page.locator(".tree-project").first().innerText();
check("sidebar shows project name", treeText.length > 0, treeText.replace(/\n/g, "|"));
const runNodes = await page.locator(".tree-run").count();
check("sidebar shows run nodes", runNodes > 0, String(runNodes));
check("active run node marked", (await page.locator(".tree-run.active").count()) === 1);

const leftText = await page.locator(".pane-left").innerText();
check("left pane shows needs-review banner", leftText.includes("確認が必要です"));
check("left pane shows findings section", leftText.includes("確認が必要な事項"));
check("left pane shows chat", leftText.includes("AIチャット"));
check("left pane shows stage progress", leftText.includes("業務ルールを抽出"));
await page.screenshot({ path: `${SHOTS}/02-workspace.png`, fullPage: false });

const findingCards = page.locator(".finding-card");
const cardCount = await findingCards.count();
check("findings cards rendered", cardCount > 0, String(cardCount));
await page.locator(".findings-head input[type='checkbox']").check();
await page.waitForTimeout(300);
const resolvedCount = await findingCards.count();
check("resolved toggle shows more or equal", resolvedCount >= cardCount, `${cardCount} -> ${resolvedCount}`);
await page.locator(".findings-head input[type='checkbox']").uncheck();

await findingCards.first().locator("button", { hasText: "修正する" }).click();
const draft = await page.locator("textarea[aria-label='チャットメッセージ']").inputValue();
check("fix button seeds chat draft", draft.includes("問題:") && draft.includes("実際の業務では"), draft.slice(0, 50).replace(/\n/g, "|"));
await page.screenshot({ path: `${SHOTS}/03-finding-seeds-chat.png` });

await findingCards.first().locator("button", { hasText: "根拠と履歴" }).click();
const detailText = await page.locator(".finding-detail").first().innerText();
check("finding detail shows evidence or empty note", detailText.includes("原文の根拠") || detailText.includes("原文の引用はまだありません"), detailText.slice(0, 40));

await page.locator(".tab-bar button", { hasText: "検証・監査" }).click();
await page.waitForSelector("text=忠実性監査", { timeout: 5000 });
const rightText = await page.locator(".pane-right").innerText();
check("audit tab shows validation and fidelity", rightText.includes("検証") && rightText.includes("passed"));
await page.screenshot({ path: `${SHOTS}/04-audit-tab.png` });

await page.locator(".tab-bar button", { hasText: "履歴" }).click();
await page.waitForTimeout(500);
const historyText = await page.locator(".pane-right").innerText();
check("history tab shows versions and changesets", historyText.includes("Version") || historyText.includes("変更記録"), historyText.slice(0, 60).replace(/\n/g, "|"));

await page.locator(".tab-bar button", { hasText: "業務ルール" }).click();
await page.waitForTimeout(500);
const rulesText = await page.locator(".pane-right").innerText();
check("rules tab shows table or empty note", rulesText.includes("ID") || rulesText.includes("まだ生成されていません"), rulesText.slice(0, 40));

await page.goto(`${BASE}/#/r/RUN-20261228-004`);
await page.waitForSelector(".workspace", { timeout: 5000 });
const failedLeft = await page.locator(".pane-left").innerText();
check("FAILED run hides findings", !failedLeft.includes("確認が必要な事項"));
check("FAILED run has no chat input", (await page.locator("textarea[aria-label='チャットメッセージ']").count()) === 0);

await page.goto(`${BASE}/#/r/RUN-20261228-005`);
await page.waitForSelector(".finding-card", { timeout: 5000 });
await page.locator(".finding-card").first().locator("button", { hasText: "修正する" }).click();
await page.goto(`${BASE}/#/r/RUN-20261227-E2E2`);
await page.waitForSelector(".workspace", { timeout: 5000 });
const leakedDraft = await page.locator("textarea[aria-label='チャットメッセージ']").inputValue();
check("chat draft resets across runs", leakedDraft === "", leakedDraft.slice(0, 30));

await page.goto(`${BASE}/#/settings`);
await page.waitForSelector("text=設定", { timeout: 5000 });
check("settings route still works", page.url().includes("#/settings"));

check("no page errors", errors.length === 0, errors.join("; ").slice(0, 200));

await browser.close();
console.log(results.join("\n"));