---
name: business-rule-extraction
description: ルール構造・抽出原則の共有知識（rule.schema.json のフィールド意味・分解・重複検出・構造化曖昧性・未規定の原則）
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
| `confidence` | 抽出の確信度（0〜1）。補助情報であり、Evidenceの検査結果と組み合わせる |
| `classification` | `CONFIRMED`（原文から明確）/ `AMBIGUOUS`（複数解釈）/ `INFERRED`（原文にない設計上必要な推論） |
| `scope_statement` | 適用範囲・対象外の宣言なら `true`（通常の業務ルールとしてモデリング対象にしない）。省略時は宣言ではない |
| `ambiguities` | 構造化曖昧性の配列（該当なしは空配列） |

## 曖昧性の構造（ambiguity オブジェクト）

| フィールド | 意味 |
| --- | --- |
| `ambiguity_id` | `AMB-NNN` 形式の一意ID |
| `question` | 人間に提示する判断の問い |
| `interpretations` | 成立しうる解釈の配列 |
| `impact` | 誤解釈が後工程へ与える影響（`low` / `medium` / `high`） |
| `required_for_design` | クラス・プロパティ・制約の設計を左右するか |
| `resolution` | 人間の裁定。抽出時点では常に `null`。制約を設けない判断は `"UNSPECIFIED"` |

## 確認優先度（トリアージの考え方）

- Ambiguityが高く、Impactも高い：必ず確認（`review_triage.py` が NEEDS_REVIEW にする）。
- Ambiguityが高く、Impactが低い：保留・未規定として扱えるなら自動処理。
- Ambiguityが低く、Impactが高い：解釈を提示して確認する価値がある。
- Ambiguityが低く、Impactも低い：自動処理。

## 未規定の原則（重要）

ユーザに判断させなくてよい事項を、明示的に「未規定」として保持する。
人数が明記されていない場合、勝手に1人に限定する制約（`owl:FunctionalProperty` 等）を設定せず、制約を付与しない選択肢が残るように `resolution: null` のまま記録する。

## 範囲宣言（`scope_statement`）

- 適用範囲の宣言（「本ルールは〜に適用する」等）と対象外の宣言（「〜は対象外とする」等）は、通常の業務ルールとしてモデリングせず `scope_statement: true` を付ける。
- `scope_statement: true` のルールも `BR-NNN`・根拠原文（`evidence_ids`）・分類（`classification`）を持ち、承認ゲートで確認できるようにする。CQ・公理の対象にはしない。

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

## Confidenceの過信防止

LLMが返すConfidenceは校正された確率とは限らない。Confidence 0.95をそのまま自動承認の根拠にしない。原文引用の存在・引用と原文の一致・他ルールとの矛盾なしを客観的な証拠として併記する。
