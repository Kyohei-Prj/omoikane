---
name: owl-engineering
description: OWL 2設計の共有知識（OWL 2 DL・RDF Turtle設計原則、プロパティ設計、ドメイン・レンジ規律、階層設計、prefix hygiene、禁止事項）
---

# owl-engineering

## クラスと個体

- オントロジーがモデル化するものはクラス（概念の集合）であり、個々の事物ではない。
- glossary の用語はクラス候補になる（例: 「申請書」）。特定の1つの申請書は個体である。

## ObjectProperty と DatatypeProperty

- ObjectProperty は個体と個体を結ぶ（例: 承認者が申請書を承認する）。
- DatatypeProperty は個体とリテラル（文字列・数値・日付）を結ぶ。
- リテラル値で表現できる関係を ObjectProperty で表現しない。

## ドメイン・レンジの規律

- domain/range はプロパティの意味を制限するconstraintであり、業務ルールまたはCQに根拠がある場合のみ追加する。
- 制約はルールに存在する意味以上に強めない。過剰な制約はオントロジーの意味を狭める。

## 階層設計

- `subClassOf` は「〜の一種である」関係を表す。部分関係（part-of）やインスタンス関係に流用しない。
- 必要最小限の深さにとどめる。2階層で足りるなら2階層に抑える。

## Prefix hygiene

- TTLの先頭で使用 prefix をすべて宣言する（`ex:` / `owl:` / `rdf:` / `rdfs:` / `prov:` など）。
- 文書全体で prefixed name を一様に使い、URIを直接混ぜない。

## 禁止事項

- クラスと個体の混同（特定個体をクラスとしてモデル化する）。
- ルールに根拠のない disjointness・基数制約の追加。
- CQへの回答に不要なプロパティの「念のため」の追加。