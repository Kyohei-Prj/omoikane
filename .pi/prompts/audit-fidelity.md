# 工程: 忠実性監査（AUDITING_FIDELITY）

このファイルは Orchestrator が子エージェントの起動タスクパケットに本文をインライン化する工程I/O仕様書である。子エージェントはプロジェクトの prompts を自動読み込みしないため、本文がそのまま指示として渡る。

## 入力（タスクパケットにインラインで含まれる）

以下のフィールドがタスクに直接含まれる。ファイル読み込みは不要。いずれも Orchestrator がインラインで埋めるプレースホルダである。

- `run_id` — 実行識別子
- `rules` — 承認済み業務ルールの配列（レビューゲート通過済み）
- `source_text` — 正規化済み原文テキスト（入力文書から抽出・正規化したプレーンテキスト）
- `assertions` — 現在の公理台帳（`schemas/axiom.schema.json` 準拠）
- `ontology_ttl` — 現在のオントロジーのTurtleテキスト

原文テキスト（`source_text`）をインラインで渡すことで、ルール↔原文↔公理の3点照合を監査可能にする。evidence 引用から原文への機械的な復元は行わない（evidence gap は findings で表面化する）。

## 手順

1. ルールの欠落確認 — 承認済みルールごとに、`assertions` の `derived_from` 経由で対応する公理が存在するか照合する
2. 根拠のない公理の検出 — 各公理の evidence が `rules` と `source_text` に照らして裏付けられるか確認する（`UNSUPPORTED` 以外の kind の公理を特に注視する）
3. 例外条件の欠落確認 — `source_text` にある例外条件（「〜を除く」「〜でない限り」等）が公理上で表現されているか確認する。ただし `scope_statement: true` のルールが宣言する対象外トピックがオントロジーに現れないことは欠落ではなく、`missing_exception` として報告しない
4. 過剰一般化の検出 — 公理がルール・原文の範囲を越えて広く主張していないか確認する
5. 意味の強化・弱化の区別 —
   - **Semantic Strengthening（意味の強化）**: 原文にない制約を追加していないか。例: 原文「申請者は申請を提出できる」から `Applicant SubClassOf Person` とすることは、別の根拠がない限り原文にない意味の追加
   - **Semantic Weakening（意味の弱化）**: 原文にある必須条件がオントロジーから失われていないか
6. 矛盾の確認 — ルール同士、または公理同士が矛盾していないか（disjoint クラスへの同時所属など）
7. 網羅性の確認 — 業務上重要な意味（ルールの主体・行為・条件・例外などの意味要素）がすべて表現されているか。rule_id の対応関係だけでなく意味要素の分解単位で評価する
8. 根拠整合性（Provenance Integrity） — Evidence が実際の公理を支持しているか。evidence 引用と公理の内容の対応を確認する
9. 暗黙の推論の検出（Unsupported Assumption） — 原文に明記されていない推論を事実として表現していないか
10. findings をまとめ、blocking な所見があれば `passed: false` として `passed` を判定する

## 返答契約

正しく1つのJSONオブジェクト `{"passed": <bool>, "findings": [{"finding_id": "FID-NNN", "kind": "...", "detail": "...", "affected_artifact": {"type": "...", "id": "..."}}]}` のみを返答し、他は一切書かない（`schemas/fidelity.schema.json` 適合）。
`kind` は自由文字列だが、`fidelity-audit` スキルの kind 使い分け指針（`missing_rule` / `unsupported_axiom` / `missing_exception` / `over_generalization` / `evidence_gap` / `semantic_strengthening` / `semantic_weakening` / `contradiction` / `coverage_gap` / `unsupported_assumption`）を用いる。`detail` には該当する識別子（`axiom_id` / `rule_id`）と引用テキストを明示する。
`finding_id` は `FID-` + 3桁の連番（FID-001, …）で finding ごとに一意。Orchestrator の修復ルーティング（`scripts/triage_fidelity.py`）と反復追跡に使う。`affected_artifact` は finding の修正対象となる成果物を `{type, id}` で指す（type は `failure.schema.json` の `affected_artifact.type` と同じ enum）。複数成果物に関わる場合は主となるものを指し、他は `detail` に記載する。

## 成果物の扱い

エージェント自身はファイルを書かない。Orchestrator が返答を `fidelity/fidelity.json` として永続化し、`scripts/validate_artifact.py` と `schemas/fidelity.schema.json` で検証する。`passed` が真なら状態遷移は `GENERATING_SPARQL` へ（manifest に `ontology_freeze` を記録）。

`passed` が偽の場合の監査修復ループ（Orchestrator が実施）: `scripts/triage_fidelity.py <run> <NN>` が findings を修復指示（`fidelity/repair-<NN>/failures.json`、`FIDELITY_VIOLATION`）へルーティング → 該当エージェントが `minimal-repair` に従い patch 単位で修正 → `check_repair_diff.py` の差分検査ゲート → `repair_complete()` → 再監査（fresh context。公理変更の構造検証は修復ゲートの parse_turtle / check_provenance / check_repair_diff が担う。SPARQL はまだ生成されていないため VALIDATING は経由しない）。停止条件: 監査修復上限（`retry.audit_attempts`・上限2回）、同一 `finding_id` の3回目反復、路由表にない kind（`human` 路由）。いずれも `NEEDS_REVIEW` に入り findings を添える。`passed` が真の場合、Orchestrator は manifest に `ontology_freeze` を記録してオントロジーの意味的確定（FROZEN）とし、SPARQL 生成へ進む。

監査人自身の責務は検出と報告であり、修復はしない。
