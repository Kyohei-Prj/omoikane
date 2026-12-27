---
name: terminology-engineering
description: 用語定義の共有知識（glossary.schema.json のフィールド意味・概念定義原則・同義語の扱い・クラスと個体の区別）
---

# terminology-engineering

## 用語構造（`schemas/glossary.schema.json` のフィールド意味）

| フィールド | 意味 |
| --- | --- |
| `term` | 用語名（業務文書に現れる表記） |
| `definition` | その用語が業務上指す概念の定義 |
| `kind` | 用語の種類（`class` / `property` / `event` / `datatype` / `other`）。すべての用語に必須 |
| `english_name` | 対応する英名。すべての用語に必須。文書に英名の定義があればそれを採用する |
| `synonyms` | 同義語の配列（該当なしは空配列または省略） |
| `related_rules` | 対応する承認済み業務ルールの `BR-NNN` 参照 |

## 概念定義の原則

- 定義はルールに現れる語から作る。原文にない属性・条件を補完しない。
- CQ の `required_concepts` には回答に必要な概念が挙がるため、用語候補の抽出に使う。

## 同義語の扱い

- 業務文書内に実際に現れる表記揺れのみを `synonyms` に記録する。
- 推測・一般的用法からの同義語を追加しない。
- `term` 自身や `english_name` を `synonyms` に繰り返さない（同義語ではないため）。

## 用語（class候補）と個体の区別

- glossary に記録するのはクラスレベルの概念のみ（例: 「申請書」）。
- 個別の申請書など、具体的な個別事物は個体であり、glossary の用語にしない。

## 参照ルール

- `related_rules` は承認済み `BR-NNN` のみを参照する。