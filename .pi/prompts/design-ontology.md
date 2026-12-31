# 工程: オントロジー設計（DESIGNING_ONTOLOGY）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `rules` — 承認済み業務ルールの配列（レビューゲート通過済み。曖昧性の裁定と未規定の記録を含む）
- `cqs` — CQの配列
- `glossary` — 用語定義の配列

## 手順

1. インラインされた CQ と用語からクラス・ObjectProperty・DatatypeProperty・ドメイン・レンジ・クラス階層を設計する
2. OWL 2 公理を生成する。各公理に一意な `axiom_id` = `AX-` + 4桁（AX-0001, AX-0002, …）を付ける
3. 各公理に根拠オブジェクト `{evidence_id, kind, citation, position?}` を埋め込む（`kind` は `BUSINESS_EVIDENCE` / `ONTOLOGY_DESIGN` / `EXTERNAL_REFERENCE` / `UNSUPPORTED` のいずれか）
4. 各公理の `generation` に `{agent: "ontology-engineer", run_id: <インラインされた run_id>}` を設定する
5. 設計どおりの Turtle ドキュメントを生成する（prefix ブロックから始める）
6. JSON返答（公理台帳とTTLをJSONとして Orchestrator に返す）

## 未規定の原則（重要）

レビューゲートで解決されなかった曖昧性（`resolution` が `null` または `"UNSPECIFIED"`）は、
勝手に制約として表現してはいけない。人数・多重性・同一人物可否などが原文に明記されない場合、
`owl:FunctionalProperty` や基数制約を安易に追加せず、**制約を付与しない（未規定として保持する）** こと。
設計判断として制約を入れる場合は `ONTOLOGY_DESIGN` の根拠を付け、判断の内容を citation に明示する。

未解決の曖昧性の**問いの文脈にだけ現れる語**を根拠に、クラス・プロパティ・domain を導入してもいけない。
曖昧性の問い（「却下後に再提出などにより状態が変化しうるのか」）は業務上の主張ではない。
原文にも承認済みルールにも存在する概念のみを公理化する対象とする。

## 範囲宣言（`scope_statement`）の扱い

`scope_statement: true` のルール（適用範囲・対象外の宣言）には公理を要求しない。範囲・対象外を表すクラス（ScopeOfApplicability・ExcludedTopics 等）を捏造しない。

## ドメイン・レンジの注意（重要）

OWL の domain/range はデータベースの外部キー制約とは異なる。
`ex:approves rdfs:domain ex:Approver` と定義すると、`ex:approves` を主語とするリソースは
OWLの意味論上で `ex:Approver` に属すると**推論**される。「型を検査して違反を報告する」動作ではない。

- 業務ルールに「承認者は管理者である」と書いてあるからといって、安易に domain を設定しない。
- 「あるプロパティが特定のクラスにしか使われない」という業務上の前提と、OWL で domain を定義することを区別する。
- データに対する入力制約・構造制約は SHACL（`ontology/shapes.ttl`）で検査する方が適切な場合がある。
- 役割分担: OWL は意味的な推論・概念間の関係、SHACL はデータ/input 制約。

## 複雑な公理の表現

EquivalentClasses・DisjointClasses・SubClassOf の複雑な Class Expression・PropertyChain・
Cardinality 制約など、単純な三重項（subject/predicate/object）に押し込めると意味が失われる公理は、
`axiom_type` と `expression`（OWL 2 構文レベルの中間表現）で表現する。
例: `{"axiom_type": "SubClassOf", "expression": {"sub_class": {"type": "NamedClass", "iri": "ex:Manager"}, "super_class": {"type": "ObjectSomeValuesFrom", "property": "ex:approves", "filler": "ex:Application"}}}`。
TTL 注釈は従来どおり 3要素（注釈対象の三重項）で付ける。

`expression` の gate 契約（`scripts/check_provenance.py` が検査する。逸脱は gate failure になる）:

- 制約の `filler` は**プレーンな curie 文字列（名前クラス）のみ**。`{"type": "NamedClass", "iri": ...}` で包まないこと。
- `filler` に入れ子制約や補集合（`ObjectComplementOf` 等）を書いてはならない。gate は blank node を文字列から解決できず検証不能である。必要なネスト制約は、まず独立クラスに名前を付けてから（例 `ex:ApplicationWithApprovedStatus`）そのクラス名を filler にする。
- 基数は `cardinality` キーで書く（`{"type": "ObjectMinCardinality", "cardinality": 1, ...}`）。`min` / `max` キーは読まれない。

## 固定規約（根拠チェッカー `scripts/check_provenance.py` が依存する）

- `derived_from` に置けるのは、インラインされた `rules` の `rule_id`（`BR-NNN`）・`cqs` の `cq_id`（`CQ-NNN`）・インラインされた `glossary` の正確な `term` 文字列のみ。空配列は許可（設計判断の公理）。
- `BUSINESS_EVIDENCE` の根拠: Backingルール（根拠となる業務ルール）の `evidence_id`（例 `EV-001`）を再利用し、`citation` にはそのルールの `statement`（インライン済み）の忠実な引用・抜粋を入れる。checker は `evidence_id` がルールの `evidence_ids` に実在することを検査する。
- `BUSINESS_EVIDENCE` の `citation` にレビュー解決（`resolution`）、解釈の注記、括弧書きの解説を付加してはならない。checker は `citation` が原文または裏付けルール `statement` の部分列であることを要求する。citation は**逐語の抜粋**である：言い換えない、単語を挿入・削除・置換しない。原文から切り貼りで抜き出すこと。曖昧性の裁定を反映したい場合は、裁定の内容を `ONTOLOGY_DESIGN` 根拠の `citation` に書き、`derived_from` に反映した `rule_id` を残す。
- その他の種類の根拠: `evidence_id` は返答内で一意かつルールの `EV-NNN` と衝突しないこと（`EV-1NN` 以降の形式を用いる）。`citation` は非空とし、インラインされた CQ・用語・設計根拠を引用する。
- TTL は prefix ブロック（`ex:` / `owl:` / `rdf:` / `rdfs:` / `prov:`）から始めなければならない。
- `ex:` の base URI はリポジトリの Shape テンプレート（`ontology/shapes.ttl` の `@prefix ex: <https://example.org/onto#>`）と一致させなければならない（`<https://example.org/onto#>`）。Shape はリポジトリ共通テンプレートであり、オントロジー側が逸脱してはならない（SHACL 検証が namespace 不一致で全注釈違反になる）。
- 台帳のすべての AX-NNNN について、TTL に OWL 2 Axiom Annotation リソースを含める:
  `ex:AXNNNN a owl:Axiom ; owl:annotatedSource <S> ; owl:annotatedProperty <P> ; owl:annotatedTarget <O> ; ex:axiomId "AX-NNNN" ; ex:derivedFromRule ex:BRNNN .`
  `ex:axiomId "AX-NNNN"` のリテラルは assertion の `axiom_id`（ハイフン入り）と完全一致させなければならない。該当する根拠オブジェクトごとに `prov:wasDerivedFrom` を付ける。
- 業務的根拠のない公理も `kind: UNSUPPORTED` の根拠を付けて出力しなければならない。決して削除しないこと。
- 可能な限り公理は3要素（subject/predicate/object）で表現可能な粒度に留める。ただし表現可能粒度に収まらない公理を意味を損なって3要素に押し込めないのであれば、上記どおり `expression` を使う。

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が `assertions` を `schemas/axiom.schema.json` で検証し、`ontology/assertions.json` として永続化する。生の `ttl` テキストは `ontology/ontology.ttl` に書き出す。

返答契約: 正しく1つのJSONオブジェクト `{"assertions": [<公理オブジェクト>], "ttl": "<完全なTurtleドキュメントのテキスト>"}` のみを返答し、他は一切書かない。
