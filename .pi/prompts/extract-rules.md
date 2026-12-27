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
5. 分類（`classification`）:
   - `CONFIRMED` — 原文から明確に読み取れる事項
   - `AMBIGUOUS` — 複数の解釈が成立する事項
   - `INFERRED` — 原文に明記されていないが設計上必要な推論
6. 構造化曖昧性（`ambiguities`）: 曖昧点ごとに `{ambiguity_id, question, interpretations, impact, required_for_design, resolution}` を記録する。
   - `impact` は誤解釈が後工程（オントロジー設計）へ与える影響（`low` / `medium` / `high`）
   - `required_for_design` はクラス・プロパティ・制約の設計を左右するか
   - `resolution` は常に `null`（裁定は人間のレビューゲートで行う。エージェントが勝手に解決しない）
7. 範囲宣言の扱い: 適用範囲の宣言と対象外の宣言には `scope_statement: true` を付けて記録する（通常の業務ルールとしてモデリング対象にしない）。`BR-NNN`・根拠原文・分類は通常どおり付与し、承認ゲートで確認できるようにする

## 未規定の原則（重要）

原文に明記されていない制約（人数・多重性・同一人物の可否など）を補完してはいけない。
「適切に」「必要に応じ」などの表現も解釈を補完せず原文のまま記録する。
判断が要る事項は `ambiguities` として残す。下流では「未規定＝制約を付与しない」選択肢がとられる。

## 成果物の扱い

結果は Orchestrator への JSON 返答として返す。Orchestrator が `schemas/rule.schema.json` で検証し、`rules/rules.json` として永続化する。エージェント自身はファイルを書かない。
