# Ontology Pipeline

業務文書（DOCX、PDF、Markdown、Text）から、公理単位で根拠追跡可能な OWL 2 オントロジーを生成するシステムです。1つの業務文書を投入すると、出典（原文とルール）を引用したオントロジー、対応する SPARQL クエリ集、検証・監査レポートが得られます。

LLM 工程は pi SDK 経由でローカルの llama-server を使います（外部TTLの意味的差分分析だけは OpenAI 互換 API を直接呼びます）。決定論的な処理（検証、修復、状態管理、報告）は Python スクリプトが担います。LLM の返答は JSON スキーマと決定論的 gate で検証します。モデルの誤った出力はパイプラインを壊さず、修復または停止に回ります。

## パイプライン

```text
文書取込 → ルール抽出 → レビュー選別（人間承認） → CQ生成 → 用語定義
  → オントロジー設計 → SPARQL生成 → 検証（SHACL / SPARQL / 出典）
  → 失敗時: 診断 → 原因別ルーティング → 最小パッチ修復 → 再検証
  → 忠実性監査 → レポート生成
```

状態は13状態機械で管理し、`workspace/runs/<run_id>/manifest.json` に永続化します。状態変更の入口は `scripts/state/transition.py` ただ1つです。TypeScript 側は manifest を読むだけなので、CLI と Web で状態の概念がぶつかりません。

## 各工程の詳細

下表は実行順の主要工程です。「担当」は処理を行う agent 定義（`.pi/agents/`）または Python スクリプトです。LLM 工程は stage ごとに新しい pi SDK session で実行し、返答を JSON スキーマと gate で検証してから成果物として確定します。

| 工程（状態） | 担当 | 成果物 | gate |
|---|---|---|---|
| 取込（INGESTING） | Python（`extract_docx.py`、`extract_pdf.py`、`normalize_text.py`） | `source.txt`、`source-normalized.txt` | なし |
| ルール抽出（EXTRACTING_RULES） | rule-analyst | `rules/rules.json` | rule.schema.json、レビュー選別 |
| レビュー承認（AWAITING_APPROVAL） | 人間 | `review/review.json` の回答 | review.schema.json |
| CQ生成（GENERATING_CQ） | cq-designer | `cqs/cqs.json` | cq.schema.json、`check_references.py` |
| 用語定義（DEFINING_TERMS） | ontology-engineer | `terminology/glossary.json` | glossary.schema.json、`check_references.py` |
| オントロジー設計（DESIGNING_ONTOLOGY） | ontology-engineer | `ontology/assertions.json`、`ontology/ontology.ttl` | axiom.schema.json、`check_provenance.py`、`parse_turtle.py` |
| SPARQL生成（GENERATING_SPARQL） | query-engineer | `sparql/*.rq`、`sparql/queries.json` | `parse_turtle.py`、`check_sparql.py` |
| 検証（VALIDATING） | Python | `validation/iteration-NN/` | 下記「検証と修復」 |
| 忠実性監査（AUDITING_FIDELITY） | fidelity-auditor | `fidelity/fidelity.json` | fidelity.schema.json |
| レポート（COMPLETED） | Python（`generate_report.py`、`fingerprint.py`） | `report/report.md` | モデル fingerprint の記録 |

### レビュー承認

`review_triage.py` がルール抽出の結果から、未解決かつ（影響が high または設計を左右する）曖昧点だけを選別してレビュー項目にします。各項目は判断質問とか番号付き解釈の候補を持ちます。回答は `review/review.json` に `RESOLVED` として書き戻されます。判断しない項目は `UNSPECIFIED` のまま保持され、「未規定であること」が記録に残ります。CLI では exit code 3 で停止し、新UIのRunワークスペースではレビューパネルから回答または全件 UNSPECIFIED 承認を行います。

### 検証と修復（VALIDATING / REPAIRING）

検証 iteration は SHACL 検証、SPARQL 実行、Turtle パース、SPARQL チェック、出典チェックの5 gate を実行し、`collect_validation.py` が結果を `validation/iteration-NN/` に集約します。失敗時は validation-analyst が診断し、failure.schema.json 準拠の失敗報告を出力します。routing は根本原因別に分かれます。

- 公理と TTL の問題: `upsert_axioms`、`remove_axiom_ids`、任意の `ttl` からなる最小パッチを `apply_repair.py` で適用します。schema 検証は適用内で行われます
- ルール、CQ、用語集、SPARQL の問題: 返答形式は成果物全体ですが、変更は診断された対象に限定します（minimal-repair ポリシー）
- 修復ラウンドの前後で5成果物 family のスナップショットを取り、`check_repair_diff.py` が差分を検査します。LOCAL と ENTITY の診断では、エントリ単位（rule_id、cq_id、term、query_id と対応する `.rq` ファイル）で診断対象以外の更新を拒否します

修復の retry 上限は検証5回、監査2回です（manifest の `max_attempts` と `max_audit_attempts`）。診断が不可能な失敗（UNKNOWN、MULTIPLE_CAUSES、VALIDATION_INFRA_ISSUE など）または上限超過は `NEEDS_REVIEW` に遷移し、レポートを生成して停止します。

### 忠実性監査

fidelity-auditor が原文とオントロジーを照合し、ズレを findings（FID-NNN）として `fidelity/fidelity.json` に記録します。`passed` が false の場合、`triage_fidelity.py` が findings を修復指示に変換して検証失敗と同じ修復経路に入ります。修復後は再監査し、過去の findings は `fidelity/round-NNN.json` として残します。

### 完了後

`COMPLETED` と `NEEDS_REVIEW` の run はチャットで成果物への質問と修正指示を受け付けます。修正は提案→確認→反映の3段階で、反映時に検証が再実行されます。詳細は Web UI の節を参照してください。

## 要件

- Python 3.12 以上と [uv](https://docs.astral.sh/uv/)
- Bun（CLI と Web server の実行に必要）
- OpenAI 互換 API を持つローカル llama-server。既定は `http://localhost:9931/v1`、既定モデルは `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL` です。`--base-url` と `--model` で変更できます。Web UI の設定画面（`#/settings`）に保存すると、以降の run・resume・チャット・レポートの呼び出しへ引き継がれます

## クイックスタート

```bash
uv sync                                  # Python 依存
bun install                              # TypeScript 依存
bun run cli/main.ts run path/to/document.md
```

run id（`RUN-YYYYMMDD-NNN` 形式）が採番され、成果物が `workspace/runs/<run_id>/` に出力されます。レビュー承認の工程では exit code 3 で停止します。`approve` か新UIのレビューパネルで承認してから `resume` してください。

## ユーザーストーリー

**業務ルールを体系化したいドメイン専門家として**、文書1本を投入してオントロジーを受け取りたい。各公理は原文とルールの引用を持つので、三重項から出典までたどれます。

**答えたいことだけ答えたいレビュー担当として**、重要な曖昧点だけ提示されたい。判断が未規定の項目は `UNSPECIFIED` のまま残し、下流の設計に「未規定であること」を反映できます。

**実行をブラウザから見守りたいオペレーターとして**、進捗の監視、承認、再開をしたい。完了した run ではチャットで成果物に質問したり、修正指示を提案として受け取って「反映して検証を再実行する」で確定できます。新規 error を持ち込む修正は自動で復元されます。

**パイプライン全体をローカルで動かしたい開発者として**、CLI ですべての工程を駆動し、pytest と typecheck で裏付けたい。

## Web UI（Knowledge Studio）

```bash
bun run web    # フロントエンドをビルドして起動。既定 http://localhost:4317、ポートは PORT 環境変数で変更
```

- `/` が新UI（React）です。ホームからプロジェクトを作成し（業務文書をアップロード）、プロジェクトとRunの状況、初期レビュー、完了サマリーを確認できます
- 問題・改善事項（`#/issues`）と変更・バージョン（`#/changes`）も新UIです。監査・検証の所見からIssueを取り込み、AI修正案の差分レビュー、Versionの確定・比較・復元まで行えます
- RunワークスペースのAIチャットは、修正提案の生成から承認・却下、差分レビュー、検証再実行まで一連の流れで完結します。ChangeSetにIssueをリンクして適用すると、検証成功ならVERIFIED、未成功ならAPPLIEDへ状態が自動遷移します
- 外部TTL（GraphRAGなど）を取り込み、現行モデルとの構造差分からIssue化できます。「意味的差分の分析（AI）」で粒度・制約・ドメインの乖離などの意味的な変化を分析し、結果を保存できます。比較が標準で、自動マージはありません
- 設定（`#/settings`）でモデル・API接続先・実行設定を保存できます。空欄の項目はCLIの既定値が使われ、run・resume・チャット・レポートの呼び出しへ引き継がれます
- プロジェクトは `workspace/projects/*/project.json`、Issue・Version・外部TTLインポートは同じく配下の `issues/`・`versions/`・`imports/`、設定は `workspace/settings.json`、変更履歴は run 配下 `chat/changesets/` に保存されます（いずれもGit管理外）。manifest はパイプライン外から書き換えません
- 旧Runコンソール（`/console`）は削除済みです。すべて新UIで完結します
- Web server は CLI を subprocess として起動します。同時実行できる run は1つです
- Web server は既定で全インターフェースにリッスンし、APIは認証なしです。信頼できないネットワークには公開しないでください
- サーバ起動後に `node scripts/acceptance-web.mjs` を実行すると、API・Version・インポート・冪等性・gate・設定・自動遷移・解析の受け入れチェック（28項目）を回せます。既定のチェック対象は `PROJ-20261228-002` / `RUN-20261228-005` です。別データでは `WEB_BASE` / `WEB_PROJECT` / `WEB_RUN` 環境変数で上書きしてください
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

`run`・`resume`・`chat` は `--base-url`・`--model`・`--context-window`・`--thinking`・`--timeout-ms` で接続先と実行設定を変更できます。

exit code は 0 成功、1 ランタイムエラー、2 引数エラー、3 承認待ち、4 NEEDS_REVIEW、5 FAILED です。

## ディレクトリ

```text
cli/               TypeScript の dispatch と pi SDK session
scripts/           Python の決定論的 gate（検証、修復、状態、報告）
.pi/               工程プロンプト、agent 定義、スキル
schemas/           成果物それぞれの JSON Schema
web/               Knowledge Studio（Bun の HTTP server、React frontend）
workspace/         runs・uploads・projects・settings（Git 管理外）
docs/              設計文書
```

## Tech stack

| レイヤー | 採用技術 |
|---|---|
| CLI・Web server | TypeScript、Bun、`node:http` |
| LLM 実行 | `@earendil-works/pi-coding-agent` SDK。stage ごとに専用 session。意味的差分分析のみAPI直接呼び |
| モデル | ローカルの llama-server（OpenAI 互換 API） |
| 決定論的 gate | Python 3.12、uv、rdflib、pyshacl、jsonschema |
| frontend | React 19 + TSX。`bun build` でバンドル（`bun run build:web`）。Vite 等は不使用 |
| 永続化 | ファイルシステムのみ。正本は `manifest.json` |

## テスト

```bash
uv run pytest        # 197 件
bun run typecheck
```

## 読了後の参照

- [パイプラインの詳細設計](docs/ontology-pipeline-design.md)
- [AGENTS.md](AGENTS.md)。このリポジトリで作業する AI エージェント向けの規則