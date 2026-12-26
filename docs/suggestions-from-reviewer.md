# **オントロジー生成エージェント「omoikane」設計レビュー**

`omoikane` のソースコード一式を対象にレビューします。

レビューでは、次の2つの観点を分けて評価します。

1. **オントロジー工学の観点**：知識表現としての正しさ、OWL 2の意味論、概念モデリング、Competency Questions（CQ）、根拠追跡、検証可能性。
2. **エージェント型AIアプリケーションの観点**：エージェント分割、オーケストレーション、コンテキスト管理、人間による承認、自己修復、再現性、信頼性。

単にTurtleファイルを生成できるかではなく、入力テキストから生成されたオントロジーが、**意味的に正しく、根拠を説明でき、変更に耐え、継続的に改善できるか**を評価の中心に置きます。

## **1. 総合評価**

まず、設計思想については高く評価できます。

この実装は、一般的な「LLMに文書を渡してOWL/Turtleを書かせる」というアプローチから一歩進んでいます。

特に重要なのは、次の設計判断です。

- 業務ルールの抽出とオントロジー設計を分離している。
- CQを介して要求とオントロジーを接続している。
- OWL公理単位でEvidenceと生成根拠を追跡しようとしている。
- RDF処理や検証をLLMではなくPythonに担当させている。
- 生成エージェントとは独立したFidelity Auditorを設けている。
- 根本原因に応じた修正担当の振り分けと、パッチベースの修復を採用している。
- 不確実性のある事項を人間に確認するHuman-in-the-Loopを組み込んでいる。

これは、オントロジー生成という知識工学の問題を、エージェント型AIのワークフローとして適切に構造化しようとしている設計です。

ただし、重要な改善余地もあります。

| 評価領域       | 評価    | コメント                            |
| ---------- | ----- | ------------------------------- |
| 知識抽出       | 良好    | 業務ルールとEvidenceの分離が明確            |
| 概念モデリング    | 良好    | CQを起点とした設計。ただし概念体系の品質管理は強化余地あり  |
| OWL設計      | 良好    | OWL 2の意味論を意識している                |
| Provenance | 非常に良好 | 公理単位の追跡は重要な差別化要素                |
| 検証         | 良好    | SHACL、SPARQL、構造検証を組み合わせている      |
| 意味的品質保証    | 要強化   | 論理的一貫性とモデル品質の検証が不足              |
| エージェント設計   | 良好    | 専門分化と独立監査が適切                    |
| オーケストレーション | 良好    | 状態管理、原因別ルーティング、再開設計がある          |
| 自律修復       | 良好    | 制約付き修復は適切。ただし変更の意味的妥当性をさらに保証したい |
| 運用・再現性     | 要強化   | モデル・プロンプト・実行環境のバージョン管理など        |

以下、具体的に説明します。

## **2. オントロジー工学の観点からのレビュー**

### **2.1 業務ルールを中間表現にしている点は正しい**

現在のパイプラインは、概ね次の構造です。

**入力文書**

PDF / DOCX / TXT

**Business Rules**

主体・行為・条件・例外・Evidence

**Competency Questions**

オントロジーが回答すべき質問

**Terminology / Glossary**

概念・定義・同義語

**OWL 2 Ontology**

Classes / Properties / Axioms

**SPARQL / SHACL / Fidelity Audit**

この設計の最大の長所は、自然言語からOWLへの直接変換を避けていることです。

オントロジー構築では、原文に登場する名詞を機械的にクラスにするのではなく、まず対象領域に関する知識を整理し、概念間の関係を明確にする必要があります。

Business Rulesを中間表現にすることによって、原文の記述とオントロジーの設計判断を切り分けられます。

また、CQを用いることで、オントロジーが何を表現すべきなのかを明示しています。

これはNeOn MethodologyやOntology Development 101などのオントロジー開発方法論とも整合する方向性です。

**ただし、現状は業務ルール中心のオントロジー生成であり、ドメインオントロジー全体の構築方法論としてはまだ不十分です。**

### **2.2 CQの設計をさらに強化すべき**

現行のCQ設計は、業務ルールから質問を生成し、その質問に必要な概念を抽出するものです。

これはよい設計ですが、CQにはもう一つ重要な役割があります。

それは、オントロジーの意味的な構造を検証することです。

例えば、次の業務ルールを考えます。

> 承認者は申請を承認する。承認された申請は確定できる。

この場合、CQは単に次のようなものだけでは不十分です。

- 承認者とは何か？
- 申請とは何か？
- 承認者が承認するものは何か？

さらに、次のような構造的な質問が必要です。

- 承認行為はどのような関係としてモデル化されるか？
- 承認と申請確定はどのような関係にあるか？
- 承認済みという状態は、申請の状態として表現するのか、承認イベントとして表現するのか？
- 承認者と申請者は同一人物になり得るか？
- 申請が複数の承認者によって承認される場合を表現できるか？

ここには重要なモデリング判断があります。

例えば、承認を単純なObjectPropertyとして表現するのか、承認イベントを独立したクラスとして表現するのかという問題です。

後者の場合は、承認日時、承認者、承認対象、承認結果などを表現できます。

このような設計判断は、単なる用語抽出からは得られません。

**改善提案：CQを2種類に分けることを推奨します。**

| CQの種類         | 目的                |
| ------------- | ----------------- |
| Domain CQ     | 業務上必要な情報を取得できるか   |
| Structural CQ | 概念・関係・制約のモデル化が適切か |

既存の `knowledge_scope` は維持しながら、CQに `cq_category` を追加するとよいでしょう。

これによって、オントロジーの構造そのものを検証対象にできます。

### **2.3 TBoxとABoxの区別は重要であり、正しい方向**

`cq.schema.json` に追加された以下の設計は評価できます。

- `knowledge_scope`
- `requires_instance_data`
- `requires_reasoning`

特にTBoxとABoxの区別は、オントロジー生成システムでは非常に重要です。

**TBox：Terminological Box**

概念体系・スキーマ

```turtle
ex:Applicant a owl:Class .
ex:Application a owl:Class .

ex:submits a owl:ObjectProperty ;
    rdfs:domain ex:Applicant ;
    rdfs:range ex:Application .
```

**ABox：Assertional Box**

個体・具体的な事実

```turtle
ex:Alice a ex:Applicant .
ex:Application001 a ex:Application .

ex:Alice ex:submits
    ex:Application001 .
```

現在の実装ではTBox中心の検証を行い、ABoxを必要とするCQを除外しています。

これは技術的に合理的です。

ただし、将来の拡張を考えると、TBoxとABoxを別々の成果物として管理し、必要に応じて統合して検証できる設計が望ましいです。

例えば次の構成です。

```plaintext
ontology/
    schema.ttl       # TBox
    instances.ttl    # ABox
    provenance.ttl   # Provenance
    shapes.ttl       # SHACL
```

さらに、ABoxの存在を前提としたCQと、TBoxだけで回答できるCQを明確に分離します。

### **2.4 OWLの意味論に関する理解は良好**

`.pi/skills/owl-engineering/SKILL.md` は、今回の実装の中でも特に評価したい部分です。

以下の注意点が明確に記述されています。

- ClassとIndividualの区別
- ObjectPropertyとDatatypePropertyの区別
- domain/rangeの推論的意味
- SubClassOfとpart-ofの混同防止
- 未規定事項への制約追加禁止
- OWLとSHACLの役割分担

特にdomain/rangeについての理解は重要です。

例えば、

```turtle
ex:approves
    rdfs:domain ex:Approver .
```

これは単なる入力制約ではありません。

`ex:approves` を主語とするトリプルが存在すれば、その主語が `ex:Approver` に属するという推論を許します。

したがって、データベースの外部キー制約のような感覚でdomain/rangeを設定してはいけません。

この点をエージェントのSkillとして明示しているのは適切です。

#### **追加で強化したいOWLの知識**

以下の概念をSkillに追加することを推奨します。

| 概念                        | 重要性                                       |
| ------------------------- | ----------------------------------------- |
| Open World Assumption     | 原文にないことを否定として扱わない                         |
| No Unique Name Assumption | 異なるURIが異なる個体とは限らない                        |
| Existential Restrictions  | 存在制約の適切な表現                                |
| Universal Restrictions    | 全称制約の適切な表現                                |
| Property Characteristics  | Functional、InverseFunctional、Transitiveなど |
| Disjointness              | クラス間の排他関係                                 |
| Equivalence               | クラスの同値性                                   |
| OWL 2 DL Profile          | 推論可能性と表現力のバランス                            |

とりわけOpen World Assumptionは重要です。

例えば、文書に「承認されていない申請は確定できない」と書かれていないからといって、承認されていない申請が確定できるとは限りません。

また、承認済みという事実がデータに存在しないからといって、未承認であるとも限りません。

この違いを理解しないままLLMに否定条件を生成させると、意味的に不正確なオントロジーになります。

OWLによる意味表現とSHACLによるデータ検査を分離する現在の設計は維持すべきです。

### **2.5 最も重要な差別化要素はAxiom Provenance**

今回の設計で、私が特に高く評価するのは公理単位の根拠追跡です。

単純に、

```plaintext
Business Rule BR-001
    ↓
Class Applicant
```

という対応関係を持たせるだけでは不十分です。

実際には、1つの業務ルールから複数のOWL公理が生成されます。

また、1つの公理が複数の業務ルールによって支持される場合もあります。

現在の設計では、

- Assertion JSON
- OWL 2 Axiom Annotation
- PROV-O
- Evidence JSON

を組み合わせようとしています。

この方針は適切です。

ただし、実装上は改善すべき点があります。

**① Axiom IDと公理の同一性を明確にする**

OWLの公理はRDFの単純な三重項と一致するとは限りません。

例えば、

```owl
EquivalentClasses(
    :Person
    ObjectIntersectionOf(
        :Human
        :LivingThing
    )
)
```

このような複合公理を単純なsubject/predicate/objectで管理することはできません。

現行の `expression` フィールドを設けた判断は正しいですが、さらにOWL 2構文レベルで正規化した公理表現を定義する必要があります。

推奨する管理情報は以下です。

- `axiom_id`
- `axiom_type`
- `canonical_expression`
- `axiom_hash`
- `derived_from`
- `evidence`
- `generation`

`axiom_hash` は公理の正規化表現から計算します。

これにより、Turtleの表記順序が変わっても同一の公理であるかを判定しやすくなります。

**② Provenanceの検査を強化する**

現行の `check_provenance.py` は、Assertion JSONとTurtleにおけるAX-IDの対応、Evidence IDの存在などを検査しています。

ただし、実際の公理の意味と注釈対象が一致しているかまでは十分に検証していません。

例えば、Assertion JSONでは `Applicant SubClassOf Person` と記録されているのに、Turtleの同じAX-IDが別の公理に付いていても、単純なID照合では検出できない可能性があります。

改善案は、RDFグラフからAxiom Annotationを解析し、Assertion JSONの公理表現と意味的に照合することです。

これは優先度の高い改善項目です。

**③ Evidenceの原文対応を機械的に検証する**

現在のEvidence管理では、引用文と位置情報を保持しています。

さらに以下を管理すると、監査能力が高まります。

```json
{
  "evidence_id": "EV-001",
  "document_id": "DOC-001",
  "quote": "承認者は申請を承認する。",
  "position": {
    "start_offset": 120,
    "end_offset": 135
  },
  "text_hash": "..."
}
```

引用文字列が実際の原文に存在するか、位置情報が一致するかをPythonで検証します。

なお、文書正規化によって原文の位置が変わるため、原文と正規化後テキストのオフセット対応表を維持することが重要です。

## **3. 現行実装で優先的に修正したい問題**

設計思想と実際のPython実装を照合すると、いくつか重要な問題が見つかります。

| 優先度 | 対象            | 指摘                                           |
| --- | ------------- | -------------------------------------------- |
| P0  | SPARQL検証      | `every_result_is_instance_of` の実装に実行時エラーの可能性 |
| P0  | Provenance    | AX-IDの存在確認と実際の公理の同一性確認が不十分                   |
| P1  | Axiom Schema  | 複雑な公理にもsubject/predicate/objectを必須としている      |
| P1  | Repair Diff   | 修復対象の公理以外に対するTurtleの意味的差分検査が不足               |
| P1  | OWL Reasoning | OWL論理的一貫性を検証できない                             |
| P1  | CQ            | CQの期待結果そのものの正当性を独立して確認できない                   |
| P2  | Fidelity      | 監査所見の構造化が不十分                                 |
| P2  | Evidence      | 引用文と原文位置の対応検証が不足                             |

特にP0のSPARQL検証について説明します。

### **3.1 SPARQLの結果検証に実装上の問題**

`scripts/rdf/execute_sparql.py` に以下の処理があります。

```python
def _rows_violate_class(graph, rows, curtie):
    target = _class_uri(graph, curtie)
    return any(
        not graph.contains((term, RDF.type, target))
        for row in rows
        for term in row.objects()
    )
```

RDFLibのSELECT結果における `result.bindings` の各要素は、基本的に変数と値を対応付けた辞書です。

そのため、`row.objects()` は通常の辞書には存在せず、`AttributeError` が発生します。

また、この関数では結果行のすべての列を検査してしまいますが、検査すべきなのは指定された変数です。

修正するなら、次のような考え方です。

```python
def _rows_violate_class(graph, rows, variable, class_uri):
    return any(
        row.get(variable) is not None
        and not graph.contains(
            (row[variable], RDF.type, class_uri)
        )
        for row in rows
    )
```

実際には、SPARQLの結果形式とアサーションのスキーマも合わせて変更する必要があります。

これは単なるコード品質の問題ではなく、検証結果の信頼性に関わる問題です。

### **3.2 Axiom Schemaの構造上の問題**

`schemas/axiom.schema.json` では、現在以下が必須になっています。

```json
"required": [
  "axiom_id",
  "axiom_type",
  "subject",
  "predicate",
  "object",
  "derived_from",
  "evidence",
  "generation"
]
```

しかし、複雑なOWL公理ではsubject/predicate/objectという三要素に直接対応しないものがあります。

すでに `expression` を用意しているので、次のような条件付きスキーマが望ましいです。

- 三重項で表現可能な公理：subject/predicate/objectを必須とする。
- 複合公理：expressionを必須とする。
- 両方を使う場合：両者の整合性を検査する。

JSON Schemaの `oneOf` や `if/then` を使って実装できます。

### **3.3 Repair Diffの保証範囲**

`check_repair_diff.py` は、修復対象外のファイルやAssertion JSONの変更を検出する仕組みを持っています。

これは非常によい設計です。

ただし、AXIOM修復では `ontology.ttl` 全体が変更許可対象となるため、Turtle内の対象外の公理が変更されていないことまでは保証できません。

Assertion JSONの比較だけでなく、Turtleを解析して公理単位で比較する必要があります。

また、`DEPENDENCY_CHAIN` の場合は、現在、対象となる成果物ファミリー内の変更を広く許容しています。

本来は診断結果に含まれる依存対象IDと変更許可対象を照合すべきです。

**修復範囲の最小性を保証する仕組みとして、さらに一段階の精度向上が必要です。**

## **4. エージェント型AIアプリケーションの観点からのレビュー**

### **4.1 専門エージェントの分割は適切**

現在の6エージェント構成です。

| Agent              | 専門領域     | 主な成果物                   |
| ------------------ | -------- | ----------------------- |
| Rule Analyst       | 業務知識抽出   | Business Rules          |
| CQ Designer        | 要求・質問設計  | CQ                      |
| Ontology Engineer  | 概念・OWL設計 | Glossary / Axioms / TTL |
| Query Engineer     | SPARQL   | Queries                 |
| Validation Analyst | 原因分析     | Failure / Repair        |
| Fidelity Auditor   | 独立監査     | Fidelity Report         |

この構成は、専門性と責務の分離という観点で合理的です。

特にOntology Engineerにすべての責務を集約していない点がよいと思います。

ただし、もう一つ重要な考え方があります。

**エージェントは、単に役割で分けるのではなく、判断の責任範囲で分けるべきです。**

例えば、次のような判断があります。

| 判断                | 責任者                    |
| ----------------- | ---------------------- |
| 原文に何が書かれているか      | Rule Analyst           |
| どの質問に答える必要があるか    | CQ Designer            |
| どのような概念体系にするか     | Ontology Engineer      |
| OWLとして正しく表現されているか | Ontology Engineer＋機械検証 |
| 原文の意味を正しく保存したか    | Fidelity Auditor       |
| 不確実な事項をどう解釈するか    | 人間                     |
| 検証失敗をどの工程に戻すか     | Orchestrator           |

特に最後の2つは重要です。

AIエージェントに判断を委ねるべきことと、人間が判断すべきことを分ける必要があります。

現行設計は、この点をかなり意識できています。

### **4.2 独立したFidelity Auditorは必須に近い設計**

これは高く評価します。

LLMが生成したオントロジーを、同じLLMコンテキスト内で自己評価させても、生成時の誤解や思い込みを引き継ぐ可能性があります。

そのため、別コンテキストのAuditorに次の3点を照合させる設計は合理的です。

1. 原文
2. 承認済みBusiness Rules
3. 実際のOWL公理

特に、生成エージェントの説明を監査の根拠として採用しないというルールは重要です。

さらに改善するなら、監査の独立性を3つのレベルで管理します。

| レベル                  | 独立性         |
| -------------------- | ----------- |
| Context Independence | 別の会話コンテキスト  |
| Model Independence   | 可能なら異なるモデル  |
| Method Independence  | 生成とは異なる検査方法 |

現状は主としてContext Independenceを実現しています。

将来的にはModel Independenceも検討する価値があります。

ただし、異なるモデルを使えば自動的に監査品質が上がるわけではありません。最も重要なのは、原文と公理を直接照合する監査手順です。

### **4.3 Orchestratorの状態管理はよくできている**

`state_machine.py` による13状態の管理は、エージェント型アプリケーションとして重要な設計です。

特に評価したいのは次の点です。

- 状態遷移をPythonで決定論的に管理する。
- `AWAITING_APPROVAL` を明示的に設ける。
- `NEEDS_REVIEW` を回復可能なエラーと区別する。
- 同一Failure IDの繰り返しを検出する。
- 修復回数に上限を設ける。
- 各段階の成果物を保存する。

LLMにワークフロー全体の進行を自由に判断させる方式よりも、はるかに信頼性を高められます。

ただし、現状の状態機械は状態遷移を管理するものであり、完全なワークフローエンジンではありません。

実際の工程実行、Subagent起動、非同期処理、成果物保存はOrchestratorの指示に依存しています。

このため、将来は次のような機能を追加するとよいでしょう。

**① 冪等性（Idempotency）**

同じ工程が誤って再実行された場合に、成果物が二重生成されたり、状態が不整合になったりしない仕組みです。

例えば、工程ごとに次を記録します。

```json
{
  "stage": "DESIGNING_ONTOLOGY",
  "input_hash": "...",
  "output_hash": "...",
  "agent_run_id": "...",
  "status": "COMPLETED"
}
```

入力が同じで、同じバージョンの工程が完了している場合には、不要な再実行を避けられます。

**② 工程の実行状態とビジネス状態の分離**

現在の13状態はパイプラインの進行状態を表しています。

これとは別に、各Subagentの実行状態として、

- PENDING
- RUNNING
- SUCCEEDED
- FAILED
- CANCELLED
- TIMED_OUT

などを管理すると、障害からの復旧が容易になります。

**③ タイムアウトとキャンセル**

Subagentが応答しない場合や、長時間実行された場合の停止条件が必要です。

特に複数文書を扱うようになると重要になります。

### **4.4 Root Cause-based Orchestrationは非常に良い改善**

2026-12-26の設計拡張の中でも、私はこの部分を高く評価します。

従来の自己修復型エージェントでは、

```plaintext
Validation Error
    ↓
Ontology Engineer
    ↓
Ontology再生成
    ↓
再検証
```

という単純なループになりがちです。

しかし、この方式では原因に応じて修正担当を変えています。

**Root Cause-based Repair**

**Validation Failure**

**Validation Analyst**

Failure Classification / Root Cause Analysis

**RULE_ISSUE**

Rule Analyst

**CQ_ISSUE**

CQ Designer

**ONTOLOGY_ISSUE**

Ontology Engineer

**SPARQL_ISSUE**

Query Engineer

**Minimal Patch + Invariant Check**

**Regression Validation**

この方式は、自己修復を単純な再生成ではなく、原因分析に基づく制御された修正として扱っています。

エージェント型AIの設計として適切です。

特に重要なのは、根本原因がRULE_ISSUEであれば、OWLだけを修正してはいけないというルールです。

これは成果物間の意味的整合性を守るために必要です。

### **4.5 Human-in-the-Loopの設計も適切**

Review Triageでは、

- CONFIRMED
- AMBIGUOUS
- INFERRED

を区別しています。

また、Confidenceだけで自動承認しない方針も適切です。

LLMのConfidenceは、実際の正しさを保証しないためです。

特に評価したいのは、ユーザーが判断しなかった項目を `UNSPECIFIED` として保持する点です。

これはオントロジー設計で非常に重要です。

例えば、複数の承認者が必要かどうかが文書に書かれていない場合、LLMが勝手に1人と決めてしまうことを防げます。

ただし、Human Gateについては一つ改善を提案します。

現在はReview Triage後の承認が中心ですが、オントロジー生成の段階でも重大な設計判断が発生します。

例えば、

- ある概念をクラスにするか個体にするか
- 承認をイベントとしてモデル化するか
- クラス間の同値性を定義するか
- 既存の外部オントロジーを再利用するか

などです。

すべてをユーザーに確認すると作業負担が増えるため、重大な設計判断のみをレビュー項目として提示する仕組みが望ましいです。

## **5. エージェントアーキテクチャに関する追加提案**

### **5.1 現在の構成にKnowledge Architectを追加すべきか**

結論として、現時点では独立した7番目のエージェントを追加する必要はないと考えます。

ただし、Ontology Engineerの責務には明確な境界が必要です。

現在のOntology Engineerは、

- 用語定義
- クラス設計
- プロパティ設計
- OWL公理生成

を担当しています。

しかし、実際のオントロジー工学では、これらの前に概念体系の設計があります。

例えば、

```plaintext
Business Domain
    ├── Actor
    │     ├── Applicant
    │     └── Approver
    │
    ├── Business Object
    │     └── Application
    │
    └── Business Event
          └── Approval
```

このような上位概念の分類や、概念間の関係の整理です。

現状の構成でもOntology Engineerが担当できますが、プロンプトとSkillで「Conceptual Modeling」という工程を明示することを推奨します。

将来的に大規模なドメインオントロジーを構築する場合には、独立したOntology Architectを検討すればよいでしょう。

### **5.2 外部オントロジーの再利用機能が不足している**

これは今後の重要な拡張ポイントです。

オントロジー工学では、既存の標準語彙や上位オントロジーの再利用が重要です。

例えば、

- PROV-O
- Dublin Core
- FOAF
- schema.org

などです。

現状の設計では `EXTERNAL_REFERENCE` というEvidenceの種類は存在しますが、外部オントロジーを検索・評価・再利用する工程は明確ではありません。

例えば、申請・承認・組織・人物などの概念をモデル化する場合、既存の語彙を再利用できる可能性があります。

提案する工程は次のとおりです。

1. 必要な概念を抽出する。
2. 外部語彙に相当する概念が存在するか調査する。
3. 意味的な一致度を評価する。
4. 再利用・拡張・独自定義のいずれかを選択する。
5. 採用理由と出典をProvenanceに記録する。

ただし、外部語彙との一致は名称の類似だけでは判断できません。定義、適用範囲、意味論を照合する必要があります。

### **5.3 ドメインオントロジーとアプリケーションオントロジーの区別**

現状の仕組みは、入力された業務文書から、その文書に必要な業務オントロジーを作る設計です。

これは有用ですが、生成物が何を目的とするオントロジーなのかを明確にすべきです。

私は以下の3層を推奨します。

**Upper Ontology**

上位概念・一般的な存在論的分類

Entity / Event / Process / Role

**Domain Ontology**

業務領域の共通概念体系

Person / Organization / Application / Approval

**Application Ontology**

特定の業務・システムで必要な詳細

ApprovalRequest / ApprovalStatus / WorkflowRule

現在の生成システムは、主にApplication Ontologyを生成する仕組みとして位置付けると明確になります。

将来、複数の文書や複数の業務システムから共通オントロジーを構築する場合には、この3層構造が大きな意味を持ちます。

### **5.4 Context Engineeringをさらに強化する**

現在はSubagentごとに独立コンテキストを持ち、必要な入力をTask Packetとして渡しています。

これは適切です。

ただし、入力情報を単純にインラインで渡すだけでは、文書数や業務ルール数が増えた際にコンテキストが肥大化します。

そのため、将来は次のような構成を推奨します。

| 情報             | 管理方法               |
| -------------- | ------------------ |
| 原文             | ファイル               |
| Business Rules | JSON成果物            |
| CQ             | JSON成果物            |
| Glossary       | JSON成果物            |
| Axioms         | JSON成果物            |
| Evidence       | 構造化データ             |
| エージェントへの入力     | 必要部分のみのTask Packet |

さらに、各Task Packetに次の情報を付けます。

- Input Artifact IDs
- Input Hashes
- Required Output Schema
- Allowed Modification Scope
- Relevant Evidence
- Upstream Dependencies

これによって、エージェントが参照している知識の範囲とバージョンを明確にできます。

## **6. テスト・運用面のレビュー**

実装には、JSON Schema検証、状態機械テスト、Provenance検査、SHACL検証、修復差分検査など、多数のテストが含まれています。

この点は評価できます。

一方、テストの性質については、もう一段階整理したいところです。

| テスト分類            | 現在の状況  | 追加推奨              |
| ---------------- | ------ | ----------------- |
| Unit Test        | 実装あり   | 主要関数の境界条件         |
| Schema Test      | 実装あり   | 条件付き公理表現          |
| Integration Test | 実装あり   | pi-subagentsとの実接続 |
| RDF Validation   | 実装あり   | OWL Reasoning     |
| Provenance Test  | 実装あり   | 公理意味の一致           |
| Repair Test      | 実装あり   | Turtleの意味的差分      |
| Fidelity Test    | スキーマあり | 意味的な正解データとの比較     |
| Regression Test  | 一部実装   | 実際の業務文書を用いた継続評価   |
| E2E Test         | 要強化    | 入力から最終成果物までの実行    |

特に重要なのは、ゴールデンデータセットです。

例えば、正解となるオントロジーを人間が作成した業務文書を複数用意します。

それを使って、

- ルール抽出の再現率・適合率
- 概念抽出の精度
- プロパティの分類精度
- 公理の過剰生成率
- 公理の欠落率
- Evidenceの対応精度
- Fidelity Auditの検出精度

などを測定します。

Turtleが生成できたというだけでは、オントロジー生成の品質は評価できません。

また、実際のテスト実行も試みましたが、この実行環境には `pyshacl` がインストールされておらず、pytestの全テストを実行できませんでした。そのため、今回の評価はソースコード、設計書、スキーマ、テストコードの静的レビューに基づいています。テスト全体が成功したという意味ではありません。

## **7. 推奨する改善ロードマップ**

すべてを一度に実装する必要はありません。現在のアーキテクチャを維持しながら、品質保証能力を段階的に高めるのがよいと思います。

**Phase 1：信頼性の確立**

最優先

既存実装の技術的な問題を解消する。

- SPARQL結果検証の修正
- Axiom Schemaの改善
- Provenanceの公理意味照合
- Repair Diffの強化
- Evidenceの原文照合
- OWL Reasonerの導入検証

**Phase 2：オントロジー品質の向上**

高優先

オントロジー工学の専門性を強化する。

- Conceptual Modelingの明示
- Domain CQ / Structural CQの分離
- OWL 2の意味論に関するSkill拡充
- TBox / ABoxの独立管理
- 上位概念・ドメイン概念の設計
- 外部オントロジーの再利用

**Phase 3：エージェント実行基盤の強化**

中優先

大規模文書や長時間実行への対応。

- 冪等性
- 工程単位の実行状態管理
- タイムアウト・キャンセル
- Input / Output Hash管理
- Model / Prompt / Skillのバージョン管理
- Subagent実行履歴の統一

**Phase 4：継続的な品質改善**

発展段階

実際の業務利用に向けた評価基盤。

- ゴールデンデータセット
- オントロジー品質メトリクス
- Fidelity Auditの評価
- 回帰テスト
- 複数モデルの比較評価
- 既存オントロジーとの統合・差分管理

## **8. 私が追加したい重要な設計：Ontology Quality Gate**

今回のレビューで、最も追加を推奨したい機能です。

現在のパイプラインには、次の検証があります。

1. JSON Schema
2. Reference Integrity
3. Turtle Parse
4. SHACL
5. SPARQL
6. Provenance
7. Fidelity Audit

ただし、これらを通過したからといって、良質なオントロジーであるとは限りません。

例えば、以下のようなオントロジーです。

```turtle
ex:Applicant a owl:Class .
ex:Approver a owl:Class .
ex:Application a owl:Class .
ex:Person a owl:Class .

ex:submits a owl:ObjectProperty .
ex:approves a owl:ObjectProperty .
ex:owns a owl:ObjectProperty .
ex:manages a owl:ObjectProperty .
```

構文的には正しいですが、概念の定義や関係の意味は不十分です。

そこで、独立したOntology Quality Gateを設けることを推奨します。

| 品質特性                    | 検査内容                  |
| ----------------------- | --------------------- |
| Conceptual Completeness | 必要な概念が揃っているか          |
| Semantic Consistency    | 概念・関係の意味が矛盾しないか       |
| Taxonomic Quality       | クラス階層が適切か             |
| Relation Quality        | ObjectPropertyの定義が適切か |
| Logical Consistency     | OWLの論理的矛盾がないか         |
| CQ Coverage             | 必要なCQに対応できるか          |
| Provenance Completeness | 公理の根拠を追跡できるか          |
| Reusability             | 他の業務領域でも再利用できるか       |

ここで注意したいのは、品質評価をすべてLLMに任せないことです。

例えば、

- 構文検査：RDFLib
- SHACL：pySHACL
- 論理的一貫性：OWL Reasoner
- CQ充足性：SPARQL
- 意味的忠実性：Fidelity Auditor
- 概念体系の適切性：Ontology Engineer＋独立レビュー

という役割分担が望ましいです。

また、品質指標を単純に合計して合格判定するのではなく、論理的一貫性や根拠の完全性など、必須条件を設けることを推奨します。

## **9. 最終的に目指すアーキテクチャ**

今回の設計を発展させる場合、私は以下の構成を目指します。

## **Ontology Engineering Agent System**

**Input & Knowledge Acquisition**

Document Ingestion / Evidence Extraction

**Domain Knowledge Engineering**

Rule Analyst / CQ Designer / Terminology Engineering

**Conceptual Modeling**

Concepts / Relations / Taxonomy / Reuse

**Ontology Engineering**

OWL 2 / TBox / ABox / Axiom Provenance

**Ontology Quality Assurance**

SHACL / SPARQL / OWL Reasoner / Fidelity Audit

**Controlled Repair & Human Review**

Root Cause / Minimal Patch / Approval

**Ontology Repository**

Versioned OWL / Provenance / Quality Report

**横断的な制御レイヤー：pi Orchestrator**

State Management / Subagents / Context Engineering / Human-in-the-Loop / Observability / Recovery

ポイントは、Ontology EngineeringとAgent Orchestrationを別の責務として設計することです。

piはエージェントの実行と協調を担当し、オントロジー工学上の判断基準はSkill、Prompt、JSON Schema、Pythonの検証プログラムとして管理します。

これによって、将来pi以外のエージェント実行基盤に移行しても、知識工学の中核部分を再利用できます。

## **10. 総括と最も重要な提言**

今回の `omoikane` は、単なるTurtle生成ツールではなく、**業務知識を構造化し、根拠付きのオントロジーに変換し、その品質を検証・修復するエージェントシステム**を目指しています。

この方向性は非常によいと思います。

特に、以下の3つは維持してほしい設計思想です。

1. **Evidence-driven Ontology Engineering**：すべての公理を原文や設計判断に結び付ける。
2. **CQ-driven Ontology Validation**：オントロジーが必要な質問に答えられることを検証する。
3. **Root Cause-based Agent Orchestration**：失敗の原因を特定してから適切なエージェントに修正を委譲する。

一方、今後の発展では、次の3点を最優先にしたいです。

提言 1

**公理の意味的正当性を機械的に追跡できるようにする**

AX-IDの存在確認だけでなく、公理の正規化表現、Evidence、OWL Annotationの意味的な対応を保証する。

提言 2

**概念モデリングを明示的な工程として強化する**

名詞抽出からクラス生成に進むのではなく、概念の分類、関係、イベント、状態、制約を設計する。

提言 3

**Ontology Quality Gateを導入する**

構文的に正しいTurtleと、意味的に正しいオントロジーを明確に区別する。OWL Reasoningと独立した意味的評価を組み込む。

### **最後に：このシステムの本質的な価値**

私がこのプロジェクトで最も重要だと考えるのは、生成されたTurtleファイルそのものではありません。

それは、**自然言語で記述された業務知識から、根拠を保持した機械可読な知識体系を構築するプロセスを、再現可能なエージェントワークフローとして実現しようとしていること**です。

この考え方を徹底すれば、単一文書からのオントロジー生成にとどまらず、複数の業務文書を統合したドメインオントロジーの構築や、既存オントロジーの保守・進化にも発展させられます。

現段階では、エージェントを増やすよりも、既存の6エージェントの判断品質と、成果物間の意味的整合性を高めることを優先するのがよいと考えます。

**私の結論は、アーキテクチャの基本方針は維持し、オントロジーの意味論的品質保証を中心に次の開発段階へ進むべき、というものです。**
