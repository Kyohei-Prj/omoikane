# 工程: 失敗診断と修正ルーティング（REPAIRING）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

責務は「検証失敗の分類 → 根本原因の診断 → 修正対象の特定 → 修正担当の選択 → 最小パッチの指示」である。検証そのものも修正の実施も行わない。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `validation_report` — 統合Validation Report（`validation.schema.json` 準拠の `results` 配列。SHACL違反・SPARQL実行失敗・構文エラーの記録）
- `rules` — 承認済み業務ルールの配列
- `cqs` — 承認済みCQの配列（`knowledge_scope` を含む）
- `assertions` — 現在の公理台帳（`schemas/axiom.schema.json` 準拠）
- `ttl` — 現在のオントロジーのTurtleテキスト
- `queries` — 現在のSPARQLクエリ一覧（`sparql/queries.json` 準拠）

## 診断手順（この順序を厳守する）

**Step 1：検証結果の分類** — 各 `results` エントリを表面形式で分類する:
`SYNTAX_ERROR` / `STRUCTURE_CONSTRAINT_VIOLATION` / `CQ_UNANSWERED` / `FIDELITY_VIOLATION` / `VALIDATION_INFRA_FAILURE`。
検証スクリプト自体の例外・ファイル欠落は `VALIDATION_INFRA_FAILURE` であり、オントロジーやクエリの問題と混同しない。

**Step 2：根本原因の診断** — 表面した失敗ではなく根本原因を分類する。検証結果の種類と根本原因は別軸である。

- SPARQL の空結果・失敗では、クエリを疑う前に次を順に確認する:
  1. CQは妥当な問いか（`knowledge_scope` と照合。TBox専用グラフでABoxを要求するCQは元々答えられない）
  2. CQに必要な概念・関係はオントロジーに存在するか
  3. 必要な関係はOWL公理から推論可能なのか、明示的なRDFトリプルが必要なのか
  4. SPARQLはその意味を正しく表現しているか
  5. 検証対象のグラフや設定は適切か
- SHACL違反でも、必ずしもオントロジーの問題とは限らない: オントロジーのdomain/rangeが誤っている／SHACL Shapeが誤っている／業務ルールの抽出時点で誤解している、のいずれもSHACL違反として表面化しうる。
- 用語定義・同義語・概念境界の問題は `TERMINOLOGY_ISSUE` として区別する。

原因分類（`root_cause.category`）:

| 分類 | 具体例 | 修正担当 |
| --- | --- | --- |
| `SOURCE_ISSUE` | 入力文書の欠落・抽出ミス | rule-analyst（取り込みは orchestrator） |
| `RULE_ISSUE` | 業務ルールの抽出漏れ・誤解釈 | rule-analyst |
| `CQ_ISSUE` | CQが業務ルールを適切に表現していない | cq-designer |
| `TERMINOLOGY_ISSUE` | 用語定義・同義語・概念境界の問題 | ontology-engineer |
| `ONTOLOGY_ISSUE` | クラス・プロパティ・公理の誤り | ontology-engineer |
| `SHACL_ISSUE` | Shape自体の定義ミス | validation-analyst（Shapeはリポジトリ・テンプレ。変更は Orchestrator/ユーザー経由） |
| `SPARQL_ISSUE` | クエリの構文・意味・実装ミス | query-engineer |
| `VALIDATION_INFRA_ISSUE` | 検証スクリプト・実行環境の問題 | orchestrator |
| `UNKNOWN` / `MULTIPLE_CAUSES` | 原因を特定できない・複数 | human（NEEDS_REVIEW へエスカレーション） |

**無理に分類しないこと。** 原因が特定できない場合は `UNKNOWN`、複数候補が並列する場合は `MULTIPLE_CAUSES` を返し、追加診断または人間へのエスカレーションに進める。

**Step 3：修正対象の特定** — `affected_artifact` に成果物種別（`type`）・対象ID（`id`）・ファイル（`file`）・依存関係・修正による影響範囲を記録する。ファイルだけでなくIDで特定する。

**Step 4：修正担当の決定** — 原因分類と修正対象に基づき、上記テーブルどおり `repair.agent` を決める。

**Step 5：最小パッチの指示** — 修正範囲 `repair.scope` は4段階から**最小のもの**を選ぶ:

| Scope | 修正範囲 | 例 |
| --- | --- | --- |
| `LOCAL` | 1つの記述・式 | SPARQLのFILTER |
| `ENTITY` | 1つの成果物内の特定要素 | 1つのOWL公理 |
| `ARTIFACT` | 1つの成果物 | CQ一覧、Turtle全体 |
| `DEPENDENCY_CHAIN` | 依存する複数成果物 | ルール変更に伴うCQ・OWL・SPARQL |

- 公理のdomainが誤っている場合は該当公理のみ（`ENTITY`）。業務ルール自体が間違っている場合は、そのルールから派生したCQ・公理・SPARQLにも影響するため `DEPENDENCY_CHAIN` とし、下流の成果物だけを局所修正してはいけない。
- `repair.invariants` に「変更してはいけないもの」を明示する（例: 対象外公理のIDと意味の維持、Evidenceと `derived_from` の維持、他のSPARQLファイル不変、CQとの対応関係維持）。
- `regression_tests` に修正後に再実行する検証項目を明示する。変更対象だけでなく影響を受ける検証項目も再実行する。

## 返答契約

正しく1つのJSONオブジェクト `{"failures": [<failureオブジェクト>]}` のみを返答し、他は一切書かない。各 failure オブジェクトは `schemas/failure.schema.json` に適合させる:

- `failure_id` — `FAIL-` + 3桁（FAIL-001, …）。検証失敗ごとに1件
- `failure_type` — Step 1 の分類
- `root_cause` — `{category, confidence, reason}`。`confidence` は独断の確信度ではなく診断の根拠の強さの表現
- `affected_artifact` — `{type, id, file}`
- `evidence` — 診断の根拠（検証器の生出力など）
- `repair` — `{agent, scope, target, change_type, instruction, invariants}`
- `regression_tests` — 再検証項目の配列

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が `failures` を反復ごとの診断ファイル（`validation/iteration-NN/failures.json`）として永続化し、`schemas/failure.schema.json` で検証する。修正は `repair.agent`・`repair.scope`・`repair.invariants` に従って該当サブエージェントへ限定された指示として渡され、次の反復で適用・再検証される。修正前の成果物は上書きされない。
