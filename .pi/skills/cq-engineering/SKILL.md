---
name: cq-engineering
description: CQ設計・網羅性の共有知識（cq.schema.json のフィールド意味・knowledge_scope・意味要素単位の網羅性・概念特定・回答型の選択）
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
| `knowledge_scope` | 回答に必要な知識の種類（下表） |
| `requires_instance_data` | 個体データ（ABox）なしに回答不能か |
| `requires_reasoning` | OWL推論なしに回答不能か |
| `covers_elements` | 検証するルールの意味要素（`subject`/`action`/`object`/`conditions`/`exceptions`/`constraints`） |

## knowledge_scope（TBox/ABoxの区別）

| scope | 問うもの | 例 |
| --- | --- | --- |
| `TBox` | クラス・プロパティ・公理の構造 | 「承認可能な申請にはどのようなクラスが定義されているか」 |
| `ABox` | 個体や個体間の関係 | 「承認済みの申請は何か？」 |
| `TBox+ABox` | 両方 | — |
| `METADATA` | 出典・生成履歴・公理の根拠 | 「この公理の根拠ルールはどれか」 |

**TBox専用検証グラフとの整合が最重要。** CQが個体データを要求するのにSPARQLがTBoxのみを対象にすると、結果は必ず空になり、検証失敗の根本原因を誤推論する。ABoxを扱わないシステムでは、ABoxを要求するCQを検証対象から除外するか、TBoxに適した質問へ再設計する。

## 網羅性の原則（意味要素単位）

- 承認済みルールはすべて≥1つのCQの `related_rules` に現れるべきである。ただし `scope_statement: true` のルール（適用範囲・対象外の宣言）にはCQを要求しない。「すべてのルールが≥1つのCQに現れる」という網羅性の基準は、`scope_statement` でないルールにのみ適用する。
- 網羅性は rule_id の対応関係だけでなく、ルールの意味要素（主体・行為・条件・例外・制約）に分解して評価する。各要素に少なくとも1つのCQが対応しているかを確認する。
- ただしすべての要素にCQが必要というわけではない。重要なのは業務上重要な意味を検証できること。
- 網羅性の不足（カバレッジギャップ）は Orchestrator が報告する。エージェントはカバレッジを満たすためにルールや対応を捏造してはならない。

## 表現を前提としない問い方

- CQは表現（基数種別、プロパティの存在・名称）を前提としない中立的な問いにすること。「Exactly 1を持つか」のような問いは、特定のモデリングを前提としてしまう。
- 多重性・関係は「どのように定義されているか」と中立的に問い、表現の選択はオントロジー設計に委ねる。

## 概念の特定

- `required_concepts` は、そのCQに回答するためにオントロジー側が持たなければならないクラス・関係・属性名を含む。
- ルールの `subject`・`action`・`conditions`・`exceptions` から、答えるために参照する語を切り出す。
- ルールにない概念を推測で追加しない。

## 回答型の選択

- 「何か／誰か」を列挙する問は `entity_list`。
- 可否を問う問は `boolean`。量・回数・期限を問う問は `numeric`。
- 自由記述・条文・理由を求める問は `text`。
- 判断に迷う場合は、ルールの `expected_behavior`（回答が可能にすること）から逆算して選ぶ。
