# verify-workspace-ui

WebワークスペースUIの受け入れチェック（Playwright、18項目）。

前提:

```bash
PORT=4399 bun run web/server.ts &          # サーバ起動
mkdir -p /tmp/opencode/uiverify && cd /tmp/opencode/uiverify
bun add playwright-core                     # 検証専用ディレクトリに導入
bun run /home/kyohei/Projects/experiment/omoikane/scripts/verify-workspace-ui.ts
```

データ前提: `PROJ-20261228-002` / `RUN-20261228-005`（NEEDS_REVIEW、未解決Issueあり）。
ブラウザは `~/.cache/ms-playwright/chromium-1248` を使用。スクリーンショットは `/tmp/opencode/uiverify/shots/` に保存。
