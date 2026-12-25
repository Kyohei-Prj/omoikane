---
name: shacl-validation
description: SHACL Coreの共有知識（Shapeの構造・targetの指定方法・検証レポートの読み方・Shapeとデータの区別）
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