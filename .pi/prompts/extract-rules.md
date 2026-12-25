# 工程: ルール抽出（EXTRACTING_RULES）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下の3フィールドがタスクに直接含まれる。ファイル読み込みは不要。

- `document_id` — 対象文書のID
- `normalized_text` — 正規化済み文書テキスト
- `source_metadata` — 出典メタデータ（パス・媒体種別等）

## 手順

1. 候補ルールの特定（文書中の規範的記述を抽出）
2. 分解（主体 / action / 条件 / 例外）
3. 原文引用（各ルールに対応する原文文書を特定）
4. EV-NNN 付与（引用文に根拠IDを採番）
5. 曖昧性フラグ（判定に迷った点を `ambiguities` に記録）

## 成果物の扱い

結果は Orchestrator への JSON 返答として返す。Orchestrator が `schemas/rule.schema.json` で検証し、`rules/rules.json` として永続化する。エージェント自身はファイルを書かない。