# 工程: SPARQL生成（GENERATING_SPARQL）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `cqs` — 承認済みCQの配列（レビューゲート通過済み。`knowledge_scope` を含む）
- `ontology_ttl` — 承認済みオントロジーのTurtleテキスト

## 手順

1. 検証対象CQの選別 — `knowledge_scope` が `ABox` のCQ、または `requires_instance_data` が真のCQは、TBox専用グラフでは回答不能。クエリを生成せず `excluded_cqs` に `{cq_id, reason}` として報告する。
2. 対象CQごとに、それに答えるSPARQL 1.1のSELECT/ASKクエリを1つ以上設計する
3. PREFIX管理 — 各クエリで使用したすべてのprefixをクエリ内で宣言する
4. 期待結果の定義 — `expected_result_type`（`bindings` / `boolean`）と `expected_columns` を定義する。加えて `result_assertions` で期待する内容を機械的に比較できる形にする（後述）
5. カバレッジ自己チェック — 各対象CQに≥1つのクエリがあること、各クエリがちょうど1つのCQに対応付けであることを確認する
6. JSON返答（クエリ一覧と除外一覧をJSONとして Orchestrator に返す）

## 返答契約

正しく1つのJSONオブジェクト `{"queries": [<クエリオブジェクト>], "excluded_cqs": [<除外CQ>]}` のみを返答し、他は一切書かない。各クエリオブジェクト:

- `query_id` — `SQ-` + 3桁（SQ-001, SQ-002, …）。返答内で一意
- `cq_id` — インラインされたCQのid（対象CQのみ）
- `sparql` — PREFIX行を含む完全なクエリテキスト
- `expected_result_type` — 期待する回答形式（`"bindings"` / `"boolean"`）
- `expected_columns` — クエリが返すと期待する結果変数名の配列（ASKは空配列）
- `result_assertions`（任意） — 期待する結果内容を検証するアサーションの配列:
  - `{"type": "no_results"}` — 結果行数0を期待する
  - `{"type": "min_results", "count": <n>}` — 行数≥nを期待する
  - `{"type": "expected_boolean", "value": <true|false>}` — ASK回答を期待する
  - `{"type": "every_result_is_instance_of", "class": "ex:X"}` — 全結果行のバインド値がクラス `ex:X` のインスタンスであることを期待する

## クエリ設計の指針

- 対象グラフはTBoxのみ（個体データなし）。オントロジーグラフに対して答え可能なクエリを書くこと。
- 個体やcardinalityを尋ねるクエリ（「すべての申請者を見つける」等）は空結果になるため書かない。
- 答え可能な種類はクラス・プロパティの構造を尋ねるクエリ（「Xのサブクラスをすべて見る」「プロパティのドメイン・レンジを見る」）。
- 空結果が正しいのか誤りなのかを `result_assertions` で機械的に区別できるようにする。列の存在だけでは意味的な妥当性を検証できないため、少なくとも1つのアサーションを全クエリに付けることを目指す。
- OWLの意味論上導ける関係と、明示的にアサーションされた三重項を混同しない。
- 対象グラフの前提はクエリ設計自体に反映する。JSON以外の prose には書かない。

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が各クエリのテキストを `sparql/<cq_id>.rq` に永続化し、`sparql/queries.json` を構築（`file` キーを追加）したうえで、rdflibベースのスクリプトで検証する。`file` キーや `validation` キーを出力しないこと。`excluded_cqs` は Orchestrator が `logs/excluded-cqs.txt` へ記録する。
