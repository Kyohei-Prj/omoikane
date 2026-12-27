---
name: minimal-repair
description: 修正の最小性・不変条件・回帰検証の共通ポリシー（修正範囲4段階・invariant・差分検査・上流ルールの例外）
---

# minimal-repair

すべての修正サブエージェント（Rule Analyst / CQ Designer / Ontology Engineer / Query Engineer）が共有する最小修復ポリシー。Validation Analyst の診断（`failure.schema.json` の `repair`）を受け取るエージェントは必ず従う。

## Minimal Repair Policy

1. 修正前の成果物を必ず保持する（Orchestrator がスナップショットを持つ。エージェントは上書きしない）。
2. 指定された対象以外は変更しない。
3. 成果物全体の再生成は禁止する。修正パッチ（既存テキストの置換単位）を返す。
4. 最小の変更単位で修正する。
5. 修正対象以外の差分が発生した場合は失敗とする（`scripts/check_repair_diff.py` が検査する）。
6. 依存成果物に変更が必要な場合は、その理由と影響範囲を報告する（擅自に変更しない）。
7. 修正後に必ず回帰検証を実施する（`repair.regression_tests` に従う）。
8. 修正によって別の検証が失敗した場合、追加修正として原因を再分析する。同じ修正の再試行はしない。

## 修正範囲（scope）4段階

| Scope | 修正範囲 | 例 |
| --- | --- | --- |
| `LOCAL` | 1つの記述・式 | SPARQLのFILTER |
| `ENTITY` | 1つの成果物内の特定要素 | 1つのOWL公理 |
| `ARTIFACT` | 1つの成果物 | CQ一覧、Turtle全体 |
| `DEPENDENCY_CHAIN` | 依存する複数成果物 | ルール変更に伴うCQ・OWL・SPARQL |

原則として最小のscopeを選択する。診断に `DEPENDENCY_CHAIN` が指定されている場合のみ、依存成果物またぎを許可される。

## 不変条件（invariant）の例

- SPARQL修正なら: 対象CQのIDを維持する／他のCQとの対応関係を維持する／他のSPARQLファイルを変更しない／オントロジーを変更しない／Assertionsを変更しない／SELECT変数と結果形式を維持する。
- OWL公理の修正なら: 変更対象以外の公理IDを維持する／変更対象以外の公理の意味を維持する／変更対象のEvidenceを維持するか変更理由を明示する／`derived_from` の対応を維持する／Axiom AnnotationとAssertion JSONの整合性を維持する。

## 上流ルールの例外（重要）

根本原因が上流のルール（`RULE_ISSUE` / `SOURCE_ISSUE`）にある場合、下流の成果物（CQ・公理・SPARQL）だけを局所修正してはいけない。
「最小変更」と「正しい修正」は両立する: 依存をたどって `DEPENDENCY_CHAIN` として修正するのが正しい修正である。

## 公理IDの扱い

- 同一公理の表記修正なら AX-ID を維持する。
- 意味的に異なる公理になった場合は、新しいAX-IDを発行して変更履歴を残す（旧IDを流用しない）。 Orchestrator が差分検査で対象外IDの消失を報告する。

## 公理・オントロジー修復の返答契約

- 公理（ontology/axiom）修復の返答はパッチJSONのみとする。`{"upsert_axioms": [<完全な公理オブジェクト>], "remove_axiom_ids": [<AX-NNNN>], "ttl": "<置換用Turtle全文（任意）>"}`。
- `upsert_axioms` は追加・置換する公理、`remove_axiom_ids` は削除する公理ID。TTLを変更しない場合は `ttl` キー自体を省く（`ttl` がある場合のみ全文置換として適用される）。
- Orchestrator が `scripts/apply_repair.py` で台帳へマージする（置換は位置維持、新規IDは末尾追加）。台帳全体を返答すること、および `ttl` キーなしにTTL全文を返すことはこの契約違反である。
- 小さな成果物（SPARQLクエリ・CQ・用語・ルール）の修復は従来どおり通常の成果物形式で返す。
