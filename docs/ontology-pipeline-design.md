# pi実装設計：業務ルールから根拠追跡可能なOWLオントロジーを生成するシステム

本設計では、**OWL 2 + Turtle、SHACLによる検証、JSON/PDF/Word等の入力対応、公理（Axiom）単位の根拠追跡**を採用する。

ユーザー確認は業務ルール確定時の1回に限定する。オントロジー設計以降は自動処理とし、最終報告で問題点を明示する。

## 1. 採用する設計方針

| 設計項目 | 採用方式 |
| --- | --- |
| オントロジー | OWL 2 DL / RDF Turtle |
| 入力 | テキスト・PDF・DOCX等 |
| 中間データ | JSON |
| 根拠追跡 | Axiom単位 |
| Provenance | PROV-O + 独自Assertion |
| 検証 | SHACL + SPARQL |
| ユーザー確認 | 業務ルール確定時のみ |
| 自動修正 | 最大5回 |
| 最終監査 | Fidelity Audit |

### 処理フローの確定版

```plaintext
[入力受付]
     |
     v
[文書解析・正規化]
     |
     v
[業務ルール抽出]
     |
     v
[ユーザー確認・承認]  <-- 唯一のHuman Gate
     |
     v
[ CQ生成 ]
     |
     v
[用語定義]
     |
     v
[OWLオントロジー設計]
     |
     v
[OWL/Turtle生成 + Axiom Provenance]
     |
     v
[SPARQL生成]
     |
     v
[SHACL + SPARQL検証]
     |
     +---- 失敗 ---> [原因分析・修正]
     |                    |
     |                 最大5回
     |                    |
     +<-------------------+
     |
     v
[Fidelity Audit]
     |
     v
[最終報告・成果物出力]
```

SHACLはRDFグラフの構造・制約検証を担当させ、SPARQLはCQへの回答可能性の検証を担当させる。SHACLだけでOWLの論理的整合性や意味的妥当性を証明する設計はしない。

## 2. pi固有の実装方式

この環境の pi（`@earendil-works/pi-coding-agent` v1.11.0）には **pi-subagents v0.91.0** がインストール済みであり、Subagentの実行環境としてこれを利用する。**自前の TypeScript Extension Runtime は不要**である。

| 機能 | piでの実装 |
| --- | --- |
| 共通ルール | `AGENTS.md` |
| 専門知識 | `.pi/skills/` |
| 工程別指示 | `.pi/prompts/` |
| Subagent定義 | `.pi/agents/*.md`（pi-subagentsのプロジェクトエージェント検出パス） |
| Subagent起動・管理 | pi-subagents（`subagent` ツール / `subagent_workflow` / バックグラウンド実行） |
| 決定論的処理 | Pythonスクリプト |
| 工程管理 | Orchestrator（Main pi Agent）+ `manifest.json` 状態ファイル |

注意: プロジェクトの `.pi/` 設定（skills・prompts・agents）は **project trust 付与後に**読み込まれる。

### Subagentの実装方式

**Main Agent（Orchestrator）+ pi-subagents子セッション** で構成する。

- **Main Agent（Orchestrator）**: ワークフロー制御、ユーザー確認（Human Gate）、成果物統合。pi-subagentsのツールにより子エージェントへ委譲する。
- **Subagent**: pi-subagents が起動するfocused child Piセッション。各Subagentは独立したコンテキスト（デフォルト fresh）で処理し、決められたJSON形式で結果を返す。前景（`async: false`）またはバックグラウンド（独立 runner プロセス）で実行できる。
- **Shared Workspace**: JSON / Turtle / SPARQL / Validation Results（`workspace/runs/{run_id}/` 配下）。

この方式の利点は、pi-subagents の既存機能でそのまま満たされる。

| 利点 | pi-subagents での提供手段 |
| --- | --- |
| 専門エージェントごとに指示を分離できる | `.pi/agents/*.md`（frontmatter + system prompt、`tools:` によるツール制限） |
| Main Agentのコンテキストを肥大化させにくい | 子セッションは独立コンテキスト（デフォルト fresh） |
| 同じ工程を再実行しやすい | `subagent_resume` / ワークフローの停止・再開・reuse |
| Subagentの出力をJSON Schemaで検証できる | `schemas/` の契約 + Orchestratorによる検証 |
| 将来、モデルを工程ごとに変更できる | `agentOverrides.<name>.model`（設定でエージェント単位にモデル指定） |

基本的には逐次実行する。業務ルールからCQ、用語、オントロジーへと依存関係があるためであり、並列化するのは独立した検査や複数文書の分析に限定する。

## 3. 実装するディレクトリ構成

```plaintext
ontology-pipeline/            <- 本リポジトリのルート
│
├── AGENTS.md
├── README.md
├── pyproject.toml
├── .gitignore
│
├── .pi/
│   ├── agents/
│   │   ├── rule-analyst.md
│   │   ├── cq-designer.md
│   │   ├── ontology-engineer.md
│   │   ├── query-engineer.md
│   │   ├── validation-analyst.md
│   │   └── fidelity-auditor.md
│   │
│   ├── prompts/
│   │   ├── ontology.md
│   │   ├── extract-rules.md
│   │   ├── generate-cq.md
│   │   ├── define-terms.md
│   │   ├── design-ontology.md
│   │   ├── generate-sparql.md
│   │   ├── analyze-errors.md
│   │   ├── audit-fidelity.md
│   │   └── generate-report.md
│   │
│   └── skills/
│       ├── document-ingestion/
│       │   └── SKILL.md
│       ├── business-rule-extraction/
│       │   └── SKILL.md
│       ├── cq-engineering/
│       │   └── SKILL.md
│       ├── terminology-engineering/
│       │   └── SKILL.md
│       ├── owl-engineering/
│       │   └── SKILL.md
│       ├── axiom-provenance/
│       │   └── SKILL.md
│       ├── sparql-engineering/
│       │   └── SKILL.md
│       ├── shacl-validation/
│       │   └── SKILL.md
│       └── fidelity-audit/
│           └── SKILL.md
│
├── schemas/
│   ├── document.schema.json
│   ├── rule.schema.json
│   ├── cq.schema.json
│   ├── glossary.schema.json
│   ├── axiom.schema.json
│   ├── validation.schema.json
│   └── fidelity.schema.json
│
├── ontology/
│   ├── base.ttl
│   ├── provenance.ttl
│   └── shapes.ttl
│
├── scripts/
│   ├── ingest/
│   │   ├── extract_pdf.py
│   │   ├── extract_docx.py
│   │   └── normalize_text.py
│   │
│   ├── rdf/
│   │   ├── parse_turtle.py
│   │   ├── validate_owl.py
│   │   ├── validate_shacl.py
│   │   └── execute_sparql.py
│   │
│   └── reporting/
│       └── generate_report.py
│
├── workspace/
│   └── runs/
│       └── {run_id}/
│           ├── manifest.json
│           ├── input/
│           ├── normalized/
│           ├── rules/
│           ├── cqs/
│           ├── terminology/
│           ├── ontology/
│           ├── sparql/
│           ├── validation/
│           ├── fidelity/
│           ├── logs/
│           └── report/
│
└── tests/
    ├── fixtures/
    ├── test_schemas.py
    ├── test_provenance.py
    ├── test_shacl.py
    └── test_pipeline.py
```

### ディレクトリ設計上のルール

1. `.pi/` 以下はpiが認識するリソース（agents・prompts・skills）。Subagent定義は標準のプロジェクト検出パス `.pi/agents/**/*.md` に置く。
2. `schemas/` はSubagent間の契約。
3. `scripts/` はLLMに判断させない決定論的処理。
4. `workspace/runs/` は実行ごとに独立させる。**Git管理外**（`.gitignore`）。
5. `ontology/` は共通語彙や標準的なテンプレートを管理する。

実行ごとの成果物は `ontology/` に直接書き込まず、必ず `workspace/runs/{run_id}/` に保存する。

### Git管理対象外（.gitignore）

- `.aidd/WORK.md`、`.aidd/archive/` — AIDDワークフローの一時状態
- `workspace/runs/` — 実行ごとの成果物
- `.serena/` — ツール状態

TypeScriptの成果物（Extension等）はこの設計に存在しないため、`package.json` は置かない。Python環境は `pyproject.toml` + `uv` で管理する。将来サブエージェント設定等が必要になれば `.pi/settings.json` を追加する。

### S-001（基盤スライス）での補足

- `scripts/state/` — 13状態パイプラインの状態遷移モジュール（`state_machine.py`・`manifest.py`）。`manifest.json` の生成・読込・書込を担い、読込時は `schemas/manifest.schema.json` で検証する。
- `tests/test_state_machine.py` — 状態遷移のマトリステスト。
- `schemas/manifest.schema.json` — 8番目のスキーマ。§5.2の `manifest.json` 例が契約の基準例となる。
- 公理の根拠（evidence）は `{evidence_id, kind, citation, position?}` のオブジェクト形式で表現する。`kind` は §10① の4種（`BUSINESS_EVIDENCE`・`ONTOLOGY_DESIGN`・`EXTERNAL_REFERENCE`・`UNSUPPORTED`）のいずれかとする。§4.1の例の `"evidence": ["EV-001"]` は説明用のID列挙であり、スキーマ契約はオブジェクト形式である。
- `.gitignore` に `.venv/`・`__pycache__/`・`.pytest_cache/` を追加する（uv・Python・pytestの成果物）。

## 4. 公理単位の根拠追跡仕様

単にクラスと業務ルールを紐付けるのではなく、OWLの公理ごとに一意のIDを与え、生成されたOWL公理と確実に対応付ける。ここを最優先の技術要件とする。

### 4.1 公理の管理モデル

例えば、以下の公理を生成したとする。

```turtle
ex:Applicant a owl:Class .

ex:approves a owl:ObjectProperty ;
    rdfs:domain ex:Approver ;
    rdfs:range ex:Application .
```

これらを個別のAssertionとして管理する。

```json
{
  "axiom_id": "AX-0001",
  "axiom_type": "Declaration",
  "subject": "ex:Applicant",
  "predicate": "rdf:type",
  "object": "owl:Class",
  "derived_from": [
    "BR-001"
  ],
  "evidence": [
    "EV-001"
  ],
  "generation": {
    "agent": "ontology-engineer",
    "run_id": "RUN-001"
  }
}
```

`AX-0001`は単なる説明用IDではなく、生成されたOWL公理と確実に対応していなければならない。

### 4.2 OWL 2 Axiom Annotationを採用

Assertionリソース方式に加えて、OWL 2の標準的なAxiom Annotationを利用する。

```turtle
@prefix ex:   <https://example.org/ontology/> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix prov: <http://www.w3.org/ns/prov#> .

ex:Applicant a owl:Class .

ex:AX0001 a owl:Axiom ;
    owl:annotatedSource ex:Applicant ;
    owl:annotatedProperty rdf:type ;
    owl:annotatedTarget owl:Class ;
    ex:axiomId "AX-0001" ;
    ex:derivedFromRule ex:BR001 ;
    prov:wasDerivedFrom ex:EV001 .
```

この構造なら、OWL公理の意味を変えずに根拠情報を付与できる。

注意点として、OWLのAxiom Annotationは通常のRDFトリプルへの注釈とは異なる。また、匿名ノードを含む複雑な公理では、単純なsubject/predicate/objectの3要素だけでは対応できない。そのため実装時は、OWL 2の構文的な公理表現とシリアライズされたRDF表現との対応を管理する必要がある。

採用する仕様は次のとおり。

- **OWL 2 Axiom Annotation**: 公理への注釈
- **PROV-O**: 生成過程・出典の追跡
- **Assertion JSON**: 機械処理用の公理台帳
- **Evidence JSON**: 原文引用・位置情報
- **RDF/Turtle**: 最終成果物

これらを一体として管理する。

## 5. パイプラインの状態管理

工程を単なる順番ではなく状態遷移として管理する。Orchestrator（Main pi Agent）が状態遷移を管理し、`manifest.json` に永続化する。決定論的な工程列は将来 `subagent_workflow` スクリプトとして符号化できるが、初期実装では不要である。

### 5.1 状態定義

| State | 処理 | 成功時の次状態 |
| --- | --- | --- |
| `INGESTING` | 入力受付・文書解析 | `EXTRACTING_RULES` |
| `EXTRACTING_RULES` | ルール抽出 | `AWAITING_APPROVAL` |
| `AWAITING_APPROVAL` | ユーザー確認 | `GENERATING_CQ` |
| `GENERATING_CQ` | CQ作成 | `DEFINING_TERMS` |
| `DEFINING_TERMS` | 用語定義 | `DESIGNING_ONTOLOGY` |
| `DESIGNING_ONTOLOGY` | OWL設計・生成 | `GENERATING_SPARQL` |
| `GENERATING_SPARQL` | SPARQL作成 | `VALIDATING` |
| `VALIDATING` | SHACL・SPARQL実行 | `AUDITING_FIDELITY` または `REPAIRING` |
| `REPAIRING` | 失敗分析・修正 | `VALIDATING` |
| `AUDITING_FIDELITY` | 忠実性監査 | `COMPLETED` |
| `COMPLETED` | 最終成果物確定 | 終了 |
| `FAILED` | 回復不能な失敗 | 終了 |
| `NEEDS_REVIEW` | 修正上限の使い切りまたは監査失敗による人間レビューへのエスカレーション | 終了 |

`AWAITING_APPROVAL` だけは、ユーザーから承認または修正指示が届くまで次に進まない。pi-subagentsの `contact_supervisor`（子→親の質問・判断要求）が、このHuman Gateの実現手段となる。

状態遷移は13状態で機械的に管理する（`scripts/state/`）。振る舞いは次のとおり。`AWAITING_APPROVAL` には `approve` イベントのみ進行を許可し、**進行イベント（`stage_complete` 等の工程進行）は** `GateBlockedError` で拒否して状態を変えない。修正回数の attempts は0始まりとし、修正のたびに1増やす。attempts が5に達した後の検証失敗（6回目の失敗）では `REPAIRING` ではなく `NEEDS_REVIEW` に入る。監査失敗は自動修正ループを経由せず `NEEDS_REVIEW` に入る（監査所見を添える）。`FAILED` に入る経路は回復不能な失敗の明示的な報告のみであり、終端状態（`COMPLETED`・`FAILED`・`NEEDS_REVIEW`）からはいかなる遷移も許可しない。

### 5.2 実行状態ファイル

`manifest.json` の例：

```json
{
  "run_id": "RUN-20261225-001",
  "pipeline_version": "0.1.0",
  "status": "VALIDATING",
  "current_stage": "shacl_validation",
  "approval": {
    "status": "approved",
    "approved_at": "2026-12-25T10:00:00Z"
  },
  "retry": {
    "max_attempts": 5,
    "attempts": 2
  },
  "artifacts": {
    "rules": "rules/rules.json",
    "cqs": "cqs/cqs.json",
    "glossary": "terminology/glossary.json",
    "ontology": "ontology/ontology.ttl"
  },
  "last_error": null
}
```

このファイルを使うことで、途中でpiを終了しても次回の起動時に未完了の工程から再開できるようにする。

### 5.3 修正回数の厳密な定義

最大5回は次のように定義する。

- 初回生成・検証は0回目。
- 失敗原因を分析して成果物を修正した場合に1回加算。
- 修正後に再検証。
- 「上限5回」は検証修正ループに適用する。5回目の修正後も失敗なら `NEEDS_REVIEW` に入る（`FAILED` は回復不能な失敗を明示的に報告した場合のみ）。
- 忠実性監査で失敗した場合も `NEEDS_REVIEW` に入り、監査所見（findings）を添える。監査の自動修正ループはv1では持たず、将来の拡張とする。

この区別により、初回実行を修正1回目と数えてしまう問題を防ぐ。

## 6. Subagentの詳細仕様

6つのSubagentは `.pi/agents/*.md` として定義する（frontmatterで `name`・`description`・`tools` を宣言し、system promptとして役割を記述する）。実際の実装に必要な入出力契約は次のとおり。

### Agent 1：Rule Analyst（`.pi/agents/rule-analyst.md`）

入力文書分析。

**役割**

- 業務ルール抽出
- 条件・例外・主体・対象・結果の分解
- 原文引用箇所の特定
- 重複ルールの検出
- 曖昧性の指摘

入力：

```plaintext
document_id
normalized_text
source_metadata
```

出力：

```json
{
  "rules": [
    {
      "rule_id": "BR-001",
      "statement": "承認後に申請を確定できる",
      "subject": "申請者",
      "action": "申請を確定する",
      "conditions": [
        "承認者による承認済み"
      ],
      "exceptions": [],
      "evidence_ids": ["EV-001"],
      "confidence": 0.95,
      "ambiguities": []
    }
  ]
}
```

重要なルール：

- 原文にない条件を補完しない。
- 曖昧な記述は曖昧なまま報告する。
- 1つの業務ルールに複数の意味が含まれる場合は分割する。
- 各ルールに必ずEvidence IDを付与する。

### Agent 2：CQ Designer（`.pi/agents/cq-designer.md`）

要求分析。

**役割**

- 業務ルールからCQを作成
- CQの網羅性確認
- CQとルールの対応付け
- 回答に必要な概念・関係の特定

出力例：

```json
{
  "cqs": [
    {
      "cq_id": "CQ-001",
      "question": "承認済みの申請は何か？",
      "related_rules": ["BR-001"],
      "expected_answer_type": "entity_list",
      "required_concepts": [
        "Applicant",
        "Approver",
        "Application"
      ],
      "expected_behavior": "承認済み申請を取得する"
    }
  ]
}
```

CQには必ず対応する業務ルールを持たせる。

### Agent 3：Ontology Engineer（`.pi/agents/ontology-engineer.md`）

OWL設計。

**役割**

- クラス設計
- ObjectProperty設計
- DatatypeProperty設計
- ドメイン・レンジ設計
- クラス階層設計
- OWL 2公理生成
- Axiom IDとEvidenceの紐付け

特に重要なルール：

1. クラスと個体を混同しない。
2. ObjectPropertyとDatatypePropertyを区別する。
3. ドメイン・レンジを根拠なく追加しない。
4. OWLの制約を業務ルールに存在する意味以上に強めない。
5. 生成したすべての公理に根拠情報を付与する。
6. 根拠のない公理は `unsupported` として明示する。

### Agent 4：Query Engineer（`.pi/agents/query-engineer.md`）

SPARQL設計。

**役割**

- CQごとのSPARQL生成
- PREFIX管理
- 問いとクエリの対応付け
- 期待する回答形式の定義

```json
{
  "query_id": "SQ-001",
  "cq_id": "CQ-001",
  "file": "CQ-001.rq",
  "expected_result_type": "SELECT",
  "expected_columns": ["application"],
  "validation": {
    "syntax": "pending",
    "execution": "pending"
  }
}
```

SPARQL生成時には、対象グラフ、推論の有無、データの前提を明示する。特に、OWLの意味論上導ける関係と実際のRDFグラフに明示的に記述された関係を混同しないようにする。

### Agent 5：Validation Analyst（`.pi/agents/validation-analyst.md`）

検証・エラー分析。

**役割**

- SHACL違反の解釈
- SPARQL実行結果の評価
- CQの未充足原因分析
- 修正方針の提案

検証そのものはPythonスクリプトに任せる。このAgentは検証結果を解釈して修正内容を提案するだけである。

### Agent 6：Fidelity Auditor（`.pi/agents/fidelity-auditor.md`）

独立監査。

**役割**

- OWL公理と業務ルールの意味的対応確認
- 根拠のない公理の検出
- ルールの欠落確認
- 例外条件の欠落確認
- 意味の過剰な一般化の検出

監査はOntology Engineerとは独立したコンテキストで行う。特に生成時に使用した説明だけを信頼せず、以下の3つを照合させる。

1. 承認済み業務ルール
2. 原文Evidence
3. 実際のOWL公理

## 7. SkillとPromptの責務分担

同じ内容をSkillとPromptに二重記述しない。例えば `owl-engineering` SkillにはOWL 2の設計原則や禁止事項を記述し、`design-ontology.md` Promptには今回のルール・CQ・用語を受け取ってどのファイルを生成するかを記述する。

| Skill | 共有する知識 | 利用するAgent |
| --- | --- | --- |
| document-ingestion | 文書正規化・位置情報管理 | Rule Analyst |
| business-rule-extraction | ルール構造・抽出原則 | Rule Analyst |
| cq-engineering | CQ設計・網羅性 | CQ Designer |
| terminology-engineering | 概念定義・同義語 | Ontology Engineer |
| owl-engineering | OWL 2 DL・RDF設計 | Ontology Engineer |
| axiom-provenance | 公理注釈・PROV-O | Ontology Engineer、Auditor |
| sparql-engineering | SPARQL 1.1 | Query Engineer |
| shacl-validation | SHACL Core | Validation Analyst |
| fidelity-audit | 意味的忠実性 | Fidelity Auditor |

9つのSkillを最初からすべて詳細化するより、まずはOWL設計・根拠管理・SHACL検証を固めるのがよい。

## 8. 技術スタック

PythonをRDF処理の中心にし、piをオーケストレーションに使う構成とする。

| 用途 | 採用 |
| --- | --- |
| pi Agent | `@earendil-works/pi-coding-agent`（v1.11.0） |
| Subagent実行環境 | pi-subagents（v0.91.0、インストール済み拡張） |
| PDF解析 | pypdf（BSD-3-Clause。AGPL-3.0 の PyMuPDF はライセンス上の理由で不採用） |
| DOCX解析 | python-docx |
| OCR | 非ゴール（Tesseract。将来の拡張として再検討） |
| RDF操作 | RDFLib |
| SHACL検証 | pySHACL |
| SPARQL | RDFLib SPARQL |
| JSON検証 | jsonschema |
| テスト | pytest |

**Owlready2は初期スタックに含めない。** Owlready2はJava（JRE）必須であり、初期フェーズ（Phase 1–3）ではOWL 2 DLの整合性検査を必要としないためである。Turtle構文・SHACL制約・SPARQLはRDFLib + pySHACL（純Python）で検証する。論理的整合性の保証が必要になった場合に限り、ELKやHermiTなどのOWL ReasonerをJava CLIとして呼び出す拡張ポイントを設ける。

参考仕様：

- [pi-mono](https://github.com/badlogic/pi-mono)
- [RDFLib](https://github.com/RDFLib/rdflib)
- [pySHACL](https://github.com/RDFLib/pySHACL)
- [OWL 2 Specification](https://www.w3.org/TR/owl2-syntax/)
- [SHACL Specification](https://www.w3.org/TR/shacl/)
- [PROV-O Specification](https://www.w3.org/TR/prov-o/)

### 検証処理の分担

| 検証項目 | 実行方法 |
| --- | --- |
| Turtle構文 | RDFLib |
| OWL公理の形式 | RDFLibによる構文検証（Phase 1–3）。OWL 2 DL整合性は将来Reasonerで拡張 |
| SHACL制約 | pySHACL |
| SPARQL構文 | RDFLib |
| SPARQL実行 | RDFLib |
| CQ充足性 | 期待結果との比較 |
| 公理の根拠存在 | PythonによるAssertion照合 |
| 意味的忠実性 | Fidelity Auditor |

注意点として、RDFLibでTurtleが解析できることはOWL 2 DLとして妥当であることを意味しない。また、SHACL検証はOWLの論理的一貫性を保証しない。将来的に論理的整合性も保証したくなった場合は、HermiTなどのOWL Reasonerを追加する拡張ポイントを設ける。

## 9. 実装の進め方

一度にすべてを作らず、以下の4段階で構築する。

1. **Phase 1：基盤構築**

   最初に実装：
   - ディレクトリ構成
   - AGENTS.md（既存。必要に応じて追記）
   - JSON Schema（`schemas/`）
   - `manifest.json` 仕様
   - pi-subagents統合（`.pi/agents/` 定義、起動とJSON返却の確認）
   - Python環境（`pyproject.toml` + uv）

   完了条件：piからSubagentを起動でき、JSON成果物を受け取れる。

2. **Phase 2：知識生成**

   - Rule Analyst
   - ユーザー承認ゲート
   - CQ Designer
   - 用語定義
   - Ontology Engineer
   - Axiom Provenance

   完了条件：業務ルールから根拠付きOWL/Turtleを生成できる。

3. **Phase 3：検証・修正**

   - Query Engineer
   - RDFLib
   - pySHACL
   - SPARQL実行
   - 修正ループ（最大5回）
   - Fidelity Auditor

   完了条件：失敗を検出し、最大5回まで修正できる。

4. **Phase 4：統合・報告**

   - 文書入力対応（PDF・DOCX）
   - 中断・再開
   - ログ管理
   - 根拠対応表
   - 最終レポート

   完了条件：一連の処理を1コマンドで実行できる。

## 10. 実装における特に重要な設計判断

3つの設計原則を明確にする。

**① 根拠がない公理を生成しても、削除せず検出できること**

業務ルールから直接導けない公理が必要になる場合もある。例えばOWLの技術的な構造上必要な公理や、外部オントロジーから導入する公理である。この場合は根拠の種類を区別する。

- `BUSINESS_EVIDENCE`：業務ルールに基づく
- `ONTOLOGY_DESIGN`：設計上の判断
- `EXTERNAL_REFERENCE`：外部標準・語彙に基づく
- `UNSUPPORTED`：根拠を特定できない

これによって設計上の判断と業務上の事実を混同しなくなる。

**② 修正時に過去の根拠情報を失わないこと**

修正前のTTLを上書きするのではなく、各試行の成果物を保存する。

```plaintext
validation/
├── iteration-00/
├── iteration-01/
├── iteration-02/
└── final/
```

公理IDも、意味が変わらない限り維持し、意味が変わった場合は新しいバージョンとして記録する。

**③ 忠実性監査を生成エージェントから独立させること**

Ontology Engineerが生成した公理を、同じコンテキストのまま自己評価させない。監査では承認済みルールと原文を基準にし、生成エージェントの説明を証拠として扱わない。

## 改訂履歴

### 2026-12-25（初版 + 承認済み修正の反映）

対話で確定した初版設計書をリポジトリに記録するにあたり、以下の修正を承認・反映した。

1. **§2・§3・§5・§9: 自前 TypeScript Extension Runtime を削除** — この環境には pi-subagents v0.91.0 がインストール済みであり、Subagentの起動・管理（`subagent` ツール、`subagent_workflow`、バックグラウンド実行、`contact_supervisor`）をそのまま利用する。Subagent定義は `.pi/agents/*.md`、工程管理は Orchestrator + `manifest.json` に変更。TypeScriptの成果物が無くなったため `package.json`・`.pi/extensions/` は置かない。`.pi/settings.json` は将来必要になれば追加する。
2. **§3: Subagent定義の配置を `agents/` から `.pi/agents/` に変更** — 標準Piのプロジェクトエージェント検出パス（`.pi/agents/**/*.md`）に合わせる。
3. **§8: Owlready2を初期スタックから除外** — Java（JRE）必須であり、Phase 1–3ではOWL 2 DL整合性検査を必要としない。論理的整合性の検査は将来 ELK/HermiT をJava CLIとして統合する拡張ポイントとして残す。piパッケージ名を `@mariozechner/pi-coding-agent` から実物の `@earendil-works/pi-coding-agent`（v1.11.0）に修正。
4. **§3: `.gitignore` 対象を明記** — `.aidd/WORK.md`、`.aidd/archive/`、`workspace/runs/`、`.serena/` はGit管理外とする。
5. **表記整頓** — 書き出し時の装飾（ファビコン画像リンク、追跡パラメータ）を削除し、見出しをMarkdown形式に正規化した。内容の変更は上記4点のみ。

### 2026-12-25（S-001基盤スライス：承認済みエンベロープの反映）

実装の承認済みエンベロープ（2026-12-25）にもとづき、S-001基盤スライスで以下を確定・反映した。

1. **Q1（オプションA）: 状態遷移機械を13状態にする** — §5.1の12状態に終端状態 `NEEDS_REVIEW` を追加した。承認ゲート（`AWAITING_APPROVAL` には `approve` のみ進行を許可）、attempts の0始まりカウント（5回の修正を許容し、6回目の検証失敗で `NEEDS_REVIEW` に入る）、監査失敗は `NEEDS_REVIEW` に入り自動監査修正ループは持たない——を §5.1・§5.3 に反映。
2. **Q2: PDF抽出を pypdf（BSD-3-Clause）にする** — AGPL-3.0 の PyMuPDF はライセンス上の理由で不採用（§8）。
3. **Q3: OCR（Tesseract）は本イニシアチブの非ゴール** — 将来の拡張として位置づける（§8）。
4. **依存関係は段階的に追加する** — S-001 では `jsonschema` と `pytest` のみを導入する。RDFLib・pySHACL・pypdf・python-docx 等は対応するスライスで追加する。
5. **本改訂（S-001）の内容** — §5.1に `NEEDS_REVIEW` 行と状態遷移の振る舞い、§5.3の修正上限の厳密化（上限5回は検証修正ループへの適用・監査失敗の扱い）、§8のPDF・OCR方針、§3の基盤構成の補足（`scripts/state/`・`tests/test_state_machine.py`・`schemas/manifest.schema.json`・公理根拠のオブジェクト形式・`.gitignore` 追加項目）。

### 2026-12-25（S-003a：ゲート文言の明確化）

§5.1の承認ゲート記述を「`approve` のみ進行を許可し、進行イベント（`stage_complete` 等の工程進行）は `GateBlockedError` で拒否して状態を変えない」に明確化した。`fail_unrecoverable()` は承認ゲートからも正当な遷移であるため、「その他のイベント」の文言は不正確だった。
