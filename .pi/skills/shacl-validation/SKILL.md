---
name: shacl-validation
description: SHACL Coreの共有知識（Shapeの構造・targetの指定方法・検証レポートの読み方・Shapeとデータの区別・SHACLとOWL整合性の違い）
---

# shacl-validation

## SHACL Coreのconstruct

- `sh:NodeShape` はフォーカスノードに対する制約の集まりである。
- targetの指定方法:
  - `sh:targetClass <C>` — クラス `<C>` に `rdf:type` で所属する全ノードがフォーカスノードになる。
  - `sh:targetSubjectsOf <P>` — プレディケイト `<P>` を持つ全ノードがフォーカスノードになる。
- 各 `sh:property` ブロックは `sh:path`（対象プロパティ）と制約（`sh:minCount`、`sh:hasValue` 等）の組である。
- SHACL Coreはこれらのconstructのみを使う。高度な機能（rules、ノード表現、SPARQL制約）はCoreではない。

## 検証レポートの読み方

- レポート全体は `sh:conforms`（真偽）で全体判定が得られる。
- 違反は `sh:ValidationResult` 個別のレコードで、主に見る項目:
  - `sh:focusNode` — 違反を起こしたノード。
  - `sh:resultPath` — 違反したプロパティ（パス）。
  - `sh:sourceConstraint` / `sh:sourceShape` — 違反した制約・Shape。
  - `sh:resultMessage` — 人間向けの問題説明。
- 1つのノードに複数違反が重なることがある。 FocusNode単位にまとめて解釈する。

## Shapeとデータの区別

- Shapeは制約を記述したメタデータであり、検証対象のデータグラフには含めない。
- データグラフ側の `rdf:type` 宣言（例: `ex:axiomId a owl:AnnotationProperty`）はShapeのtarget選択に影響しない。
- Shapeが適合（conforms）しても、オントロジーの論理的一貫性や業務意味の妥当性は保証されない。

## SHACL適合 ≠ OWL 論理整合性（重要）

RDF構文検証・SHACL検証・OWL Reasoning は別物である。

```turtle
ex:Person owl:disjointWith ex:Organization .
ex:alice a ex:Person, ex:Organization .
```

このグラフは RDF として問題なく読め、Shape がなければ SHACL 検証も通る。しかし OWL の意味論では矛盾する。この種の矛盾を検出するには Reasoner（HermiT / ELK など）が必要であり、当面のパイプラインでは未導入（設計書 §8 の拡張ポイント）。

したがって最終成果物の報告では、以下を区別して報告する:

- RDF構文妥当（parse_turtle）
- SHACL適合（validate_shacl）
- OWL整合性（**未検査** — Reasoner 未導入）
- CQ検証成功（execute_sparql）
- Fidelity Audit成功（audit-fidelity）

## 統一検証レポート形式

各検証器は `validation.schema.json` の results エントリ形式（`validation_id` / `validator` / `target_id` / `status` / `failure_type` / `details`）で結果を出力し、`scripts/reporting/collect_validation.py` が統合した Validation Report を生成する。この統合は Python で実装されており、LLM に任せない。
