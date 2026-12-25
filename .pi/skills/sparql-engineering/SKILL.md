---
name: sparql-engineering
description: SPARQL 1.1の共有知識（SELECT/ASK形式・PREFIX管理・期待結果の形・TBox専用グラフでのグラフパターンの落とし穴）
---

# sparql-engineering

## SELECTとASKの形式

- `SELECT ?var ...` は変数バインディングの結果集合（行×列）を返す。
- `ASK WHERE {...}` はパターン一致の真偽（boolean）を返す。
- 存在する構造・クラス・プロパティの列挙にはSELECT、有無の確認にはASKを使う。

## PREFIX管理

- クエリで使用したすべてのprefixを、そのクエリ内で `PREFIX ex: <...>` として宣言する。
- デフォルトnamespaceや外部からのPREFIX注入に依存しない。

## 期待結果の形

- `expected_columns` の要素は、クエリが返す結果変数名（`?` なし）とする。
- ASKクエリの `expected_columns` は空配列とする。
- クエリ本文の変数名と列名が一致していることを確認する。

## TBox専用グラフでのグラフパターン

- 対象グラフはオントロジーそのもの（TBoxのみ）で、個体データ（ABox）を含まない。
- 個体やcardinalityを尋ねるクエリ（例: 「すべての申請者を見つける」）は空結果になるため書かない。
- 答え可能な種類はクラス・プロパティの構造を尋ねるクエリ（例: 「Xのサブクラスをすべて見る」「プロパティのドメイン・レンジを見る」）。
- OWLの意味論上導ける関係と、明示的に記述された三重項を混同しない。