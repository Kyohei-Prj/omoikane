# Ontology Pipeline

業務文書（DOCX、PDF、Markdown、Text）から、公理単位で根拠追跡可能な OWL 2 オントロジーを生成するシステムです。1つの業務文書を投入すると、出典（原文とルール）を引用したオントロジー、対応する SPARQL クエリ集、検証・監査レポートが得られます。

パイプラインは pi エージェントが駆動します。LLM 工程は `.pi/agents/` の agent 定義と `.pi/prompts/` の工程プロンプトで構成し、stage ごとに新しい session で実行します。決定論的な処理（検証、修復、状態管理、報告）は Python スクリプトが担います。LLM の返答は JSON スキーマと決定論的 gate で検証します。モデルの誤った出力はパイプラインを壊さず、修復または停止に回ります。

## パイプライン

```text
文書取込 → ルール抽出 → レビュー選別（人間承認） → CQ生成 → 用語定義
  → オントロジー設計 → 忠実性監査（失敗時: 修復 → 再監査。通過時: オントロジー確定）
  → SPARQL生成 → 検証（SHACL / SPARQL / 出典）
  → 失敗時: 診断 → 原因別ルーティング → 最小パッチ修復 → 再検証
  → レポート生成
```

オントロジーの意味的確定（監査通過・`ontology_freeze` 記録）をクエリ生成の前提にします。監査修復がクエリを壊れる前に公理を確定させるため、SPARQL生成は監査通過後のみ実行されます。

状態は13状態機械で管理し、`workspace/runs/<run_id>/manifest.json` に永続化します。状態変更の入口は `scripts/state/transition.py` ただ1つです。

## 各工程の詳細

下表は実行順の主要工程です。「担当」は処理を行う agent 定義（`.pi/agents/`）または Python スクリプトです。LLM 工程は stage ごとに新しい session で実行し、返答を JSON スキーマと gate で検証してから成果物として確定します。

| 工程（状態） | 担当 | 成果物 | gate |
|---|---|---|---|
| 取込（INGESTING） | Python（`extract_docx.py`、`extract_pdf.py`、`normalize_text.py`） | `source.txt`、`source-normalized.txt` | なし |
| ルール抽出（EXTRACTING_RULES） | rule-analyst | `rules/rules.json` | rule.schema.json、レビュー選別 |
| レビュー承認（AWAITING_APPROVAL） | 人間 | `review/review.json` の回答 | review.schema.json |
| CQ生成（GENERATING_CQ） | cq-designer | `cqs/cqs.json` | cq.schema.json、`check_references.py` |
| 用語定義（DEFINING_TERMS） | ontology-engineer | `terminology/glossary.json` | glossary.schema.json、`check_references.py` |
| オントロジー設計（DESIGNING_ONTOLOGY） | ontology-engineer | `ontology/assertions.json`、`ontology/ontology.ttl` | axiom.schema.json、`check_provenance.py`、`parse_turtle.py`、`check_vocabulary.py` |
| 忠実性監査（AUDITING_FIDELITY） | fidelity-auditor | `fidelity/fidelity.json`（通過時 manifest に `ontology_freeze`） | fidelity.schema.json |
| SPARQL生成（GENERATING_SPARQL） | query-engineer | `sparql/*.rq`、`sparql/queries.json` | `parse_turtle.py`、`check_sparql.py` |
| 検証（VALIDATING） | Python | `validation/iteration-NN/` | 下記「検証と修復」 |
| レポート（COMPLETED） | Python（`generate_report.py`、`fingerprint.py`） | `report/report.md` | モデル fingerprint の記録 |

Orchestrator の手順全体は `.pi/skills/pipeline-orchestration/SKILL.md` に定義しています。

### レビュー承認

`review_triage.py` がルール抽出の結果から、未解決かつ（影響が high または設計を左右する）曖昧点だけを選別してレビュー項目にします。各項目は判断質問とか番号付き解釈の候補を持ちます。パイプライン実行中、pi が判断質問を提示して待機します。回答は `review/review.json` に `RESOLVED` として書き戻されます。判断しない項目は `UNSPECIFIED` のまま保持され、「未規定であること」が記録に残ります。

### 検証と修復（VALIDATING / REPAIRING）

検証 iteration は SHACL 検証、SPARQL 実行、Turtle パース、SPARQL チェック、出典チェック、語彙宣言チェックの6 gate を実行し、`collect_validation.py` が結果を `validation/iteration-NN/` に集約します。失敗時は validation-analyst が診断し、failure.schema.json 準拠の失敗報告を出力します。routing は根本原因別に分かれます。

- 公理と TTL の問題: `upsert_axioms`、`remove_axiom_ids`、任意の `ttl` からなる最小パッチを `apply_repair.py` で適用します。schema 検証は適用内で行われます
- ルール、CQ、用語集、SPARQL の問題: 返答形式は成果物全体ですが、変更は診断された対象に限定します（minimal-repair ポリシー）
- 設計工程（DESIGNING_ONTOLOGY）の gate 失敗（`check_provenance.py` の citation 不一致など）は、gate 出力から failures を合成して `design_failed` 遷移（`retry.context = design`）で修復ループに入ります。修復 Rounds は `validation/design-repair-NN/` にあり、`repair_complete` 後は AUDITING_FIDELITY へ戻ります。上限超過や同一 failure の反復は NEEDS_REVIEW に路由します
- オントロジー確定（`ontology_freeze` 記録）後の検証失敗で公理変更を要する診断（ONTOLOGY_ISSUE / TERMINOLOGY_ISSUE）は、修復せず NEEDS_REVIEW へ路由します。凍結後の公理変更は設計監査の不足の信号です
- 修復ラウンドの前後で5成果物 family のスナップショットを取り、`check_repair_diff.py` が差分を検査します。LOCAL と ENTITY の診断では、エントリ単位（rule_id、cq_id、term、query_id と対応する `.rq` ファイル）で診断対象以外の更新を拒否します

修復の retry 上限は検証5回、監査2回です（manifest の `max_attempts` と `max_audit_attempts`）。診断が不可能な失敗（UNKNOWN、MULTIPLE_CAUSES、VALIDATION_INFRA_ISSUE など）または上限超過は `NEEDS_REVIEW` に遷移し、レポートを生成して停止します。

### 忠実性監査

fidelity-auditor が原文とオントロジーを照合し、ズレを findings（FID-NNN）として `fidelity/fidelity.json` に記録します。この監査は SPARQL生成の前に実行され、オントロジーの意味的確定を担います。`passed` が真の場合、manifest に `ontology_freeze` を記録して SPARQL生成へ進みます。`passed` が false の場合、`triage_fidelity.py` が findings を修復指示に変換して修復ループに入ります（修復後は再監査、SPARQL はまだ生成されていないためクエリ修復には波及しません）。過去の findings は `fidelity/round-NNN.json` として残します。

## 要件

- Python 3.12 以上と [uv](https://docs.astral.sh/uv/)
- pi と pi-subagents（パイプラインの live 実行に必要）

## クイックスタート

```bash
uv sync
```

このディレクトリで pi を起動し、`/run-ontology-pipeline <document> [run_id]` を実行します。document は TXT / DOCX / PDF / Markdown のパスです。run_id を省略すると `RUN-YYYYMMDD-NNN` 形式で採番され、成果物が `workspace/runs/<run_id>/` に出力されます。レビュー承認の工程では pi が判断質問を提示して待機します。機械的な検証だけなら `uv run pytest tests/test_pipeline.py` で足ります。

## ユーザーストーリー

**業務ルールを体系化したいドメイン専門家として**、文書1本を投入してオントロジーを受け取りたい。各公理は原文とルールの引用を持つので、三重項から出典までたどれます。

**答えたいことだけ答えたいレビュー担当として**、重要な曖昧点だけ提示されたい。判断が未規定の項目は `UNSPECIFIED` のまま残し、下流の設計に「未規定であること」を反映できます。

**パイプライン全体をローカルで動かしたい開発者として**、pi と Python スクリプトだけで全工程を駆動し、pytest で裏付けたい。

## ディレクトリ

```text
.pi/               工程プロンプト、agent 定義、スキル（Orchestrator の手順を含む）
scripts/           Python の決定論的 gate（検証、修復、状態、報告）
schemas/           成果物それぞれの JSON Schema
ontology/          SHACL shapes
tests/             pytest
workspace/         runs・uploads・documents（Git 管理外）
docs/              設計文書
```

## Tech stack

| レイヤー | 採用技術 |
|---|---|
| パイプライン駆動 | pi エージェント。`.pi/` の prompt・agent・skill 定義。stage ごとに専用 session |
| 決定論的 gate | Python 3.12、uv、rdflib、pyshacl、jsonschema |
| 永続化 | ファイルシステムのみ。正本は `manifest.json` |

## テスト

```bash
uv run pytest        # 206 件
```

## 読了後の参照

- [パイプラインの詳細設計](docs/ontology-pipeline-design.md)
- [UI/UX 再設計ブリーフ](docs/redesign-uiux.md)。Web UI は削除済み。再設計の出发点
- [AGENTS.md](AGENTS.md)。このリポジトリで作業する AI エージェント向けの規則