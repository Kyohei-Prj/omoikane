---
name: sparql-engineering
description: SPARQL 1.1の共有知識（SELECT/ASK形式・PREFIX管理・期待結果とresult_assertions・TBox専用グラフでの落とし穴・knowledge_scope整合）
---

# sparql-engineering

## SELECTとASKの形式

- `SELECT ?var ...` は変数バインディングの結果集合（行×列）を返す。
- `ASK WHERE {...}` はパターン一致の真偽（boolean）を返す。
- 存在する構造・クラス・プロパティの列挙にはSELECT、有無の確認にはASKを使う。
- `expected_result_type` は `"bindings"`（SELECT）/ `"boolean"`（ASK）とする。実行結果の形式と一致するか検証される。

## PREFIX管理

- クエリで使用したすべてのprefixを、そのクエリ内で `PREFIX ex: <...>` として宣言する。
- デフォルトnamespaceや外部からのPREFIX注入に依存しない。

## 期待結果の形（列だけでなく内容も）

- `expected_columns` の要素は、クエリが返す結果変数名（`?` なし）とする。
- ASKクエリの `expected_columns` は空配列とする。
- クエリ本文の変数名と列名が一致していることを確認する。
- **列の存在だけでは意味的な妥当性を検証できない。** `SELECT ?application WHERE { ?application a ex:CompletelyUnrelatedClass }` も `?application` 列を返すため、列検査だけでは誤ったクエリを通過させてしまう。
- 各クエリに `result_assertions` で期待する内容を付ける:
  - `{"type": "no_results"}` — 結果行数0を期待
  - `{"type": "min_results", "count": n}` — 行数≥nを期待
  - `{"type": "expected_boolean", "value": true|false}` — ASK回答を期待
  - `{"type": "every_result_is_instance_of", "class": "ex:X"}` — 全結果がクラスXのインスタンスであることを期待
- 空結果が正しいのか誤りなのかを、assertion によって機械的に区別できるようにする。

## TBox専用グラフでのグラフパターン

- 対象グラフはオントロジーそのもの（TBoxのみ）で、個体データ（ABox）を含まない。
- 個体やcardinalityを尋ねるクエリ（例: 「すべての申請者を見つける」）は空結果になるため書かない。
- 答え可能な種類はクラス・プロパティの構造を尋ねるクエリ（例: 「Xのサブクラスをすべて見る」「プロパティのドメイン・レンジを見る」）。
- TBox検証では、結果の値ではなくクラス・プロパティ・公理の存在や関係をテストする。
- OWLの意味論上導ける関係と、明示的に記述された三重項を混同しない。

## knowledge_scopeとの整合（P0）

- CQの `knowledge_scope` が `ABox`、または `requires_instance_data` が真のCQにはクエリを書かない（TBoxグラフでは必ず空結果になる）。生成工程では除外して報告する。
- `check_sparql.py` がこの整合を機械的に検査する（ABox CQをカバーするクエリは失敗）。
- CQの意味的妥当性をSPARQLの実行結果だけで証明することはできない。期待結果の定義自体も独立して検証する必要がある。
