# 工程: CQ生成（GENERATING_CQS）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。

- `rules` — 承認済み業務ルールの配列（`AWAITING_APPROVAL` ゲート通過済み）

## 手順

1. CQ候補の特定（各ルールから要求分析の質問を生成）
2. 網羅性チェック（各 `BR-NNN` が≥1つのCQの `related_rules` に現れるか確認）
3. 概念・関係の特定（回答に必要な概念と関係を `required_concepts` に記録）
4. JSON返答（CQ一覧をJSONとして Orchestrator に返す）

## 成果物の扱い

結果は Orchestrator への JSON 返答として返す。Orchestrator が `schemas/cq.schema.json` で検証し、`cqs/cqs.json` として永続化する。エージェント自身はファイルを書かない。