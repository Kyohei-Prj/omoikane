# Ontology Pipeline

業務文書（DOCX/PDF）から、公理単位で根拠追跡可能な OWL 2 オントロジーを生成するシステム。LLM工程は pi Agent が担い、決定論的処理（抽出・RDF検証・状態管理・報告）は `scripts/` 以下の Python スクリプトが担う。

## 要件

- Python 3.12+ / [uv](https://docs.astral.sh/uv/)
- pi + pi-subagents（live パイプライン実行時のみ）

## 実行方法

```bash
uv sync
uv run pytest                                  # フルテストスイート（機械的e2e含む）
uv run pytest tests/test_pipeline.py           # パイプラインe2eのみ
uv run python scripts/reporting/generate_report.py <run_dir>   # 報告書生成
```

## パイプライン概要

文書取り込み → ルール抽出 →（人間承認）→ CQ → 用語定義 → OWL設計 → SPARQL → 検証（SHACL/SPARQL）→ 忠実性監査 → 報告。

- 状態は13状態機械（`scripts/state/`）で管理し、`workspace/runs/{run_id}/manifest.json` に永続化する。
- 実行ごとの成果物は `workspace/runs/{run_id}/` に保存する（Git管理外）。
- 設計の詳細は `docs/ontology-pipeline-design.md` を参照。