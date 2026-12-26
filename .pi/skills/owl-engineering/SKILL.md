---
name: owl-engineering
description: OWL 2設計の共有知識（OWL 2 DL・RDF Turtle設計原則、プロパティ設計、ドメイン・レンジの推論的意味、OWLとSHACLの役割分担、OWL意味論前提（OWA/UNA）、階層設計、prefix hygiene、禁止事項）
---

# owl-engineering

## クラスと個体

- オントロジーがモデル化するものはクラス（概念の集合）であり、個々の事物ではない。
- glossary の用語はクラス候補になる（例: 「申請書」）。特定の1つの申請書は個体である。

## ObjectProperty と DatatypeProperty

- ObjectProperty は個体と個体を結ぶ（例: 承認者が申請書を承認する）。
- DatatypeProperty は個体とリテラル（文字列・数値・日付）を結ぶ。
- リテラル値で表現できる関係を ObjectProperty で表現しない。

## ドメイン・レンジの規律（重要な意味論）

- **OWL の domain/range はデータベースの外部キー制約とは異なる。** `ex:approves rdfs:domain ex:Approver` と定義すると、`ex:approves` を主語とするリソースは OWL の意味論上 `ex:Approver` に属すると**推論**される。「型を検査して違反を報告する」動作ではない。
- 業務ルールに「承認者は管理者である」と書いてあるからといって、安易に domain を設定してはいけない。
- 「あるプロパティが特定のクラスにしか使われない」という業務上の前提と、OWL で domain を定義することを区別すべき。
- データに対する入力制約・構造制約の検査には SHACL の方が適切な場合がある。
- 役割分担: **OWL は意味的な推論・概念間の関係を表現する。SHACL はデータに対する入力制約・構造制約を表現する。**
- domain/range はプロパティの意味を制限するconstraintであり、業務ルールまたはCQに根拠がある場合のみ追加する。制約はルールに存在する意味以上に強めない。

## OWL 意味論の前提（重要）

- **Open World Assumption（OWA）**: 原文に記述がないことは「成立しない」ではない。「書いていない」ことを根拠に否定・閉包制約を生成しない。逆に、データに事実が存在しないこともその否定を意味しない。
- **一意名仮定は成り立たない（no UNA）**: 異なるURIは異なる個体とは限らない。URIの相違に依存する設計をしない。
- Property characteristics（Functional・InverseFunctional・Transitive・Symmetric）・Disjointness・Equivalence は強い意味的コミットメント。ルールまたはCQに根拠がある場合のみ追加する（「未規定の保持」と同じ原則）。
- 推論の決定可能性を保つため OWL 2 DL 範囲に収める。複雑な Class Expression・基数制約は表現力と決定可能性のトレードオフを意識して使う。

## 未規定の保持

- 原文に明記されない制約（人数・多重性・同一人物可否など）は、勝手に `owl:FunctionalProperty` や基数制約を追加しない。
- 判断が得られていない事項は「未規定＝制約を付与しない」として保持する。これが安全な既定である。

## 複雑な公理の表現

- EquivalentClasses・DisjointClasses・複雑な Class Expression・PropertyChain・Cardinality 制約など、単純な三重項に押し込めると意味が失われる公理は、`axiom_type` と `expression`（OWL 2 構文レベルの中間表現）で表現する（`schemas/axiom.schema.json` 参照）。
- 3要素表現に収まる公理は従来どおり subject/predicate/object を使う。

## 階層設計

- `subClassOf` は「〜の一種である」関係を表す。部分関係（part-of）やインスタンス関係に流用しない。
- 必要最小限の深さにとどめる。2階層で足りるなら2階層に抑える。

## Prefix hygiene

- TTLの先頭で使用 prefix をすべて宣言する（`ex:` / `owl:` / `rdf:` / `rdfs:` / `prov:` など）。
- 文書全体で prefixed name を一様に使い、URIを直接混ぜない。
- `ex:` の base URI はリポジトリの Shape テンプレート（`ontology/shapes.ttl`）と一致させる（`https://example.org/onto#`）。Shape は共通テンプレートであり、オントロジー側の namespace 逸脱は SHACL 検証の全注釈違反として表面化する。

## 禁止事項

- クラスと個体の混同（特定個体をクラスとしてモデル化する）。
- ルールに根拠のない disjointness・基数制約の追加。
- CQへの回答に不要なプロパティの「念のため」の追加。
- domain/range の外部キー制約的な誤用（型検査ではなく推論としての理解）。
