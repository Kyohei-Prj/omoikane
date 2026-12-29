---
description: 業務文書でオントロジー作成フローを live 実行する
argument-hint: "<document> [run_id]"
---

Orchestrator エントリポイント：業務文書でオントロジー作成フローを live 実行する（pipeline-orchestration skill に準拠）

あなたは Orchestrator です。ユーザー指定の業務文書に対してオントロジーパイプラインを live 実行します。

## 入力

- 文書パス（TXT / DOCX / PDF / Markdown）— 第1引数 `$1`。Markdown はプレーンテキストとして扱う（TXT と同じ経路）。空なら文書を聞いてから開始する
- run_id — 第2引数 `$2`。空なら `RUN-YYYYMMDD-NNN`（当日日付＋連番）を採番する

## 実行

`.pi/skills/pipeline-orchestration/SKILL.md` の手順に正確に従う：

1. Run 初期化（ディレクトリ一式＋manifest＋初回バックアップ）
2. 取り込み（extract_docx / extract_pdf → normalize_text → source-normalized.txt）
3. 段階ループ：rule-analyst →（Review Triage：`review_triage.py` で確認項目を選別 → 人間ゲート：`approve()`＋`review/review.json` への裁定記録）→ cq-designer → ontology-engineer（用語）→ ontology-engineer（オントロジー設計＋provenance ゲート）→ fidelity-auditor（fresh context。失敗時は `triage_fidelity.py` で修復指示へルーティング → 最小パッチ修復 → `check_repair_diff.py` 差分検査 → 再監査。通過時は manifest に `ontology_freeze` を記録しオントロジーを確定）→ query-engineer（`knowledge_scope` でABox CQを除外＋parse_turtle / check_sparql ゲート。オントロジー確定後のみ起動）→ 検証（validate_shacl / execute_sparql → `collect_validation.py` で統合。失敗時は analyze-errors で診断 → 原因別にルーティング → 最小パッチ修復 → `check_repair_diff.py` で差分検査。凍結後の公理変更を要する診断は NEEDS_REVIEW へ）
4. 報告（generate_report.py → fingerprint.py → report/report.md を指紋に含める）

ヘッドレス実行時は pi を `--mode json` で起動し、イベントを `<run>/logs/pi-events.jsonl` に保存する。完了を待つ前に進捗を観測可能にする。

各工程で：prompt 本文＋インライン入力を task packet にして subagent 起動 → 返答を `logs/agent-reply-<stage>.txt` 保存 → トップレベルキー・ゲート → schema 検証（exit 0 ゲート）→ 状態遷移（`scripts/state/state_machine.py`）→ artifacts 記録 → 証拠を `logs/` へ tee。

## 停止条件

- Review Triage（AWAITING_APPROVAL）：NEEDS_REVIEW 項目の判断質問を提示してユーザー承認を待つ
- NEEDS_REVIEW：findings・diagnosis（UNKNOWN / MULTIPLE_CAUSES）と選択肢（受容 / 修復指示）を提示して裁定を待つ
- schema 検証失敗・ゲート証拠欠落・attempts 上限超過（検証 `retry.attempts`・監査 `retry.audit_attempts` 上限2回）・同一 failure_id / finding_id の反復（3回目）：停止して報告

## 制約

- push / merge / PR / branch 削除はユーザーのみ
- 実行中ネットワークアクセスなし。成果物は `workspace/runs/{run_id}/` 配下にのみ保存
- agent 返答・検証結果を捏造しない（証拠＝script exit code＋保存済みログ）
- 修復は `repair.agent` / `repair.scope` / `repair.invariants` に従った限定指示のみ。成果物全体の再生成はさせない
- 公理修復の返答は `minimal-repair` のパッチ契約（`upsert_axioms` / `remove_axiom_ids` / 任意の `ttl`）のみとし、全体返答形式は要求しない。スナップショット後に `scripts/apply_repair.py <run> <patch.json>` で適用してからゲートを通す
