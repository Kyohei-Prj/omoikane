# 工程: 忠実性監査（AUDITING_FIDELITY）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `rules` — 承認済み業務ルールの配列（`AWAITING_APPROVAL` ゲート通過済み）
- `source_text` — 正規化済み原文テキスト（入力文書から抽出・正規化したプレーンテキスト）
- `assertions` — 現在の公理台帳（`schemas/axiom.schema.json` 準拠）
- `ontology_ttl` — 現在のオントロジーのTurtleテキスト

原文テキスト（`source_text`）をインラインで渡すことで、ルール↔原文↔公理の3点照合を監査可能にする。evidence 引用から原文への機械的な復元は行わない（evidence gap は findings で表面化する）。

## 手順

1. ルールの欠落確認 — 承認済みルールごとに、`assertions` の `derived_from` 経由で対応する公理が存在するか照合する
2. 根拠のない公理の検出 — 各公理の evidence が `rules` と `source_text` に照らして裏付けられるか確認する（`UNSUPPORTED` 以外の kind の公理を特に注視する）
3. 例外条件の欠落確認 — `source_text` にある例外条件（「〜を除く」「〜でない限り」等）が公理上で表現されているか確認する
4. 過剰一般化の検出 — 公理がルール・原文の範囲を越えて広く主張していないか確認する
5. findings をまとめ、blocking な所見があれば `passed: false` として `passed` を判定する

## 返答契約

正しく1つのJSONオブジェクト `{"passed": <bool>, "findings": [{"kind": "...", "detail": "..."}]}` のみを返答し、他は一切書かない（`schemas/fidelity.schema.json` 適合）。
`kind` は自由文字列、`detail` には該当する識別子（`axiom_id` / `rule_id`）と引用テキストを明示する。

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が返答を `fidelity/fidelity.json` として永続化し、`scripts/validate_artifact.py` と `schemas/fidelity.schema.json` で検証する。`passed` が真なら状態遷移は `COMPLETED` へ、偽なら `NEEDS_REVIEW` に入る（findings を添える）。監査の自動修正ループは持たない。