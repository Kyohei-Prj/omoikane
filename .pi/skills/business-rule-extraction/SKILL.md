---
name: business-rule-extraction
description: ルール構造・抽出原則の共有知識（rule.schema.json のフィールド意味・分解・重複検出・曖昧性フラグ）
---

# business-rule-extraction

## ルール構造（`schemas/rule.schema.json` のフィールド意味）

| フィールド | 意味 |
| --- | --- |
| `rule_id` | `BR-NNN` 形式の一意ID |
| `statement` | ルール全体の1文表現 |
| `subject` | ルールの主体（誰が/何が） |
| `action` | 主体が行う行為・なされる状態 |
| `conditions` | 成立条件の配列（該当なしは空配列） |
| `exceptions` | 例外の配列（該当なしは空配列） |
| `evidence_ids` | 根拠原文の `EV-NNN` 参照（必ず1つ以上） |
| `confidence` | 抽出の確信度（0〜1） |
| `ambiguities` | 曖昧点の記述配列（該当なしは空配列） |

## 分解の原則

- 1ルール = 1つの規範的意味。`statement` に複合した意味が混ざっていないか確認する。
- `subject` と `action` を文全体から切り出し、条件は `conditions` に、例外は `exceptions` に分離する。
- 否定形・可能形・義務形は異なるルールとして扱ってよい。

## 重複検出

- `subject`・`action`・`conditions` が実質同じルールは重複候補。
- 重複と疑われる場合は統合せず、両方を残したまま `ambiguities` に重複の疑いを記述する（判断は Orchestrator/人間の承認ゲートに委ねる）。

## 曖昧性フラグ

- 「適切に」「必要に応じ」など主観的判断を要する表現は、解釈を補完せず `ambiguities` に原文表現のまま記録する。
- 主語・目的語が省略され文脈依存でしか解釈できない場合も `ambiguities` に記録する。