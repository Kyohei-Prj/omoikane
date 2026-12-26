---
name: axiom-provenance
description: 公理根拠の共有知識（OWL 2 Axiom Annotationの仕組み、PROV-O連携、4種のevidence、AX-NNNNとTTL注釈の対応、expression中間表現、トレーサビリティ完全性）
---

# axiom-provenance

## 最優先の技術要件

各公理の `axiom_id`（AX-NNNN）は、TTL 中の OWL 2 Axiom Annotation と確実に対応していなければならない。台帳にある公理にTTL注釈が欠けることも、台帳にない注釈がTTLにあることも failure である。

## OWL 2 Axiom Annotationの仕組み

公理の意味を変えずに、`owl:Axiom` 型のリソースで公理を注釈する。

```turtle
ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;      # 公理のsubject
    owl:annotatedProperty rdf:type ;        # 公理のpredicate
    owl:annotatedTarget owl:Class ;         # 公理のobject
    ex:axiomId "AX-0001" ;                  # 台帳のaxiom_id（ハイフン入り）
    ex:derivedFromRule ex:BR001 .           # 導出元ルール
```

- `owl:annotatedSource` / `owl:annotatedProperty` / `owl:annotatedTarget` は公理の3要素を映す。
- `ex:axiomId` のリテラルは台帳の `axiom_id` と完全一致させる（リソース名 `ex:AX0001` とはハイブンの有無が異なる点に注意）。
- 匿名ノードを含む複雑な公理は3要素表現では対応できないため、`expression`（後述）で意味を保存する。

## 複雑な公理の中間表現（expression）

EquivalentClasses・DisjointClasses・SubClassOf の複雑な Class Expression・PropertyChain・Cardinality 制約など、subject/predicate/object の3要素に押し込めると意味が失われる公理は、OWL 2 構文レベルの中間表現を `expression` に持たせる。

```json
{
  "axiom_id": "AX-0010",
  "axiom_type": "SubClassOf",
  "expression": {
    "sub_class": { "type": "NamedClass", "iri": "ex:Manager" },
    "super_class": { "type": "ObjectSomeValuesFrom", "property": "ex:approves", "filler": "ex:Application" }
  },
  "derived_from": ["BR-001"],
  "evidence": []
}
```

- `expression` は任意フィールド。3要素で正確に表現できる公理では使わない。
- TTL 注釈は従来どおり注釈対象の三重項（annotatedSource/Property/Target）で付ける。
- `check_provenance.py` は AX-ID の対応、TTL 注釈の annotatedSource/Property/Target と assertion の subject/predicate/object の意味的同一性（三重項で表現可能な公理）、evidence の実在性を検査する。expression を持つ公理の対応は台帳と TTL 注釈の AX-ID 一致で担保する。

## PROV-Oとの連携

- 各 evidence オブジェクトについて `prov:wasDerivedFrom` を付け、公理の出典追跡ができるようにする。

## evidenceの4種（設計 §10①）

| kind | 使用タイミング |
| --- | --- |
| `BUSINESS_EVIDENCE` | 公理が業務ルールに基づく（backingルールの `evidence_id` を再利用し `statement` を引用する） |
| `ONTOLOGY_DESIGN` | 公理が設計上の判断である（階層の選び方・命名など） |
| `EXTERNAL_REFERENCE` | 公理が外部標準・語彙に基づく |
| `UNSUPPORTED` | 根拠を特定できない → 公理は必ず削除せず明示的にマークする |

`UNSUPPORTED` は「根拠がないから削除する」ではなく「根拠が特定できないことを明示する」ためのkindである。
`BUSINESS_EVIDENCE` の `evidence_id` はルールの `evidence_ids` に実在しなければならない（`check_provenance.py` が検査する）。

## Provenance Traceability（対応関係の完全性）

根拠の連鎖は次のグラフとして管理する。CQは必ずしも公理の直接的な根拠ではない点に注意（業務上の要求とオントロジー設計上の根拠は区別する）。

```plaintext
原文 Evidence (EV-NNN)
  → 業務ルール (BR-NNN)
    → Competency Question (CQ-NNN)   [設計上の根拠・任意]
    → OWL Axiom (AX-NNNN)
      → SPARQL Query (SQ-NNN)
```

- `derived_from` に置けるのはルールID・CQ ID・用語の厳密な表記のみ（`check_provenance.py` が検査）。
- 監査（Fidelity Auditor）は Evidence が実際の公理を支持しているか（Provenance Integrity）を確認する。
