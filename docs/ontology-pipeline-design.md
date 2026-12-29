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
| 忠実性監査 | SPARQL生成の前に実行。通過時にオントロジーを確定（manifest `ontology_freeze`） |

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
[Fidelity Audit]
     |
     +---- 失敗 ---> [原因分析・修正（監査修復・最大2回）]
     |                    |
     +<-------------------+
     |
     v  通過: ontology_freeze（オントロジー意味的確定）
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
[最終報告・成果物出力]
```

オントロジーの意味的確定をクエリ生成の前提にする。SPARQLと期待結果アサーションは確定済みオントロジーに対してのみ生成するため、監査修復がクエリへ波及するカスケードを構造的に排除する。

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

注: 上のツリーは初版計画時の構成である。現在の実構成（新規スキーマ `failure` / `review` / `review-item`、新規スクリプト `review_triage.py` / `check_references.py` / `check_repair_diff.py` / `reporting/collect_validation.py` / `reporting/fingerprint.py`、新規スキル `minimal-repair`・`pipeline-orchestration`）は §11 と改訂履歴を参照。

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
| `DESIGNING_ONTOLOGY` | OWL設計・生成 | `AUDITING_FIDELITY` |
| `AUDITING_FIDELITY` | 忠実性監査 | `GENERATING_SPARQL`（通過時 manifest に `ontology_freeze` を記録） または `REPAIRING` |
| `GENERATING_SPARQL` | SPARQL作成 | `VALIDATING` |
| `VALIDATING` | SHACL・SPARQL実行 | `COMPLETED` または `REPAIRING` |
| `REPAIRING` | 失敗分析・修正 | `context` 次第：validation なら `VALIDATING`、audit / design なら `AUDITING_FIDELITY` |
| `COMPLETED` | 最終成果物確定 | 終了 |
| `FAILED` | 回復不能な失敗 | 終了 |
| `NEEDS_REVIEW` | 修正上限（検証・監査）の使い切りまたは路由不能な findings による人間レビューへのエスカレーション | 終了 |

`AWAITING_APPROVAL` だけは、ユーザーから承認または修正指示が届くまで次に進まない。pi-subagentsの `contact_supervisor`（子→親の質問・判断要求）が、このHuman Gateの実現手段となる。

状態遷移は13状態で機械的に管理する（`scripts/state/`）。振る舞いは次のとおり。`AWAITING_APPROVAL` には `approve` イベントのみ進行を許可し、**進行イベント（`stage_complete` 等の工程進行）は** `GateBlockedError` で拒否して状態を変えない。修正回数の attempts は0始まりとし、修正のたびに1増やす。attempts が5に達した後の検証失敗（6回目の失敗）では `REPAIRING` ではなく `NEEDS_REVIEW` に入る。監査失敗は `triage_fidelity.py` のルーティング経由で `REPAIRING` に入り、修復後は `AUDITING_FIDELITY` へ直接戻る（SPARQL はまだ生成されていないため `VALIDATING` は経由しない。公理変更の構造検証は修復ゲートの parse_turtle / check_provenance / check_repair_diff が担う）。監査修復は上限2回（`retry.audit_attempts`・検証修復とは別予算）で、上限到達または同一 `finding_id` の3回目反復で `NEEDS_REVIEW` に入る（監査所見を添える）。監査通過時は manifest に `ontology_freeze` を記録してオントロジーの意味的確定（FROZEN）とし、SPARQL生成を解禁する。凍結後の検証失敗で公理変更を要する診断は修復せず `NEEDS_REVIEW` へ路由する。`FAILED` に入る経路は回復不能な失敗の明示的な報告のみであり、終端状態（`COMPLETED`・`FAILED`・`NEEDS_REVIEW`）からはいかなる遷移も許可しない。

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
    "attempts": 2,
    "audit_attempts": 0,
    "max_audit_attempts": 2,
    "failures": {},
    "context": null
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
- 忠実性監査で失敗した場合も修復ループに入るが、予算は独立する。`retry.audit_attempts` は上限2回で、修復後は `AUDITING_FIDELITY` へ直接戻って再監査する（SPARQL はまだ生成されていないため `VALIDATING` は経由しない）。上限到達または同一 `finding_id` の3回目反復で `NEEDS_REVIEW` に入り、監査所見（findings）を添える。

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

注: 2026-12-26改訂で、本Agentの入出力契約は「検証失敗の分類→根本原因診断→原因別ルーティング→最小パッチ指示」（`schemas/failure.schema.json`、`.pi/prompts/analyze-errors.md`）に変更した。上の記述は初版仕様であり、§11.2・§11.3 が現行仕様。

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

## 11. 設計レビュー反映による拡張（2026-12-26）

外部設計レビュー（オントロジー生成エージェントの設計レビュー）の指摘を反映した拡張。パイプラインの基本構造（段階分離・専門サブエージェント・CQ検証・決定論的検証・Axiom Provenance）は維持し、診断・判断・修正の制御レイヤーを追加する。

### 11.1 Selective Human Oversight（Review Triage）

ユーザ確認は業務ルール確定時の1回のまま維持するが、確認対象を「ルール全体」から「後工程の設計に影響する不確実性」へ拡張する。

- ルールは `CONFIRMED` / `AMBIGUOUS` / `INFERRED` に分類し、曖昧性は構造化する（`ambiguity_id`・`question`・`interpretations`・`impact`・`required_for_design`・`resolution`。`schemas/rule.schema.json`）。
- `scripts/review_triage.py` が確認項目を選別する（Pythonによるルールベース＋Rule Analystの出力。新規サブエージェントは追加しない）。選別基準: 未解決かつ（`impact: high` または `required_for_design: true`）の曖昧性のみ人間に提示。CONFIRMED ルールは要約提示のみ。
- 確認項目は `review/review.json`（`schemas/review.schema.json` / `review-item.schema.json`）として独立管理し、ユーザー裁定（`resolution` / `resolution_status`）を保存する。裁定しない事項は `"UNSPECIFIED"`（未規定＝制約を付与しない）として明示的に保持する。
- 確認優先度は Ambiguity × Impact で決まる（両方高＝必ず確認／低×低＝自動処理）。Confidence 単独での自動承認はしない（自己評価の過信防止）。

### 11.2 Root Cause-based Orchestration（失敗診断とルーティング）

検証失敗をそのまま修正するのではなく、根本原因を特定してから専門エージェントに委譲する。

- 原因分類（`schemas/failure.schema.json` の `root_cause.category`）: `SOURCE_ISSUE` / `RULE_ISSUE` / `CQ_ISSUE` / `TERMINOLOGY_ISSUE` / `ONTOLOGY_ISSUE` / `SHACL_ISSUE` / `SPARQL_ISSUE` / `VALIDATION_INFRA_ISSUE` ＋ `UNKNOWN` / `MULTIPLE_CAUSES`（無理な分類を許さない）。
- 診断は階層的（Step 1 検証結果の分類 → Step 2 根本原因 → Step 3 修正対象（ID指定）→ Step 4 修正担当 → Step 5 回帰検証）。SPARQL の空結果では CQの妥当性→概念の存在→推論可否→クエリの意味→検証設定の順に確認する。
- 検証結果の種類（`failure_type`）と根本原因（`root_cause.category`）は別軸。SHACL違反は Shape の誤り・ルール抽出の誤解釈の可能性もあり、必ずしもオントロジーの問題ではない。
- 修正担当は原因別にルーティングする（Ontology Engineer への固定委譲は廃止）。詳細は `.pi/skills/pipeline-orchestration/SKILL.md` §5。

### 11.3 Constrained Self-Repair（パッチベース修復）

成果物全体の再生成方式から、対象箇所へのパッチ適用方式へ変更する。

- 修正範囲は4段階（`LOCAL` / `ENTITY` / `ARTIFACT` / `DEPENDENCY_CHAIN`）で、原則最小を選択。共通ポリシーは `.pi/skills/minimal-repair/SKILL.md`。
- 不変条件（`repair.invariants`）を明示する（対象外公理のID・意味・Evidence・`derived_from` の維持、他ファイル不変など）。
- 権威的ゲート: `scripts/check_repair_diff.py` が修復前後の差分を検査する（対象外の成果物・公理が変化していないか）。公理の意味が変わる場合は新しい AX-ID を発行して変更履歴を残す。
- 根本原因が上流のルールにある場合、下流の成果物だけの局所修正を禁止する（`DEPENDENCY_CHAIN` として依存をたどる）。
- 停止条件: 同一 `failure_id` の3回目反復で NEEDS_REVIEW（`retry.failures` で失敗IDごとに加算管理）、改善なし時は診断やり直し、原因不明時は NEEDS_REVIEW。

### 11.4 統一 Validation Report

検証器の出力とエラー分析の入力契約を統一する（これまで SHACL は JSON、SPARQL は stderr だった）。

- 各検証器は共通形式の結果エントリ（`validation_id` / `validator` / `target_id` / `status` / `failure_type` / `details`）を出力する（`--json` または iteration ファイル）。
- `scripts/reporting/collect_validation.py` が Python で統合し `validation/iteration-NN/validation.json`（`schemas/validation.schema.json`）を生成する。統合は LLM に任せない。
- `execute_sparql.py` は期待形式（bindings/boolean）・期待列に加え、`result_assertions`（no_results / min_results / expected_boolean / every_result_is_instance_of）で期待する結果内容を機械的に比較する。

### 11.5 TBox/ABox の区別（CQ の knowledge_scope）

CQが個体データを要求するのに SPARQL が TBox のみを対象にすると、結果は必ず空になり原因分析を誤らせる。パイプラインの前提条件の不整合である。

- CQ に `knowledge_scope`（`TBox` / `ABox` / `TBox+ABox` / `METADATA`）、`requires_instance_data`、`requires_reasoning`、`covers_elements`（意味要素単位の網羅性評価）を追加（`schemas/cq.schema.json`）。
- GENERATING_SPARQL では ABox を要求する CQ を検証対象から除外（`excluded_cqs` として報告・記録）し、必要なら cq-designer に TBox への再設計を依頼する。`check_sparql.py` がこの整合を機械的に検査する。

### 11.6 クロスアーティファクト検証（3段）

1. JSON Schema による構造検証（`validate_artifact.py`）
2. 参照整合性検証（`scripts/check_references.py`: glossary/CQ/queries/review の参照先実在性、`check_provenance.py` の BUSINESS_EVIDENCE とルール evidence_ids の突合）
3. 意味的検証（Fidelity Auditor）

Subagent の出力を直接信用せず、Python による検証を必須とする。

### 11.7 オントロジー品質

- 公理は OWL 2 構文レベルの中間表現（`expression`）を持ち、三重項に押し込めると意味が失われる公理（EquivalentClasses・DisjointClasses・複雑な Class Expression・PropertyChain・Cardinality）でも意味を保存する（`schemas/axiom.schema.json`）。
- domain/range は外部キー制約ではなく意味的推論である（主語が該当クラスに推論される）。入力制約は SHACL が適切な場合があり、両者の役割分担を明確にした（`owl-engineering` スキル）。
- Fidelity Audit に Semantic Strengthening / Semantic Weakening / Contradiction / Coverage / Provenance Integrity / Unsupported Assumption の検査を追加（`fidelity-audit` スキル）。
- **OWL Reasoner（論理整合性検査）は未導入のまま**: RDF構文検証・SHACL検証・OWL Reasoning は別物であり、最終報告では「OWL整合性: 未検査（Reasoner 未導入）」を明示する。Reasoner（HermiT/ELK）の導入は新規依存（Java必須）であるため、ユーザー承認後の拡張ポイントとして残す（§8）。

### 11.8 再現性・監査可能性

- `scripts/reporting/fingerprint.py` が成果物ハッシュと実行環境（モデル・時刻）を `logs/fingerprint.json` に記録する。
- manifest に `observability`（モデル・実行時刻・エージェント実行ID・成果物ハッシュ参照）と `retry.failures`（失敗IDごとの加算）を追加（`schemas/manifest.schema.json`）。

### 11.9 未実施（将来のスプリント）

- SPARQL 期待結果の独立検証データセット、E2E評価データセット、KPI計測（Review Efficiency / Diagnosis Accuracy / Repair Precision 等）、修正失敗パターンの蓄積、Agent/Prompt バージョン管理の自動化。
- OWL Reasoner による論理整合性ゲート（依存承認次第）。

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

### 2026-12-26（設計レビュー反映：診断・修復基盤と Human Review Triage）

外部設計レビューの指摘を §11 として反映した。要点:

1. **Review Triage** — ルールの分類（CONFIRMED/AMBIGUOUS/INFERRED）と構造化曖昧性（impact・required_for_design・resolution）を追加（`rule.schema.json`）。`review_triage.py` と `review.schema.json` / `review-item.schema.json` で確認項目の選別・裁定記録を独立管理。未規定（UNSPECIFIED）の明示的保持。
2. **失敗診断とルーティング** — `failure.schema.json`（原因8分類＋UNKNOWN/MULTIPLE_CAUSES・修正範囲4段階・invariants・regression_tests）を新設。`analyze-errors.md` を診断手順（5 Step）に改訂。修復担当の固定（Ontology Engineer）を廃止し原因別ルーティングに変更。
3. **パッチベース修復** — `.pi/skills/minimal-repair/SKILL.md`（最小修復ポリシー）を新設。`check_repair_diff.py` で対象外差分を検査。同一 failure_id の3回目反復で NEEDS_REVIEW（`retry.failures`）。
4. **統一 Validation Report** — 検証器共通の結果形式（`validation.schema.json` を results 配列に再設計）。`collect_validation.py` で Python 統合。`execute_sparql.py` に期待形式検査と `result_assertions` を追加。
5. **CQ の knowledge_scope** — TBox/ABox/METADATA の区別を追加（`cq.schema.json`）。ABox CQ の検証除外と `check_sparql.py` の機械的整合検査。
6. **公理表現の拡張** — `axiom.schema.json` に `expression`（OWL 2 構文レベル中間表現）と `axiom_type` の列挙を追加。`check_provenance.py` に BUSINESS_EVIDENCE とルール evidence_ids の突合を追加。
7. **クロスアーティファクト検証** — `check_references.py` を新設（参照整合性の第2段ゲート）。
8. **忠実性監査の強化** — Semantic Strengthening/Weakening・Contradiction・Coverage・Provenance Integrity・Unsupported Assumption の検査項目と findings kind を追加。
9. **再現性** — `fingerprint.py`（成果物ハッシュ）と manifest の `observability` 追加。
10. **ドキュメント整合** — `pipeline-orchestration/SKILL.md` の attempts 加算タイミング記述を実装（`repair_complete()` 時）に修正。
11. **未反映（要ユーザー判断）** — OWL Reasoner（HermiT/ELK）導入は新規依存（Java必須）のため見送り。レポートでは「OWL整合性: 未検査」を明示する。

### 2026-12-26（設計レビュー第2弾反映：検証の信頼性修正）

`docs/suggestions-from-reviewer.md` の指摘のうち、実装と照合して確認できた項目を反映した。要点:

1. **SPARQL 結果検証のバグ修正** — `execute_sparql.py` の `every_result_is_instance_of` が rdflib 7 に存在しない `row.objects()` / `Graph.contains` の不存在により必ず AttributeError で落ちていた（非空結果時）。`FrozenBindings`（dict）の値と `in` 演算子で三重項存在を検査するよう修正。回帰テスト2件追加。
2. **Provenance の公理意味照合** — `check_provenance.py` が AX-ID の正規表現照合に留まり、TTL 注釈（annotatedSource/Property/Target）と assertion の subject/predicate/object の一致を検査していなかった問題を修正。三重項で表現可能な公理は rdflib で解析し意味的同一性を検査（`expression` 公理は規約どおり AX-ID 一致のみ）。回帰テスト追加。
3. **Axiom schema の条件付き必須化** — `axiom.schema.json` が `expression` 使用の複合公理でも subject/predicate/object を必須としており、`design-ontology.md` の指示と矛盾していた問題を `if/else` で修正（expression なければ三重項必須）。テスト追加。
4. **OWL 意味論 Skill 拡充** — `owl-engineering` スキルに OWA・no UNA・property characteristics/disjointness/equivalence の強いコミットメント性・OWL 2 DL 範囲の注意を追記。
5. **未反映（要ユーザー判断）** — OWL Reasoner 導入（新規依存）、CQ の Domain/Structural 2分類（schema 変更）、Evidence 引用の原文オフセット検証、Ontology Quality Gate、ゴールデンデータセット、冪等性・実行状態管理は規模・依存追加を伴うため見送り（`docs/suggestions-from-reviewer.md` §7 ロードマップ参照）。

### 2026-12-27（忠実性監査修復ループ）

v1 方針「監査の自動修正ループなし」（Q1）を、監査修復ループの実装に置き換えた。要点:

1. **状態遷移** — `audit_failed(finding_id)` を NEEDS_REVIEW 直行から `REPAIRING` へのルーティングに変更（`retry.context=audit`）。修復後は `repair_complete()` → `VALIDATING`（公理変更に対する構造検証のセーフティネット）→ `stage_complete()` → 再監査（fresh context）。新状態は追加しない。
2. **ルーティング** — `scripts/triage_fidelity.py` を新設。findings を kind→agent の決定論的な表で修復指示（`FIDELITY_VIOLATION`・`failure.schema.json` 適合）へ変換する。意味系 kind は ontology-engineer、`evidence_gap` は orchestrator（`check_provenance.py` での切り分け）、未知の kind は `human` 路由。
3. **停止条件** — 監査修復上限2回（`retry.audit_attempts`・`retry.attempts` とは別予算）、同一 `finding_id` の3回目反復（`retry.failures`）、`human` 路由 → NEEDS_REVIEW。
4. **スキーマ** — `fidelity.schema.json` の findings に `finding_id`（FID-NNN）と `affected_artifact`（必須）を追加。manifest の `retry` に `audit_attempts` / `max_audit_attempts` / `context` を追加。
5. **不変条件** — 監査人は検出と報告のみ（独立性）。修復は §5 のプロトコル（minimal-repair・`check_repair_diff.py` ゲート・成果物全体の再生成禁止）に従う。NEEDS_REVIEW は人間裁定の escape hatch として残る。

### 2026-12-29（Ontology-first 再順：外部実行観測レビューの反映）

`docs/run-observation-report-2026-12-29.md` の観測（監査修復→公理変更→クエリ期待結果破壊→診断・修復→再監査の cascade が実効時間の59%）を受け、レビューのロードマップ Step 1 を反映した。要点:

1. **工程順序の変更** — 忠実性監査を SPARQL生成の前に移動した。新しい主列：DESIGNING_ONTOLOGY → AUDITING_FIDELITY（↔ REPAIRING）→ GENERATING_SPARQL → VALIDATING（↔ REPAIRING）→ COMPLETED。監査修復中は SPARQL を生成しないため、公理変更がクエリへ波及する構造を排除する。
2. **オントロジーの明示的確定** — 監査通過時に `stage_complete()` が manifest へ `ontology_freeze`（`frozen_at`）を記録し、GENERATING_SPARQL を解禁する（`schemas/manifest.schema.json` に追加）。
3. **修復後の遷移先** — `repair_complete()` は `retry.context` に従う：validation なら VALIDATING、audit / design なら AUDITING_FIDELITY へ直接戻る。旧来は監査修復後に VALIDATING を経由していたが、SPARQL 未生成の順序では不要。公理変更の構造検証は修復ゲート（schema検証・parse_turtle・check_provenance・check_repair_diff）が担う。
4. **凍結規則** — GENERATING_SPARQL 以降の検証失敗で公理変更を要する診断（ONTOLOGY_ISSUE / TERMINOLOGY_ISSUE）は修復せず NEEDS_REVIEW へ路由する（runbook §5 の運用規則。状態機械の変更なし）。
5. **不変条件** — 13状態・attempts 予算・反復停止条件・GateBlockedError・終端状態のSemanticsは変更しない。状態は追加していない。
