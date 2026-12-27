# 工程: 用語定義（DEFINING_TERMS）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。

- `rules` — 承認済み業務ルールの配列
- `cqs` — CQの配列

## 手順

1. ルールの subject/action/conditions/exceptions と CQ の `required_concepts` から概念を抽出する
2. 各概念の定義＋同義語を `terminology-engineering` スキルの知識に従い付与する。すべての用語に `kind`（`class` / `property` / `event` / `datatype` / `other`）と `english_name`（文書に英名の定義があればそれを採用）を必須で付与する
3. 用語↔ルールの対応を記録する（`related_rules` は承認済み `BR-NNN` のみ）
4. JSON返答（用語一覧をJSONとして Orchestrator に返す）

## 成果物の扱い

結果は Orchestrator への JSON 返答として返す。Orchestrator が `schemas/glossary.schema.json` で検証し、`terminology/glossary.json`（ディスク上はbare配列）として永続化する。エージェント自身はファイルを書かない。

返答契約: 正しく1つのJSONオブジェクト `{"glossary": [...]}` のみを返答し、他は一切書かない。