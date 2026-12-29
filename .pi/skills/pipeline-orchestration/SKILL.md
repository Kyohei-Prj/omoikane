---
name: pipeline-orchestration
description: Orchestrator ランブック（live オントロジーパイプライン実行：run初期化→取り込み→Review Triage→段階ループ→忠実性監査と修復→オントロジー確定→SPARQL生成→検証と修復→報告。状態機械API・ゲート・証拠規約）
---

# pipeline-orchestration

業務文書からオントロジー作成フロー（文書 → OWL 2 オントロジー＋報告書）を live 実行する Orchestrator 手順。工程 I/O の詳細は `.pi/prompts/<stage>.md`、状態機械は `scripts/state/state_machine.py`、設計意図は `docs/ontology-pipeline-design.md`。完全な実例：`workspace/runs/RUN-20261225-001/`（git-ignored・manifest＋logs＋全成果物＋report.md）。

## 前提

- `uv sync` 済み（依存：rdflib / pyshacl / python-docx / pypdf / jsonschema / pytest）
- pi + pi-subagents が利用可能（live 実行用。機械的検証のみなら `uv run pytest tests/test_pipeline.py` で足りる）
- 入力文書：TXT / DOCX / PDF / Markdown（MD はプレーンテキスト扱い。OCR は非_goal）。実行中ネットワークアクセスなし（D11）
- 成果物は `workspace/runs/{run_id}/` 配下にのみ保存（git-ignored）

## 1. Run 初期化（INGESTING）

1. `run_id` = `RUN-YYYYMMDD-NNN`（ユーザー指定優先）
2. `mkdir -p workspace/runs/<rid>/{logs,rules,review,cqs,terminology,ontology,sparql,validation,fidelity,report}`
3. manifest 作成：`new_manifest(run_id)` → `<run>/manifest.json`（state=INGESTING）
4. バックアップ：`manifest.json` → `logs/manifest-init.json`（以降、状態変更操作の前に毎回バックアップ）

## 2. 取り込み（INGESTING → EXTRACTING_RULES）

- DOCX：`uv run python scripts/ingest/extract_docx.py <doc> <run>/source.txt`／PDF：`extract_pdf.py`／TXT・Markdown（MD）：そのまま使用（MD はプレーンテキストとして扱う）
- 正規化（全工程共通入力）：`uv run python scripts/ingest/normalize_text.py <run>/source.txt <run>/source-normalized.txt`
- `RunMachine(m).stage_complete()` → `m.save()`（EXTRACTING_RULES）

## 3. Review Triage（EXTRACTING_RULES → AWAITING_APPROVAL、唯一の人間ゲート）

ルール抽出結果から「人間が判断すべき意味的な不確実性」だけを選別する工程。確認しなくてよい事項は未規定として安全に扱う。

1. `uv run python scripts/review_triage.py <run>` — `rules/rules.json` の分類（CONFIRMED/AMBIGUOUS/INFERRED）と構造化曖昧性（impact・required_for_design・resolution）から `review/review.json` を生成（`schemas/review.schema.json` 適合。NEEDS_REVIEW 項目には判断質問が付く）
2. 選別基準（スクリプト内置）: 未解決（`resolution: null`）かつ `impact: high` または `required_for_design: true` の曖昧性だけ人間に提示する。CONFIRMED ルールは要約として提示し、ユーザーが全体を承認できるようにする
3. ユーザーへの提示: NEEDS_REVIEW 項目ごとに「ルール要約＋判断質問＋解釈肢」。同一の問いが複数項目に現れる場合は提示時に統合する
4. 裁定の記録: 各項目の `resolution`（解釈の裁定）と `resolution_status`（RESOLVED / UNSPECIFIED）を `review/review.json` に書き戻す。ユーザーが制約を設けない判断をした場合は `"UNSPECIFIED"`（下流は制約を付与しない）
5. `RunMachine(m).approve()` → `m.save()`（GENERATING_CQ）。承認記録は `logs/approval.txt` へ
6. `rules/rules.json` の各 `ambiguities.resolution` も裁定結果で埋める（下流エージェントが参照できる状態にする）
7. ヘッドレス実行（プロキシ承認）: 起動プロンプトでオペレーターが事前にプロキシ承認を明示した場合に限り、各項目の `resolution` と `resolution_status` を `UNSPECIFIED` として記録し、`logs/approval.txt` に承認記録を残す。この指示がない場合は代理承認を捏造せず、人間ゲートで停止する

## 4. 段階ループ（全工程共通プロトコル）

1. **discovery**：manifest を読み、期待状態であることを確認（不一致なら停止・報告）
2. **起動**：`subagent(agent=<agent>, task=<prompt本文＋インラインフィールド>)`。codemode 経由では `async:true` ＋ pi-subagents の artifact ディレクトリ（`subagent-artifacts/<runId>_*.md`）をポーリング
3. **インラインフィールド**（工程入力は task packet にそのまま貼付 — 子エージェントはファイルも prompt も自動読み込みしない）：

   | 状態 | agent | prompt | インライン入力 |
   |---|---|---|---|
   | EXTRACTING_RULES | rule-analyst | extract-rules.md | source_text |
   | GENERATING_CQ | cq-designer | generate-cq.md | rules（承認済み・裁定込み） |
   | DEFINING_TERMS | ontology-engineer | define-terms.md | source_text + rules + cqs |
   | DESIGNING_ONTOLOGY | ontology-engineer | design-ontology.md | rules + cqs + glossary |
   | AUDITING_FIDELITY | fidelity-auditor | audit-fidelity.md | run_id + rules + source_text + assertions + ontology_ttl |
   | GENERATING_SPARQL | query-engineer | generate-sparql.md | cqs（knowledge_scope 込み） + ontology_ttl |
   | REPAIRING（診断） | validation-analyst | analyze-errors.md | validation report + rules + cqs + assertions + ttl + queries |
   | REPAIRING（修復） | **診断の `repair.agent`**（原因別ルーティング §5・監査修復 §7） | 修復指示（failure オブジェクトの repair ブロック） | 対象成果物＋invariants |

   AUDITING_FIDELITY 通過 → manifest に `ontology_freeze` を記録（オントロジーの意味的確定）→ GENERATING_SPARQL へ。確定後の公理変更は禁止（§5・§7）。

4. **返答処理**：返答を `<run>/logs/agent-reply-<stage>.txt` へ保存 → **トップレベルキー・ゲート**（契約外キーは strip＋ログ。黙って許容しない）→ `scripts/extract_reply.py` で JSON 抽出。コードフェンスで包まれた返答は JSON-only 契約違反であり、`scripts/extract_reply.py` でフェンスを剥がして `logs/fence-stripped-<stage>.txt` に記録してから処理する（黙って許容しない）
5. **schema 検証（ゲート）**：`uv run python scripts/validate_artifact.py schemas/<x>.schema.json <instance>` — exit 0 必須。出力は `logs/validate-<stage>.txt` へ tee
6. **工程別ゲート**：DESIGNING_ONTOLOGY → `scripts/check_provenance.py` ＋ `scripts/rdf/check_vocabulary.py`／GENERATING_SPARQL → `scripts/rdf/parse_turtle.py` ＋ `check_sparql.py`（knowledge_scope 整合を含む）／VALIDATING → §5
7. **遷移＋保存**：`RunMachine(m).<method>()` → `m.save(<run>/manifest.json)`（API は §6）
8. **artifacts 記録**：各成果物のパスを `manifest.artifacts` に記録
9. **証拠**：全 script 出力を tee で `<run>/logs/` へ保存

### GENERATING_SPARQL での knowledge_scope 除外

- `knowledge_scope: "ABox"` または `requires_instance_data: true` のCQは検証対象から除外される（TBox専用グラフでは必ず空結果になる）。query-engineer は `excluded_cqs` として報告し、Orchestrator は `logs/excluded-cqs.txt` に記録する。
- 除外CQの救済（TBoxへの再設計）が必要なら、別イテレーションで cq-designer に再設計を依頼する。

## 5. 検証・診断・修復ループ（VALIDATING ↔ REPAIRING）

### 検証（統一レポートへの統合）

各検証器は共通形式の結果エントリ（`validation.schema.json` の results）を出力し、Orchestrator が Python で統合する（LLM に統合させない）：

1. `scripts/rdf/validate_shacl.py <run> <NN>` — SHACL（`validation/iteration-<NN>/shacl.json`）
2. `scripts/rdf/execute_sparql.py <run> <NN>` — SPARQL実行＋期待結果アサーション（`sparql.json`）
3. 毎イテレーション必須: `scripts/rdf/parse_turtle.py --json` / `scripts/rdf/check_sparql.py --json` / `scripts/check_provenance.py --json` / `scripts/rdf/check_vocabulary.py --json` を `validation/iteration-<NN>/` 配下に出力する（`validate_shacl.py`・`execute_sparql.py` と並べて `collect_validation.py` の前に実行する。`check_sparql.py --json` は常に `--json` ファイルを書き出す）
4. `scripts/reporting/collect_validation.py <run> <NN> [--final]` — `validation/iteration-<NN>/validation.json` を生成（成功時のみ `validation/final/` へ snapshot）

**OWL 論理整合性は未検査**（Reasoner 未導入。依存追加はユーザー承認が必要 — 設計書 §8 の拡張ポイント）。レポートでは「RDF構文妥当 / SHACL適合 / OWL整合性未検査 / CQ検証 / Fidelity Audit」を区別して報告する。

### 成功・失敗の分岐

- 成功（collect exit 0）→ `stage_complete()` → COMPLETED（オントロジーは監査済み・凍結済みなので再監査しない）
- 失敗 → `validation_failed(failure_id)` → REPAIRING。`retry.attempts` は **`repair_complete()` 時に加算**される（validation_failed 時ではない）。上限到達は状態機械が NEEDS_REVIEW へ路由

### 診断と原因別ルーティング

1. validation-analyst（analyze-errors.md）が統一律レポートを診断し、`failures.json`（`schemas/failure.schema.json` 適合）を返す：検証結果の分類 → 根本原因（8分類＋UNKNOWN/MULTIPLE_CAUSES）→ 修正対象（ID指定）→ 修正担当 → 最小パッチ指示（scope＋invariants）→ 回帰検証項目
2. Orchestrator は `repair.agent` に従って修復をルーティングする（Ontology Engineer への固定委譲はしない）：

   | 根本原因 | 修復担当 |
   |---|---|
   | `SOURCE_ISSUE` | rule-analyst（取り込みは orchestrator） |
   | `RULE_ISSUE` | rule-analyst |
   | `CQ_ISSUE` | cq-designer |
   | `TERMINOLOGY_ISSUE` / `ONTOLOGY_ISSUE` | ontology-engineer |
   | `SHACL_ISSUE` | validation-analyst が提案（Shape はリポジトリ・テンプレ。適用は Orchestrator/ユーザー経由） |
   | `SPARQL_ISSUE` | query-engineer |
   | `VALIDATION_INFRA_ISSUE` | orchestrator（Python/スクリプトの障害として切り分け） |
   | `UNKNOWN` / `MULTIPLE_CAUSES` | human（NEEDS_REVIEW へ） |

3. **オントロジー凍結（GENERATING_SPARQL 以降）後の検証失敗で公理変更を要する診断（`ONTOLOGY_ISSUE` / `TERMINOLOGY_ISSUE`）は、修復せず NEEDS_REVIEW へ路由する。** 凍結後の公理変更要求は設計監査の不足の信号であり、黙ってオントロジーを直してクエリカスケードを再現してはならない
4. 修復指示は該当エージェントの task packet に `repair` ブロック（instruction・scope・invariants・regression_tests）をインライン化する。エージェントは `minimal-repair` スキル（`.pi/skills/minimal-repair/SKILL.md`）に従い、指定対象のみをパッチ単位で修正する。**成果物全体の再生成は禁止**。公理・オントロジー修復では design-ontology の `{assertions, ttl}` 全体返答形式を要求せず、`minimal-repair` のパッチ契約でのみ受け取る。修復サブエージェントは `contact_supervisor` を使ってはいけない。判断できない場合は判断可能な部分を含むパッチJSONを返すか、Orchestrator へ失敗を報告して NEEDS_REVIEW 経路に渡し、質問で停滞させない。修復指示（`repair.instruction`）には finding の `detail` と出典行の引用のみを含める。存在しないプロパティ名・クラス名や具体的な公理設計を指示に書き込まない。対象成果物にまだ存在しない構成要素（クラス・プロパティ・公理）を指示する場合は、指示内に `ONTOLOGY_DESIGN` の根拠（設計上の理由）を明示する。修復返答が指示リストを超えて公理を追加している場合は、差分検査ゲートで受け入れる前に1回差し戻す。

### 修復の権威的ゲート（差分検査）

- パッチ適用（公理修復）: 修復前スナップショットを取った後、Orchestrator が `uv run python scripts/apply_repair.py <run> <patch.json>` でパッチを台帳へマージし（`ttl` 指定時のみTTLを置換）、その後 schema検証・`scripts/rdf/parse_turtle.py`（TTLの構造検証）・`check_provenance.py`・`check_repair_diff.py` の各ゲートを通す
- `uv run python scripts/check_repair_diff.py <pre_dir> <post_dir> <diagnosis.json>` — 修復前スナップショットと修復後を比較し、指定対象以外の成果物・公理が変化していないかを検査する（target ID検査・non-target diff検査・対象外公理の保持）
- 公理の意味が変わる場合は新しい AX-ID を発行してよいが、対象外 AX-ID の消失は失敗
- 望ましくは pristine との byte-identical（対象外部分）。pristine 比 AX-ID 集合保持＋assertion 数一致も維持
- 検査通過後 `repair_complete()` → 再検証（`validate_shacl.py <run> <NN+1>` 等）→ 成功なら COMPLETED へ

### 修復ループの停止条件（回数以外）

- 同一 `failure_id` が3回目は `validation_failed(failure_id)` が NEEDS_REVIEW へ路由（同じ失敗の反復に同じ修正を再試行しない）
- 修正前後で検証結果が改善しない場合：診断をやり直す（validation-analyst を再実行）
- 新たな失敗が発生した場合：元の原因と新しい原因を分けて診断する
- 変更範囲が拡大する場合（scope が DEPENDENCY_CHAIN 以外から拡大）：修正計画を再承認する
- 根本原因が特定できない場合（UNKNOWN）：NEEDS_REVIEW へ移行

## 6. 状態機械 API（scripts/state/state_machine.py）

- 13状態：INGESTING → EXTRACTING_RULES → AWAITING_APPROVAL → GENERATING_CQ → DEFINING_TERMS → DESIGNING_ONTOLOGY → AUDITING_FIDELITY ↔ REPAIRING →（`ontology_freeze` 記録）→ GENERATING_SPARQL → VALIDATING ↔ REPAIRING → COMPLETED（＋FAILED / NEEDS_REVIEW）。オントロジーの意味的確定（監査通過）をクエリ生成の前提にする
- `RunMachine(manifest)` メソッド：
  - `stage_complete()` — 通常前進（_NEXT_STAGE 経由）
  - `approve()` — AWAITING_APPROVAL → GENERATING_CQ（人間承認の通路人。manifest の `approval.status=approved` と `approved_at` を記録する。この状態から `stage_complete()` は GateBlockedError）
  - `validation_failed(failure_id=None)` — VALIDATING → REPAIRING。`failure_id` 指定時は `retry.failures[failure_id]` を加算し、3回目以上で NEEDS_REVIEW へ路由
  - `repair_complete()` — REPAIRING → `retry.context` に従う：validation なら VALIDATING、audit / design なら AUDITING_FIDELITY（**validation / design の場合はここで `retry.attempts` を加算する**。audit の場合は加算せず `retry.audit_attempts` を加算し context をクリアする）
  - `audit_failed(finding_id=None)` — AUDITING_FIDELITY → REPAIRING（`retry.context=audit`）。`retry.audit_attempts` が `max_audit_attempts`（2）到達または同一 finding_id の3回目以上で NEEDS_REVIEW へ路由（§7）
  - `fail_unrecoverable()` — → FAILED
  - `save(path)` — manifest 永続化
- AWAITING_APPROVAL は計画内の唯一の人間ゲート：Review Triage（§3）の NEEDS_REVIEW 項目を提示 → ユーザー承認 → `approve()` ＋承認記録を `logs/approval.txt` へ

## 7. 監査と監査修復ループ（AUDITING_FIDELITY ↔ REPAIRING）

- fidelity-auditor は **fresh context** で実行 → `fidelity/fidelity.json`（`{passed, findings}`。各 finding は `finding_id`（FID-NNN）と `affected_artifact` を持つ）。監査人の `finding_id` はラウンドごとに採番されるため、Orchestrator は永続化前にラウンドを跨いで全域連番（`FID-001`, `FID-002`, …）に振り直して `fidelity/fidelity.json` に保存する
- `passed=true` → `stage_complete()` → GENERATING_SPARQL。manifest に `ontology_freeze` を記録してオントロジーの意味的確定（FROZEN）とする。以降の公理変更は禁止（§5 の凍結規則・§7 の停止条件）
- `passed=false` → 監査修復ループ：
  1. `uv run python scripts/triage_fidelity.py <run> <NN>` — findings を kind→agent の決定論的な表で修復指示へルーティング → `fidelity/repair-<NN>/failures.json`（`FIDELITY_VIOLATION`・`failure.schema.json` 適合）。表にない kind は `human` 路由

     | finding kind | 修復担当 |
     |---|---|
     | 意味系（missing_rule / missing_exception / coverage_gap / semantic_* / unsupported_* / over_generalization / contradiction） | ontology-engineer |
     | `evidence_gap` | orchestrator（`check_provenance.py` で切り分け） |
     | 未知の kind | human（NEEDS_REVIEW へ） |

  2. `audit_failed(<そのラウンドの最初の finding_id>)` → REPAIRING（`retry.context=audit`）。finding_id は永続化時の全域連番で渡す
  3. §5 と同じ修復プロトコル：`repair.agent` へ repair ブロックをインライン化・`minimal-repair` 準拠（`contact_supervisor` 使用禁止を含む）・成果物全体の再生成禁止 → スナップショット後に `uv run python scripts/apply_repair.py <run> <patch.json>` でパッチを適用（全体返答形式は要求しない）→ `check_repair_diff.py` の差分検査ゲート。修復指示は §5 の規律（finding `detail` と出典行のみ引用し、存在しないプロパティ名・クラス名や公理設計を処方しない。成果物にない構成要素には `ONTOLOGY_DESIGN` 根拠を指示内に明示する）に従い、指示リストを超えた公理追加の返答は差分ゲート前に1回差し戻す
  4. `repair_complete()` → 再監査 AUDITING_FIDELITY（fresh context）。公理変更に対する構造検証は修復ゲート（schema検証・`parse_turtle.py`・`check_provenance.py`・`check_repair_diff.py`）が担う。SPARQL はまだ生成されていないため VALIDATING は経由しない（クエリカスケードの構造的排除）
- 停止条件：監査修復上限2回（`retry.audit_attempts`・検証修復の `retry.attempts` とは別予算）、同一 `finding_id` の3回目反復（`retry.failures`）、`human` 路由 → いずれも NEEDS_REVIEW
- NEEDS_REVIEW では findings と選択肢（(a) 文書化済み限界として受容・クローズ／(b) 修復スライスを指示）を提示してユーザー裁定を待ち、`logs/needs-review-resolution.txt` に記録
- admin closure：状態機械に close 遷移なし → manifest は NEEDS_REVIEW のまま据え置き、`report.md` は生成されたまま（手動編集しない）

## 8. 報告と再現性

- `uv run python scripts/reporting/generate_report.py <run>` → `report/report.md`（status・rules↔公理表・公理↔根拠表・検証/監査所見・review 集計・OWL整合性未検査の明示）
- `uv run python scripts/reporting/fingerprint.py <run> [--model <model>]` — 成果物ハッシュと実行環境を `logs/fingerprint.json` へ記録（再現性・監査可能性）。`generate_report.py` の後に実行し、`report/report.md` を指紋に含める
- COMPLETED / NEEDS_REVIEW のいずれでも実行可能。レポート可読性は人間承認項目

## 9. 停止条件（Orchestrator は独断で進めない）

- AWAITING_APPROVAL：ユーザー承認を待つ
- NEEDS_REVIEW：ユーザー裁定を待つ
- schema 検証失敗・ゲート証拠の欠落・attempts 上限超過（検証 `retry.attempts`・監査 `retry.audit_attempts`）・同一 failure_id / finding_id の反復上限：停止して報告
- push / merge / PR / branch 削除は常にユーザーのみ
