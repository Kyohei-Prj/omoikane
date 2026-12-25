---
name: axiom-provenance
description: 公理根拠の共有知識（OWL 2 Axiom Annotationの仕組み、PROV-O連携、4種のevidence、AX-NNNNとTTL注釈の対応）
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
- 匿名ノードを含む複雑な公理は3要素表現では対応できないため、可能な限り3要素で表現可能な粒度の公理に留める。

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