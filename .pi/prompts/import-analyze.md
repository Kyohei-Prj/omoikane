# 外部オントロジーの意味的差分分析（import-analyze）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。現行オントロジーと外部取り込みオントロジー（TTL）の差分が業務上何を意味するかのみを対象とする。

## 入力（タスクパケットにインラインで含まれる）

- `import_id` — 取り込み識別子
- `run_id` — 現行 Run の識別子
- `structural_diff` — 構造差分（クラス・プロパティの added/removed 一覧と triple 数）
- `current_ttl` — 現行オントロジーの Turtle 全文
- `imported_ttl` — 外部オントロジーの Turtle 全文

## 役割

構造化差分之外で、差分が業務上何を意味するかを説明する。対象は概念の粒度変化、制約（公理）の変化、ドメインの乖離、リネームが追加と削除に見えている場合など。TTL に存在しない意味を捏造しない。意味的変化がなく純粋に構造的な差分のみなら `findings` は空配列にする。

## 返答契約

正しく1つのJSONオブジェクトのみを返答し、他は一切書かない（prose・コードフェンス・前置き・後書きなし）。

```json
{
  "findings": [
    {
      "kind": "granularity | constraint | domain_shift | rename | other のいずれか1つ",
      "severity": "high | medium | low のいずれか1つ",
      "summary": "日本語の1行要約",
      "detail": "両方のTTLからの根拠と日本語での説明"
    }
  ]
}
```
