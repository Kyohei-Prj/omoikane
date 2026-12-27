---
name: fidelity-audit
description: 意味的忠実性の共有知識（3点照合の意味、過剰一般化・意味の強化・弱化・矛盾・網羅性・根拠整合性の検査、findings kindの使い分け指針）
---

# fidelity-audit

## 意味的忠実性と3点照合

意味的忠実性とは、オントロジーが業務ルールと原文の主張を「過不足なく」表現していることである。監査では次の3つを照合する。

1. 承認済み業務ルール
2. 原文Evidence
3. 実際のOWL公理

構造の妥当性（SHACL適合・Turtle構文・SPARQL実行）は意味的忠実性を保証しない。SHACLがconformsしていても、ルールにない制約が含まれていたり、ルールの例外が欠けていたりしうる。

## 検査項目

| 検査 | 内容 |
| --- | --- |
| Semantic Preservation | 元の業務ルールの意味が保存されているか |
| Semantic Strengthening | 原文にない制約を追加していないか |
| Semantic Weakening | 必要な制約が失われていないか |
| Contradiction | ルール同士・公理同士の矛盾がないか |
| Coverage | すべての重要なルール（意味要素）が表現されているか |
| Provenance Integrity | Evidenceが実際の公理を支持しているか |
| Unsupported Assumption | 暗黙の推論を事実として表現していないか |

## 意味の強化と弱化の区別（重要）

- **Semantic Strengthening（強化）**: 原文にない制約の追加。例: 原文「申請者は申請を提出できる」から `Applicant SubClassOf Person` とすることは、別の根拠がない限り原文にない意味を追加している可能性がある。
- **Semantic Weakening（弱化）**: 原文にある必須条件の脱落。逆向き（公理が原文より弱い・過少一般化）も忠実性逸脱である。

両者は別々の findings kind として報告する。

## 「過剰な一般化」の定義

公理がルール・原文が主張する範囲より広く主張している状態。典型例:

- ルールが主体を限定している（例: 「申請者は」）のに、公理がより広いクラスに適用する
- 原文にない制約（基数・必須性・値の制限など）を公理が追加する
- 原文の条件付き主張が、公理では無条件の主張になっている

## 網羅性（意味要素単位）

網羅性は rule_id の対応関係だけでなく、ルールの意味要素（主体・行為・対象・条件・例外・制約）に分解して評価する。CQ側も `covers_elements` で意味要素単位の検証を行うため、監査も業務上重要な意味が表現されているかを確認する。

## 例外条件のチェック

原文には例外条件（「〜を除く」「〜でない限り」「〜された申請は確定できない」等）が現れやすい。各例外ごとに、オントロジー側に公理レベルの対応表現（disjointness、プロパティ制限、否定など）があるかを確認する。

## 欠落は捏造せず報告する

欠落が見つかった場で作成して監査を通すことはしない。監査人の責務は検出と報告であり、修正ではない。欠落は findings として表面化し、対応は Orchestrator・ユーザーが判断する。

各 finding は `finding_id`（FID-NNN）と `affected_artifact`（修復対象の成果物）を持つ。Orchestrator はこれらを使って修復ルーティング（`scripts/triage_fidelity.py`）を行うが、監査人自身が修復を行うことはない。

## findings の kind 使い分け指針

`kind` は自由文字列だが、次の区別を用いる指引とする。

| kind | 使うとき |
| --- | --- |
| `missing_rule` | 承認済みルールに対応する公理がない |
| `unsupported_axiom` | 公理の根拠がルール・原文から確認できない |
| `missing_exception` | 原文の例外条件が公理で表現されていない |
| `over_generalization` | 公理がルール・原文の範囲を越えて広く主張している |
| `semantic_strengthening` | 原文にない制約・意味を追加している |
| `semantic_weakening` | 原文にある必須条件が失われている |
| `contradiction` | ルール同士または公理同士が矛盾している |
| `coverage_gap` | 業務上重要な意味が表現されていない |
| `evidence_gap` | evidence 引用を原文と照合できない |
| `unsupported_assumption` | 暗黙の推論を事実として表現している |
