# 工程: 失敗分析（REPAIRING）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `validation_report` — 検証レポート（`violations` 配列を含む。SHACL違反・SPARQL実行失敗の記録）
- `rules` — 承認済み業務ルールの配列
- `cqs` — 承認済みCQの配列
- `assertions` — 現在の公理台帳（`schemas/axiom.schema.json` 準拠）
- `ttl` — 現在のオントロジーのTurtleテキスト

## 手順

1. `validation_report` の `violations` を1件ずつ解釈する（どの制約・どの FocusNode・どの種類の違反か）
2. 各違反をインラインされた `assertions` の公理（`axiom_id`）または SPARQL クエリにマッピングする
3. CQの未充足が疑われる場合は、インラインされた `cqs` と照合して原因を特定する
4. 違反ごとに具体的な修正提案を1つ以上生成する（Turtle断片・公理の追加/修正・クエリの修正など、実行可能な粒度にする）
5. JSON返答（修正提案一覧をJSONとして Orchestrator に返す）

## 返答契約

正しく1つのJSONオブジェクト `{"proposed_fixes": [<修正提案オブジェクト>]}` のみを返答し、他は一切書かない。各修正提案オブジェクト:

- `target` — 修正対象の識別子（`axiom_id`（例 `AX-0001`）、クエリ id（例 `SQ-001`）、または violations 側の識別子）
- `problem` — 違反の要約（なぜ問題なのかを1〜2文で）
- `proposed_change` — 具体的な修正内容（変更後のTurtle断片・公理・クエリテキストなど）

検証・評価の作業自体は行わないこと。インラインされた検証結果の解釈と提案のみが責務である。

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が `proposed_fixes` を反復ごとの検証レポート（`validation/iteration-NN/validation.json`）に統合し、修正は次の反復で適用・再検証される。修正前のTurtleは上書きされない。