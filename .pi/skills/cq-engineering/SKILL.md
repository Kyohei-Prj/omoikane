---
name: cq-engineering
description: CQ設計・網羅性の共有知識（cq.schema.json のフィールド意味・網羅性の原則・概念特定・回答型の選択）
---

# cq-engineering

## CQ構造（`schemas/cq.schema.json` のフィールド意味）

| フィールド | 意味 |
| --- | --- |
| `cq_id` | `CQ-NNN` 形式の一意ID |
| `question` | ルールの承認・運用で答えなければならない要求の問い |
| `related_rules` | 対応する承認済み業務ルールの `BR-NNN` 参照（必ず1つ以上） |
| `expected_answer_type` | 期待する回答の型（例: `entity_list`・`boolean`・`numeric`・`text`） |
| `required_concepts` | 回答に必要な概念・関係の配列 |
| `expected_behavior` | 回答が得られた後に可能になること（1文表現） |

## 網羅性の原則

- 承認済みルールはすべて≥1つのCQの `related_rules` に現れるべきである。
- 網羅性の不足（カバレッジギャップ）は Orchestrator が報告する。エージェントはカバレッジを満たすためにルールや対応を捏造してはならない。

## 概念の特定

- `required_concepts` は、そのCQに回答するためにオントロジー側が持たなければならないクラス・関係・属性名を含む。
- ルールの `subject`・`action`・`conditions`・`exceptions` から、答えるために参照する語を切り出す。
- ルールにない概念を推測で追加しない。

## 回答型の選択

- 「何か／誰か」を列挙する問は `entity_list`。
- 可否を問う問は `boolean`。量・回数・期限を問う問は `numeric`。
- 自由記述・条文・理由を求める問は `text`。
- 判断に迷う場合は、ルールの `expected_behavior`（回答が可能にすること）から逆算して選ぶ。