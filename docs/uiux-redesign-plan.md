# UI/UX再設計 実施計画

`docs/redesign-uiux.md`（Knowledge Modeling Studio仕様）を実施計画に落としたもの。
対象リポジトリの現行実装（Run中心のWebコンソール、13状態manifestパイプライン）の上に、仕様書の画面を段階的に重ねる。

## 基本方針

- パイプライン本体（状態機械・JSON Schema・決定論的gate・Python検証）は変更しない。仕様書「必ず守ること」2番。
- 状態変更の入口は `transition.py` のまま維持する。Webサーバはmanifestを書き換えない。
- 既存APIとCLIは互換を保つ。旧コンソールは `/console` として併用し、新UIがパリティを得たU9で削除した。
- フロントエンドは React + TSX。`bun build` でバンドルし、ビルドツール（Vite等）は追加しない。

## 実装ユニット

| Unit | 内容 | 仕様書の対応 | 状態 |
| --- | --- | --- | --- |
| U0 | 本計画文書・データモデル定義 | §12.2 | 完了 |
| U1 | 基盤: デザインシステム、共通レイアウト（サイドバー・ルーター）、Project データモデルとAPI、ホーム | Phase 1 | 完了 |
| U2 | 新規プロジェクト作成ウィザード（3ステップ） | 画面02 | 完了 |
| U3 | Runワークスペース（業務用語の進捗表示・初期レビュー・完了サマリー） | 画面03〜05 | 完了 |
| U4 | Issue Center（fidelity/validation所見のIssue化、一覧・詳細・原文根拠） | Phase 3〜4 | 完了 |
| U5 | AI修正＋ChangeSet（既存chat/apply-revisionの拡張、差分承認） | Phase 5 | 完了 |
| U6 | 検証＋Version確定（再検証、Versionスナップショット・比較・復元） | Phase 6 | 完了 |
| U7 | 外部TTLインポート（比較モード→Issue化） | Phase 8 | 完了 |
| U8 | チャットUI統合（RunワークスペースへのAIチャット） | Phase 5 | 完了 |
| U9 | 成果物閲覧タブと旧コンソール削除 | Phase 4〜5 | 完了 |
| U10 | 原文の選択範囲からのIssue作成 | Phase 4 | 完了 |
| U11 | 設定画面（モデル・API接続先・実行設定の保存とCLIフラグ転送） | §1.1 設定 | 完了 |
| U12 | Issue の APPLIED / VERIFIED 自動遷移（ChangeSet連動） | Phase 6 | 完了 |
| U13 | 外部TTLの意味的差分分析（LLM、保存型） | Phase 8 | 完了 |

## データモデル（U0で確定）

### Project

保存先: `workspace/projects/PROJ-YYYYMMDD-NNN/project.json`

```json
{
  "project_id": "PROJ-20261228-001",
  "name": "受発注管理",
  "description": "業務領域の説明（任意）",
  "documents": ["業務規程.pdf"],
  "run_ids": ["RUN-20261228-004"],
  "created_at": "2026-12-28T00:00:00.000Z"
}
```

不変条件:

- Runの所属は project.json が単一の真実。manifest には project_id を持たせない（manifestスキーマとPython状態ツールへの波及を避ける）。
- Project は Run を1つ以上持つ。Runは複数Projectに属さない。
- 確定済み成果物（Runディレクトリ）はProject操作では変更しない。

### 既存モデルとの関係

Run・成果物・レビュー・チャット提案は現行のまま。仕様書の Issue / ChangeSet / Version / ExternalImport は U4〜U7 で同じ流儀（Run/Project配下のJSONファイル）で追加する。

## API契約（U1〜U2で追加）

| メソッド・パス | 内容 |
| --- | --- |
| GET /api/projects | プロジェクト一覧（各Runのステータス付き、新しい順） |
| POST /api/projects | `{name, description?, filename, contentBase64, thinking?}` → ProjectとRunを作成し実行開始。`{projectId, runId}` |
| GET /api/projects/:projectId | Project詳細。Run一覧＋直近Runの成果物カウント（rules/cqs/glossary/assertions数、validation/fidelity合否） |

既存API（/api/runs、artifact、approve、chat等）は変更しない。

## 画面構成（U1〜U3）

```text
新UI（React, ハッシュルーター） [1]
├── #/ ホーム [1a] ← プロジェクトカード、未所属Run、新規作成CTA
├── #/projects [1b] ← プロジェクト一覧
├── #/projects/new [1c] ← ウィザード（U2）: 文書投入 → 生成設定 → 確認
├── #/projects/:id [1d] ← プロジェクト概要（U2）: カウント・Run一覧
└── #/runs/:runId [1e] ← Runワークスペース（U3）: 進捗・レビュー・完了サマリー・成果物
```

サイドバーは仕様書§1.1のナビから実装済みの項目のみ表示する。未実装項目のダミーリンクは置かない（「必ず守ること」11番）。

### Runワークスペースの工程表示

13状態をそのまま見せず、仕様書画面04の業務用語ラベルに変換する（対応表は既存 `STATE_LABELS` を流用・拡張）。

### 初期レビュー（画面03）

- 主アクションは「回答して次へ進む」。全件UNSPECIFIED承認は従ボタン。
- 回答は項目単位（review.json の judgment_questions を持つ項目に1行ずつ）。空欄・"unspecified" は UNSPECIFIED として保存される（既存 `applyAnswer` の挙動）。
- 既存の `POST /api/runs/:id/approve`（stdinパイプ）をそのまま使う。

## デザインシステム（§13）

CSSカスタムプロパティでトークン化する。

| 用途 | 色 |
| --- | --- |
| Primary | Blue |
| AI操作 | Violet |
| Success / Warning / Error | Green / Amber / Red |
| Background | White / Light Gray |
| Border / Text | Neutral Gray / Dark Gray |

状態は色だけで表現せず、ラベルとアイコンを併用する。サイドバー固定240px、メインコンテンツ可変。

## 検証基準（Unitごと）

- U1: `bun run typecheck` と `bun run build:web` が通る。サーバ起動後、`GET /` が新UI、`GET /console` が旧UI、`GET /api/projects` が `[]`。ブラウザでホームの空状態が表示される。
- U2: `POST /api/projects` が project.json・upload・Run作成を実行し201を返す。ウィザードで実ファイルから作成できる。ホームとプロジェクト一覧にカードが出る。
- U3: 既存の COMPLETED / NEEDS_REVIEW Run をブラウザで開き、進捗・サマリー・レビューUIが実データで描画される。承認操作が review.json に反映される。

## Issue データモデル（U4）

保存先: `workspace/projects/<project_id>/issues/<issue_id>.json`（1 Issue 1 ファイル）

```json
{
  "issue_id": "ISSUE-20261228-005-FID-001",
  "project_id": "PROJ-20261228-001",
  "category": "MISSING_KNOWLEDGE",
  "severity": "high",
  "status": "OPEN",
  "title": "…",
  "description": "…",
  "source": { "kind": "FIDELITY", "ref_id": "FID-001", "run_id": "RUN-20261228-005" },
  "evidence": [{ "run_id": "RUN-20261228-005", "document": "業務規程.md", "citation": "…" }],
  "affected": [{ "kind": "AXIOM", "id": "AX-0050" }],
  "created_at": "…",
  "updated_at": "…",
  "history": [{ "ts": "…", "status": "OPEN", "by": "system" }]
}
```

派生IssueのIDは `ISSUE-<run_idのRUN-を除く>-<ref_id>` とし、Runを跨いでも一意かつ再導出で安定させる。
ユーザー作成は `ISSUE-U-NNN`。

### 分類・重要度の映射（決定論的）

fidelity finding の kind から:

| kind | category | severity |
| --- | --- | --- |
| coverage_gap | MISSING_KNOWLEDGE | high |
| semantic_weakening | INCORRECT_KNOWLEDGE | high |
| over_generalization | INCORRECT_KNOWLEDGE | medium |
| evidence_gap | PROVENANCE_PROBLEM | medium |
| unsupported_axiom | PROVENANCE_PROBLEM | high |

validation の failure_type から（VALIDATION_INFRA_FAILURE は知識問題ではないため導出しない。マッピングできない非PASSED結果と未知のfidelity kindは導出せず、skippedとして数えて取り出しメッセージに表示する）:

| failure_type | category |
| --- | --- |
| CQ_UNANSWERED | UNANSWERABLE_QUESTION |
| SYNTAX_ERROR / STRUCTURE_CONSTRAINT_VIOLATION / COLUMN_MISMATCH / RESULT_TYPE_MISMATCH | STRUCTURAL_PROBLEM |
| FIDELITY_VIOLATION | SOURCE_MISMATCH |
| ASSERTION_FAILED | INCORRECT_KNOWLEDGE |

severity は validation 由来は medium 固定。表はコード内の定数として持ち、変更時はこの表と同期する。

### 根拠のたどり方

fidelity の detail 本文中の `BR-NNN` 参照 → rules.json の evidence_ids → assertions.json の evidence citation → source.txt 内の位置。
原文の前後コンテキストは読み取り時に source.txt から算出し、保存しない（source は不変のため）。

### ステータス

OPEN / INVESTIGATING / NEEDS_DECISION / PROPOSED / APPLIED / VERIFIED / DEFERRED / ACCEPTED。
U4 ではユーザーが手動で変更できる。APPLIED / VERIFIED への自動遷移は U12 で接続済み: ChangeSet に Issue をリンクし、適用（検証成功なら VERIFIED、未成功なら APPLIED）すると状態が進む。Trigger は web apply / Issue リンク / 問題の取り出し（導出）の3箇所。冪等。
再検証で問題が再発した際の再オープンも U6 の範囲。

## ChangeSet（U5）

保存先: `workspace/runs/<run_id>/chat/changesets/CS-<run suffix>-<n>.json` と、同じIDのディレクトリ内の `before/` `after/` スナップショット（成果物ファミリーのコピー）。

- 作成タイミングは提案の終端状態。apply-revision 成功で applied、gate 失敗で failed、却下で rejected。pending のままの提案では作らない。
- `before/` は apply-revision が既に残す `chat/proposals/<PROP>/pre/` をそのままコピーする。failed の場合はリストア後の状態が `after/` になるため差分は空であり、「ロールバック済み」として正直に表示する。
- 検証結果（iteration・passed）は apply-revision の stdout から記録する。
- 差分ビューアは依存なしの LCS 行差分。対象ファイルはファミリーごとの主ファイル（rules.json・cqs.json・glossary.json・ontology.ttl・queries.json）。SPARQL の `.rq` ファイルは差分対象外。
- 承認ゲートは既存の「適用ボタン」そのもの。適用前の prospective diff は作らない（AI パッチを dry-run する機構が現状ないため）。
- 台帳の記録は `cli/chat.ts` の terminal 経路で行う。Web 経由の apply も CLI を subprocess で起動するため、両経路で同じ記録になる。store は `cli/changesets.ts`（パイプライン側の関心）。却下記録だけ Web サーバが行う（却下は Web 限定機能のため）。

## 受け入れテスト矩陣（仕様書§16.2 との対応）

| ID | シナリオ | 検証方式 |
| --- | --- | --- |
| AT-01 | DOCX/文書アップロードで Project と Run が作られる | ウィザード実操作（playwright）で確認。パイプライン起動を伴うためスクリプト外 |
| AT-02 | レビュー項目に回答すると review.json に反映 | 実操作（playwright）で RI-001 RESOLVED を確認。Run が terminal のためスクリプト化できない |
| AT-03 | UNSPECIFIED 承認で未規定が保持される | 実操作で確認（空欄→UNSPECIFIED、他項目も UNSPECIFIED） |
| AT-04 | Run 完了で成果物・検証結果が表示 | Runワークスペースの DOM 確認 |
| AT-05 | Fidelity finding が Issue と原文に紐付く | 受け入れスクリプト（導出の冪等性・Issue 詳細の evidence） |
| AT-06 | 原文から生成物を確認できる | 成果物タブの実操作確認 |
| AT-07 | 自然言語で修正指示→ChangeSet が作られる | 実 LLM 提案で CS-003/005 を確認 |
| AT-08 | 修正を却下すると成果物不変 | 却下経路は成果物に触れないことをコードとデータで確認 |
| AT-09 | 修正適用で対象成果物だけ更新 | ChangeSet 差分で glossary のみ変化を確認。範囲 enforcement は既存 gate |
| AT-10 | 検証失敗時に Version 確定できない | 受け入れスクリプト（409） |
| AT-11 | 検証成功時に新 Version 確定できる | 受け入れスクリプト＋実操作 |
| AT-12 | 外部 TTL のインポートと構文検証 | 受け入れスクリプト（diff）＋不正 TTL の 400 |
| AT-13 | 外部 TTL 差分の Issue 化 | 受け入れスクリプト＋実操作 |
| AT-14 | 過去 Version の復元 | 実操作（V-002）と受け入れスクリプト（一覧・ファイル） |
| AT-15 | Issue 解決で修正・検証履歴が残る | U12で自動遷移を実装。履歴に `changeset:CS-…` のエントリが残る（実データで VERIFIED 遷移を確認） |

スクリプト化できない項目は Run の状態（AWAITING_APPROVAL 等）に依存するため、実操作検証を証跡として残す。

## ナビゲーションの対応（仕様書§1.1 との対応表）

仕様書のサイドバー9項目は、実装した画面へ次のように畳み込んだ。未実装の項目のダミーリンクは置かない。

| 仕様書の項目 | 新UIでの所在 |
| --- | --- |
| ホーム | ホーム（プロジェクトカード・未所属Run） |
| プロジェクト | プロジェクト一覧・詳細・新規作成ウィザード |
| 問題・改善事項 | `#/issues` 一覧・詳細 |
| 業務知識 | Runワークスペースの成果物タブ（原文・ルール・用語・質問） |
| 業務上の質問 | 同上の質問タブ＋回答方法タブ |
| 知識モデル | 同上の知識モデルタブ（公理一覧）＋TTL |
| 変更・バージョン | `#/changes`（ChangeSet・Version・比較・復元） |
| 実行管理 | Runワークスペース（進捗・イベントログ・再開） |
| 設定 | `#/settings`（base URL・モデル・思考レベル・コンテキストウィンドウ・タイムアウト。空欄はCLI既定、サーバ経由でフラグ転送） |

## 保留・未接続項目（隠さないための記録）

| 項目 | 理由 | 扱い |
| --- | --- | --- |
| 生成に関する追加指示 | CLI `run` に指示テキストの引数がない。ダミーUIは禁止 | U2ではフィールドを出さない。CLI対応後に追加 |
| 複数ファイル投入 | 現行パイプラインは単一文書 | U7以降で再検討 |
| ~~詳細設定・設定画面~~ | U11で完了。`workspace/settings.json` に保存し、run/resume/chat/report の spawn にコマンド別许可フラグとして転送 | 空欄はCLI既定。上限回数はパイプライン側固定のため対象外 |
| ~~Issue の APPLIED / VERIFIED 自動遷移~~ | U12で完了。ChangeSet の Issue リンク＋適用状態から決定論的に遷移（検証成功→VERIFIED、未成功→APPLIED） | 手動ステータス変更は従来どおり。DEFERRED / ACCEPTED は自動遷移の対象外 |
| ~~外部TTLの意味的差分~~ | U13で完了。構造差分＋両TTLを `.pi/prompts/import-analyze.md` の契約でLLMに渡し、findingsを `<IMP>.analysis.json` に保存して比較パネルに表示 | 比較先行の原則は維持（自動マージなし）。LLM出力はkind/severityを正規化し、捏造は契約プロンプトで禁止 |
| 原文ハイライトの完全一致 | evidence の citation はLLM生成の引用で、原文と一字一句異なることがある | 詳細画面で一致状態と前後文脈を正直に表示する。一致しない場合は「原文と完全一致しません」と明記し、捏造しない |
| ~~旧コンソールの削除~~ | U9で完了。成果物閲覧・チャット・イベント・DLまで新UIがカバー | 削除済み（`/console` は404） |