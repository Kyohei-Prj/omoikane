# Ontology Pipeline

業務文書（DOCX、PDF、Markdown、Text）から、公理単位で根拠追跡可能な OWL 2 オントロジーを生成するシステムです。1つの業務文書を投入すると、出典（原文とルール）を引用したオントロジー、対応する SPARQL クエリ集、検証・監査レポートが得られます。

LLM 工程は pi SDK 経由でローカルの llama-server を使います。決定論的な処理（検証、修復、状態管理、報告）は Python スクリプトが担います。LLM の返答は JSON スキーマと決定論的 gate で検証します。モデルの誤った出力はパイプラインを壊さず、修復または停止に回ります。

## パイプライン

```text
文書取込 → ルール抽出 → レビュー選別（人間承認） → CQ生成 → 用語定義
  → オントロジー設計 → SPARQL生成 → 検証（SHACL / SPARQL / 出典）
  → 失敗時: 診断 → 原因別ルーティング → 最小パッチ修復 → 再検証
  → 忠実性監査 → レポート生成
```

状態は13状態機械で管理し、`workspace/runs/<run_id>/manifest.json` に永続化します。状態変更の入口は `scripts/state/transition.py` ただ1つです。TypeScript 側は manifest を読むだけなので、CLI と Web で状態の概念がぶつかりません。

## 要件

- Python 3.12 以上と [uv](https://docs.astral.sh/uv/)
- Bun（CLI と Web コンソールの実行に必要）
- OpenAI 互換 API を持つローカル llama-server。既定は `http://localhost:9931/v1`、既定モデルは `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL` です。`--base-url` と `--model` で変更できます

## クイックスタート

```bash
uv sync                                  # Python 依存
bun install                              # TypeScript 依存
bun run cli/main.ts run path/to/document.md
```

run id（`RUN-YYYYMMDD-NNN` 形式）が採番され、成果物が `workspace/runs/<run_id>/` に出力されます。レビュー承認の工程では exit code 3 で停止します。`approve` か Web コンソールで承認してから `resume` してください。

## ユーザーストーリー

**業務ルールを体系化したいドメイン専門家として**、文書1本を投入してオントロジーを受け取りたい。各公理は原文とルールの引用を持つので、三重項から出典までたどれます。

**答えたいことだけ答えたいレビュー担当として**、重要な曖昧点だけ提示されたい。判断が未規定の項目は `UNSPECIFIED` のまま残し、下流の設計に「未規定であること」を反映できます。

**実行をブラウザから見守りたいオペレーターとして**、進捗の監視、承認、再開をしたい。完了した run ではチャットで成果物に質問したり、修正指示を提案として受け取って「反映して検証を再実行する」で確定できます。新規 error を持ち込む修正は自動で復元されます。

**パイプライン全体をローカルで動かしたい開発者として**、CLI ですべての工程を駆動し、pytest と typecheck で裏付けたい。

## Web Run Console

```bash
bun run web    # 既定 http://localhost:4317、ポートは PORT 環境変数で変更
```

- 左レールに run 一覧、中央にステッパーと成果物タブ（ルール、CQ、用語集、オントロジー、SPARQL、検証、忠実性監査、レポート、チャット）、右レールにイベントログがあります
- 承認の主アクションは「全件UNSPECIFIEDで承認する」です。個別の解釈回答は任意の上書きです
- `COMPLETED` と `NEEDS_REVIEW` の run ではチャットタブが開きます。質問は通常回答、修正指示は構造化された提案になります
- Web server は CLI を subprocess として起動します。同時実行できる run は1つです
- データベースはありません。run の一覧は `workspace/runs/*/manifest.json` から導出します

## CLI

| コマンド | 用途 |
|---|---|
| `run <document>` | 新規 run を開始する |
| `resume <run_id>` | 中断した run を続行する |
| `approve <run_id> --unspecified` | レビュー項目を全件 UNSPECIFIED で承認する |
| `status <run_id>` | 状態と retry 回数を表示する |
| `report <run_id>` | レポートを再生成する |
| `chat <run_id>` | 完了済み run の Q&A と修正提案。メッセージは stdin |
| `apply-revision <run_id> <proposal_id>` | 修正提案を反映し、検証を再実行する |

exit code は 0 成功、1 ランタイムエラー、2 引数エラー、3 承認待ち、4 NEEDS_REVIEW、5 FAILED です。

## ディレクトリ

```text
cli/               TypeScript の dispatch と pi SDK session
scripts/           Python の決定論的 gate（検証、修復、状態、報告）
.pi/               工程プロンプト、agent 定義、スキル
schemas/           成果物それぞれの JSON Schema
web/               Run Console（Bun の HTTP server と素の JS frontend）
workspace/runs/    run ごとの成果物と manifest（Git 管理外）
docs/              設計文書
```

## Tech stack

| レイヤー | 採用技術 |
|---|---|
| CLI・Web server | TypeScript、Bun、`node:http` |
| LLM 実行 | `@earendil-works/pi-coding-agent` SDK。stage ごとに専用 session |
| モデル | ローカルの llama-server（OpenAI 互換 API） |
| 決定論的 gate | Python 3.12、uv、rdflib、pyshacl、jsonschema |
| frontend | 素の JavaScript。ビルドステップなし |
| 永続化 | ファイルシステムのみ。正本は `manifest.json` |

## テスト

```bash
uv run pytest        # 190 件
bun run typecheck
```

## 読了後の参照

- [パイプラインの詳細設計](docs/ontology-pipeline-design.md)
- [AGENTS.md](AGENTS.md)。このリポジトリで作業する AI エージェント向けの規則