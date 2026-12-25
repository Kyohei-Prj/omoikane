# 工程: オントロジー設計（DESIGNING_ONTOLOGY）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `rules` — 承認済み業務ルールの配列
- `cqs` — CQの配列
- `glossary` — 用語定義の配列

## 手順

1. インラインされた CQ と用語からクラス・ObjectProperty・DatatypeProperty・ドメイン・レンジ・クラス階層を設計する
2. OWL 2 公理を生成する。各公理に一意な `axiom_id` = `AX-` + 4桁（AX-0001, AX-0002, …）を付ける
3. 各公理に根拠オブジェクト `{evidence_id, kind, citation, position?}` を埋め込む（`kind` は `BUSINESS_EVIDENCE` / `ONTOLOGY_DESIGN` / `EXTERNAL_REFERENCE` / `UNSUPPORTED` のいずれか）
4. 各公理の `generation` に `{agent: "ontology-engineer", run_id: <インラインされた run_id>}` を設定する
5. 設計どおりの Turtle ドキュメントを生成する（prefix ブロックから始める）
6. JSON返答（公理台帳とTTLをJSONとして Orchestrator に返す）

## 固定規約（根拠チェッカー `scripts/check_provenance.py` が依存する）

- `derived_from` に置けるのは、インラインされた `rules` の `rule_id`（`BR-NNN`）・`cqs` の `cq_id`（`CQ-NNN`）・インラインされた `glossary` の正確な `term` 文字列のみ。空配列は許可（設計判断の公理）。
- `BUSINESS_EVIDENCE` の根拠: Backingルール（根拠となる業務ルール）の `evidence_id`（例 `EV-001`）を再利用し、`citation` にはそのルールの `statement`（インライン済み）の忠実な引用・抜粋を入れる。
- その他の種類の根拠: `evidence_id` は返答内で一意かつルールの `EV-NNN` と衝突しないこと（`EV-1NN` 以降の形式を用いる）。`citation` は非空とし、インラインされた CQ・用語・設計根拠を引用する。
- TTL は prefix ブロック（`ex:` / `owl:` / `rdf:` / `rdfs:` / `prov:`）から始めなければならない。
- 台帳のすべての AX-NNNN について、TTL に OWL 2 Axiom Annotation リソースを含める:
  `ex:AXNNNN a owl:Axiom ; owl:annotatedSource <S> ; owl:annotatedProperty <P> ; owl:annotatedTarget <O> ; ex:axiomId "AX-NNNN" ; ex:derivedFromRule ex:BRNNN .`
  `ex:axiomId "AX-NNNN"` のリテラルは assertion の `axiom_id`（ハイフン入り）と完全一致させなければならない。該当する根拠オブジェクトごとに `prov:wasDerivedFrom` を付ける。
- 業務的根拠のない公理も `kind: UNSUPPORTED` の根拠を付けて出力しなければならない。決して削除しないこと。
- 可能な限り公理は3要素（subject/predicate/object）で表現可能な粒度に留める。

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が `assertions` を `schemas/axiom.schema.json` で検証し、`ontology/assertions.json` として永続化する。生の `ttl` テキストは `ontology/ontology.ttl` に書き出す。

返答契約: 正しく1つのJSONオブジェクト `{"assertions": [<公理オブジェクト>], "ttl": "<完全なTurtleドキュメントのテキスト>"}` のみを返答し、他は一切書かない。