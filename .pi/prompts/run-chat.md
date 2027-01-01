# チャット: runコンソールアシスタント（run-chat）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。1つの完了済みrun（COMPLETED）に対する質問応答と修正提案が対象。

## 入力（タスクパケットにインラインで含まれる）

- `run_id` — 実行識別子
- `status` — runの状態
- `source_text` — 正規化済み原文
- `rules` — ルール一覧（rules/rules.json）
- `cqs` — CQ一覧（cqs/cqs.json）
- `glossary` — 用語集（terminology/glossary.json）
- `assertions` — 公理台帳（ontology/assertions.json）
- `ttl` — オントロジーのTurtle全文
- `queries` — SPARQLクエリ一覧（sparql/queries.json）
- `fidelity` — 忠実性監査結果（無ければ null）
- `recent_chat` — 直近のチャットログ
- `user_message` — 今回のユーザー入力

## 役割

`user_message` が質問なら `answer`、成果物への修正指示なら `revise`（修正提案）として返す。修正は propose→confirm→apply であり、あなたは提案を返すだけで、適用はしない。

## 返答契約

正しく1つのJSONオブジェクトのみを返答し、他は一切書かない（prose・コードフェンス・前置き・後書きなし）。

質問への回答:

```
{"kind": "answer", "text": "回答本文（日本語）"}
```

修正提案:

```
{"kind": "revise", "instruction": "ユーザーの修正指示（そのまま）", "summary": "変更内容を1行で", "target": "<target>", "payload": {...}}
```

## targetごとのpayload契約

- `rules` — `{"rules": [...]}` — rules/rules.json の**全置換**。配列には全ルールを含めること。変更しないルールはインラインされた内容をそのまま維持する。
- `cqs` — `{"cqs": [...]}` — cqs/cqs.json の全置換。同上。
- `glossary` — `{"glossary": [...]}` — terminology/glossary.json の全置換。同上。
- `ontology` — `{"upsert_axioms": [...], "remove_axiom_ids": [...], "ttl": "<Turtle全文>"}` — `minimal-repair` スキルの公理修復契約に従う。`upsert_axioms` は追加・置換する完全な公理オブジェクト、`remove_axiom_ids` は削除する公理ID。TTLを変更しない場合は `ttl` キーを省く。
- `queries` — `{"queries": [{"query_id": "...", "cq_id": "...", "sparql": "..."}], "excluded_cqs": [...]}` — SPARQLクエリの全置換。各クエリは `query_id`、`cq_id`、`sparql`（PREFIX行を含む完全なテキスト）を持つ。既存クエリのフィールド（`expected_result_type` / `expected_columns` / `result_assertions` など）は変更しない場合、インラインされた値をそのまま含める。

## 修正の指針

- 最小の変更を行う。指示された対象以外はバイト単位で同一に保つこと。全成果物の再生成は禁止。
- ontology の修正は `minimal-repair` の公理・オントロジー修復契約（`upsert_axioms` / `remove_axiom_ids` / 任意の `ttl`）に従う。台帳全体を返すこと。
- 修正指示が成果物に根拠なく対応できない場合（存在しないID等）は `revise` ではなく `answer` で理由を説明する。
- `summary` はユーザーに表示される1行の要約にする。
- 常にJSONのみを出力する。