---
name: pipeline-orchestration
description: Orchestrator ランブック（live オントロジーパイプライン実行：run初期化→取り込み→段階ループ→修正ループ→監査→報告。状態機械API・ゲート・証拠規約）
---

# pipeline-orchestration

業務文書からオントロジー作成フロー（文書 → OWL 2 オントロジー＋報告書）を live 実行する Orchestrator 手順。工程 I/O の詳細は `.pi/prompts/<stage>.md`、状態機械は `scripts/state/state_machine.py`、設計意図は `docs/ontology-pipeline-design.md`。完全な実例：`workspace/runs/RUN-20261225-001/`（git-ignored・manifest＋logs＋全成果物＋report.md）。

## 前提

- `uv sync` 済み（依存：rdflib / pyshacl / python-docx / pypdf / jsonschema / pytest）
- pi + pi-subagents が利用可能（live 実行用。機械的検証のみなら `uv run pytest tests/test_pipeline.py` で足りる）
- 入力文書：TXT / DOCX / PDF（OCR は非_goal）。実行中ネットワークアクセスなし（D11）
- 成果物は `workspace/runs/{run_id}/` 配下にのみ保存（git-ignored）

## 1. Run 初期化（INGESTING）

1. `run_id` = `RUN-YYYYMMDD-NNN`（ユーザー指定優先）
2. `mkdir -p workspace/runs/<rid>/{logs,rules,cqs,terminology,ontology,sparql,validation,fidelity,report}`
3. manifest 作成：`new_manifest(run_id)` → `<run>/manifest.json`（state=INGESTING）
4. バックアップ：`manifest.json` → `logs/manifest-init.json`（以降、状態変更操作の前に毎回バックアップ）

## 2. 取り込み（INGESTING → EXTRACTING_RULES）

- DOCX：`uv run python scripts/ingest/extract_docx.py <doc> <run>/source.txt`／PDF：`extract_pdf.py`／TXT：そのまま使用
- 正規化（全工程共通入力）：`uv run python scripts/ingest/normalize_text.py <run>/source.txt <run>/source-normalized.txt`
- `RunMachine(m).stage_complete()` → `m.save()`（EXTRACTING_RULES）

## 3. 段階ループ（全工程共通プロトコル）

1. **discovery**：manifest を読み、期待状态であることを確認（不一致なら停止・報告）
2. **起動**：`subagent(agent=<agent>, task=<prompt本文＋インラインフィールド>)`。codemode 経由では `async:true` ＋ pi-subagents の artifact ディレクトリ（`subagent-artifacts/<runId>_*.md`）をポーリング
3. **インラインフィールド**（工程入力は task packet にそのまま貼付 — 子エージェントはファイルも prompt も自動読み込みしない）：

   | 状態 | agent | prompt | インライン入力 |
   |---|---|---|---|
   | EXTRACTING_RULES | rule-analyst | extract-rules.md | source_text |
   | GENERATING_CQ | cq-designer | generate-cq.md | rules（承認済み） |
   | DEFINING_TERMS | ontology-engineer | define-terms.md | source_text + rules + cqs |
   | DESIGNING_ONTOLOGY | ontology-engineer | design-ontology.md | rules + cqs + glossary |
   | GENERATING_SPARQL | query-engineer | generate-sparql.md | cqs + ontology_ttl |
   | REPAIRING（修正案） | validation-analyst | analyze-errors.md | validation report + errors |
   | REPAIRING（修復） | ontology-engineer | 修復指示 | assertions + ontology_ttl + proposed_fixes |
   | AUDITING_FIDELITY | fidelity-auditor | audit-fidelity.md | run_id + rules + source_text + assertions + ontology_ttl |

4. **返答処理**：返答を `<run>/logs/agent-reply-<stage>.txt` へ保存 → **トップレベルキー・ゲート**（契約外キーは strip＋ログ。黙って許容しない）→ `scripts/extract_reply.py` で JSON 抽出
5. **schema 検証（ゲート）**：`uv run python scripts/validate_artifact.py schemas/<x>.schema.json <instance>` — exit 0 必須。出力は `logs/validate-<stage>.txt` へ tee
6. **工程別ゲート**：DESIGNING_ONTOLOGY → `scripts/check_provenance.py`／GENERATING_SPARQL → `scripts/rdf/parse_turtle.py` ＋ `check_sparql.py`／VALIDATING → §4
7. **遷移＋保存**：`RunMachine(m).<method>()` → `m.save(<run>/manifest.json)`（API は §5）
8. **artifacts 記録**：各成果物のパスを `manifest.artifacts` に記録
9. **証拠**：全 script 出力を tee で `<run>/logs/` へ保存

## 4. 検証と修正ループ（VALIDATING ↔ REPAIRING）

- 検証：`scripts/rdf/validate_shacl.py <run> <NN>`（SHACL）＋ `scripts/rdf/execute_sparql.py <run>`（SPARQL・expected_columns 集合一致）→ `validation/iteration-<NN>/validation.json`、成功時は `validation/final/` にも snapshot
- 成功（exit 0）→ `stage_complete()` → AUDITING_FIDELITY
- 失敗 → `validation_failed()` → REPAIRING（`retry.attempts` 増分。上限到達は状態機械が NEEDS_REVIEW へ路由）
- REPAIRING：validation-analyst が修正案 → `validation/iteration-<NN>/proposed_fixes.json` → ontology-engineer が TTL 修復 → `validate_shacl.py <run> <NN+1>` で再検証 → 成功なら `repair_complete()` → VALIDATING
- **修復の権威的ゲート**：pristine 比 AX-ID 集合保持＋assertion 数一致（行数 diff は位置	offset で信頼できない）。望ましくは pristine と byte-identical
- SHACL shapes（`ontology/shapes.ttl`）はリポジトリ・テンプレート — analyst は修正案を出すのみ

## 5. 状態機械 API（scripts/state/state_machine.py）

- 13状態：INGESTING → EXTRACTING_RULES → AWAITING_APPROVAL → GENERATING_CQ → DEFINING_TERMS → DESIGNING_ONTOLOGY → GENERATING_SPARQL → VALIDATING ↔ REPAIRING → AUDITING_FIDELITY → COMPLETED（＋FAILED / NEEDS_REVIEW）
- `RunMachine(manifest)` メソッド：
  - `stage_complete()` — 通常前進（_NEXT_STAGE 経由）
  - `approve()` — AWAITING_APPROVAL → GENERATING_CQ（人間承認の通路人。この状态から `stage_complete()` は GateBlockedError）
  - `validation_failed()` — VALIDATING → REPAIRING（attempts 加算）
  - `repair_complete()` — REPAIRING → VALIDATING
  - `audit_failed()` — AUDITING_FIDELITY → NEEDS_REVIEW
  - `fail_unrecoverable()` — → FAILED
  - `save(path)` — manifest 永続化
- AWAITING_APPROVAL は計画内の唯一の人間ゲート：ルール要約を提示 → ユーザー承認 → `approve()` ＋承認記録を `logs/approval.txt` へ

## 6. 監査と NEEDS_REVIEW（AUDITING_FIDELITY）

- fidelity-auditor は **fresh context** で実行 → `fidelity/fidelity.json`（`{passed, findings}`）
- `passed=true` → `stage_complete()` → COMPLETED／`passed=false` → `audit_failed()` → NEEDS_REVIEW
- **v1 に自動監査修復ループなし（Q1）**：NEEDS_REVIEW では findings と选项（(a) 文書化済み限界として受容・クローズ／(b) 修復スライスを指示）を提示してユーザー裁定を待ち、`logs/needs-review-resolution.txt` に記録
- admin closure：状態機械に close 遷移なし → manifest は NEEDS_REVIEW のまま据え置き、`report.md` は生成されたまま（手動編集しない）

## 7. 報告

- `uv run python scripts/reporting/generate_report.py <run>` → `report/report.md`（status・rules↔公理表・公理↔根拠表・検証/監査所見）
- COMPLETED / NEEDS_REVIEW のいずれでも実行可能。レポート可読性は人間承認項目

## 8. 停止条件（Orchestrator は独断で進めない）

- AWAITING_APPROVAL：ユーザー承認を待つ
- NEEDS_REVIEW：ユーザー裁定を待つ
- schema 検証失敗・ゲート証拠の欠落・attempts 上限超過：停止して報告
- push / merge / PR / branch 削除は常にユーザーのみ