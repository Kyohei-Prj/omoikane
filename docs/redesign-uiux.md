# **Knowledge Modeling Studio — UI/UX再設計・Software Factory向け仕様**



統合設計提案

Implementation Brief



## **0. プロジェクトの目的**

本提案は、既存の Ontology Pipeline を、ドメインエキスパートが業務文書から知識モデルを生成し、その品質を確認し、業務上の観点から継続的に改善できるWebアプリケーションへ再設計するための仕様である。

Software Factoryに入力し、画面設計・フロントエンド実装・バックエンド連携・テスト設計まで進められる粒度を目指す。

### **0.1 プロダクトの定義**

**Knowledge Modeling Studio**

業務文書を起点として、業務知識の抽出、知識モデルの生成、根拠の確認、問題の発見、AIとの対話による修正、検証、外部システムでの利用結果のフィードバックまでを一貫して管理するアプリケーション。

単なるオントロジー生成ツールではない。

以下のサイクルを継続的に回すための知識管理・改善環境とする。

**業務文書・外部知識の取り込み**

PDF / DOCX / Markdown / TTL

**AIによる知識モデル生成**

ルール・用語・質問・オントロジー・SPARQL

**根拠確認・品質評価**

原文・業務ルール・CQ・忠実性・検証

**問題・改善事項の発見**

自動検出・人間の判断・外部利用のフィードバック

**ドメインエキスパートとAIによる修正**

自然言語による指示・変更提案・差分確認

**検証・バージョン確定・外部利用**

再検証・エクスポート・GraphRAGなどで活用

継続的な改善サイクル

### **0.2 想定ユーザー**

主要ユーザーはドメインエキスパートであり、オントロジーエンジニアや開発者ではない。

| ユーザー       | 主な目的                  |
| ---------- | --------------------- |
| ドメインエキスパート | 業務知識の正確な反映、問題の指摘、修正判断 |
| レビュー担当者    | 曖昧な業務ルールの判断、未規定事項の承認  |
| 知識モデル管理者   | バージョン管理、品質確認、外部連携     |
| システムオペレーター | パイプラインの実行状況、失敗、再実行の管理 |

UIはドメインエキスパートを最優先に設計する。

ユーザーに要求しない知識：

- OWL 2の仕様
- RDF / Turtleの構文
- クラスやプロパティの設計技法
- SPARQLの記述方法
- SHACLの仕様
- LLMの内部工程やagent構成

これらはシステム内部で扱い、必要な場合のみ詳細表示で提供する。

### **0.3 UXの基本原則**

1. 業務用語を使用し、技術用語を隠蔽する。
2. パイプラインの工程順ではなく、ユーザーの目的に沿って画面を構成する。
3. すべての生成物について、原文・根拠・関連成果物への移動を可能にする。
4. 問題の発見から修正、再検証までを一つの流れで完結させる。
5. 修正の主体はユーザーの業務判断とし、AIは実装・変換・影響分析を担当する。
6. 自動修復できない問題を、自然言語による対話で解決できるようにする。
7. 生成完了を最終状態とせず、外部利用後も改善を継続できるようにする。
8. 変更は必ず追跡可能にし、必要に応じて元の状態に戻せるようにする。

# **1. アプリケーション全体の情報設計**

## **1.1 グローバルナビゲーション**

固定左サイドバーを採用する。

**Knowledge Studio**

**ホーム**

**プロジェクト**

**問題・改善事項**

12

**業務知識**

**業務上の質問**

**知識モデル**

**変更・バージョン**

**実行管理**

**設定**

各メニューの役割：

| メニュー     | 機能               |
| -------- | ---------------- |
| ホーム      | プロジェクト状況、次のアクション |
| プロジェクト   | プロジェクトの作成・選択     |
| 問題・改善事項  | 全Issueの検索・確認・修正  |
| 業務知識     | 原文、ルール、用語の確認     |
| 業務上の質問   | CQの管理と回答可能性の確認   |
| 知識モデル    | オントロジーの閲覧・詳細確認   |
| 変更・バージョン | 変更セット、履歴、比較、復元   |
| 実行管理     | パイプライン、検証、イベントログ |
| 設定       | モデル、API、実行設定     |

## **1.2 情報の階層**

アプリケーション内部では次の階層を採用する。

```plaintext
Knowledge Modeling Studio
  └── Project
       ├── Sources
       ├── Runs
       │    ├── Pipeline Results
       │    └── Initial Review
       ├── Knowledge Model Versions
       │    ├── Business Rules
       │    ├── Terminology
       │    ├── Questions (CQ)
       │    ├── Ontology
       │    └── SPARQL
       ├── Issues
       ├── External Imports
       ├── Change Sets
       ├── Validation Results
       └── Audit History
```

重要な概念の区別：

- Project：業務領域・知識体系を管理する単位。
- Run：AIによる生成・検証処理の実行単位。
- Version：確定した知識モデルのスナップショット。
- Issue：改善すべき問題・確認事項。
- ChangeSet：一連の修正をまとめた単位。

RunとVersionを同一視しないこと。

生成処理の失敗や再実行によって、既存の確定済みVersionが破壊されてはならない。

# **2. エンドツーエンドのユーザーフロー**

アプリケーション全体を以下の7段階で設計する。

| フェーズ      | ユーザーの行動         | システムの動作                   |
| --------- | --------------- | ------------------------- |
| 1. 新規作成   | 業務文書を投入         | Project・Run作成             |
| 2. 初期レビュー | 重要な曖昧点を判断       | Rule抽出・レビュー回答             |
| 3. 自動生成   | 進捗を確認           | CQ・用語・Ontology等生成         |
| 4. 品質確認   | 問題を確認           | Validation・Fidelity Audit |
| 5. 改善     | 業務上の正しい姿を説明     | AIが修正案を作成                 |
| 6. 検証・確定  | 差分を承認           | 再検証・Version作成             |
| 7. 継続改善   | 外部TTLや利用結果を取り込む | Issue追加・比較・修正             |

このフローは一本道ではない。

フェーズ4以降は、Issueの解消、外部モデルの比較、CQの追加などを繰り返せるようにする。

また、外部TTLは生成直後だけでなく、任意のタイミングでインポートできるようにする。

# **3. 画面仕様**

以下をSoftware Factoryで実装する主要画面とする。

## **画面01：ホーム**

**目的：プロジェクトの状況と、ユーザーが次に取るべき行動を提示する。**

[Linear Dashboard Design by Prince Ojakorotu on Dribbble](https://images.openai.com/static-rsc-4/GQDKRpPD8AmXZuCvv46HJ9mWwWZEFqbSG9CfD_BJbK2VpXGfSNX6X35bSg5ok4rmBOcKkfTbEzBSxGYwjm7Yi9B-CPxuCpCPoAB3eGsC__4OuVwtgbkVGX89NlAKo1pvkqw5JXKpkfDXNGWJ1-BdW85gh2I5p0MWvjlDSoAgW48?purpose=inline)

[dribbble.com](https://dribbble.com/shots/20717995-Linear-Dashboard-Design?utm_source=chatgpt.com)

### **レイアウト**

- 左：グローバルナビゲーション
- 上：ページタイトル、検索、新規プロジェクトボタン
- 中央：プロジェクトカード
- 下：要対応Issue、最近の活動、実行状況

### **プロジェクトカードの情報**

| 項目         | 内容       |
| ---------- | -------- |
| プロジェクト名    | 受発注管理    |
| 元文書        | 業務規程.pdf |
| 現在のVersion | v1.3     |
| ルール        | 43件      |
| 用語         | 28件      |
| 公理         | 128件     |
| 未対応Issue   | 5件       |
| 最終更新       | 日時       |

### **主なアクション**

- 新しいプロジェクトを作成
- プロジェクトを開く
- 未対応Issueを確認
- 実行中Runを確認

ホームでは、パイプラインの内部状態よりも「未対応の問題が5件あります」「外部モデルの比較結果を確認してください」といった次の行動を優先する。

## **画面02：新規プロジェクト作成**

**目的：業務文書を投入し、知識モデルの生成を開始する。**

[Canva AI vs UX Pilot](https://images.openai.com/static-rsc-4/m49bYZQjchzy29O_UGgqWgZ0zxZrxRQ37mEsx2mprIMpqtq4q8qai7XfZsy0IdBiJaXZaeLk9z2n9n7hyns7PCS3B8tWP0EmLE_sSFwUAqj87JIU09j9MQmqAum1_hXZc83UWyzb7Cx13bx7hb8FoS6KMzb8__z7am8BLfKJsWk?purpose=inline)

[uxpilot.ai](https://uxpilot.ai/canva-ai?utm_source=chatgpt.com)

### **Step 1：文書を投入**

アップロード対象：

- DOCX
- PDF
- Markdown
- TXT

複数ファイルの投入も可能にする。

入力項目：

| 項目         | 必須  |
| ---------- | --- |
| プロジェクト名    | Yes |
| 業務領域の説明    | No  |
| 業務文書       | Yes |
| 生成に関する追加指示 | No  |

業務領域の説明例：

「企業間取引における受注、出荷、請求、入金管理に関する業務知識を整理する。」

### **Step 2：生成設定**

基本設定は自動にする。

詳細設定は折りたたみ式で提供する。

- LLMモデル
- API接続先
- 最大検証回数
- 最大修復回数
- その他の生成オプション

### **Step 3：確認・生成**

投入文書と設定を確認し、「生成を開始」を押す。

生成開始後はプロジェクトのワークスペースに遷移する。

### **受け入れ条件**

- ドラッグ＆ドロップとファイル選択の両方に対応する。
- ファイル形式とサイズを検証する。
- アップロード失敗時に理由を表示する。
- 生成中にページを離れてもRunが継続する。
- 既存プロジェクトに文書を追加する操作も将来的に拡張できる設計にする。

## **画面03：初期レビュー**

**目的：AIが判断できない業務上の曖昧点について、必要な判断だけをユーザーから取得する。**

[AI Show Highlight for Accurate Document Information Extraction - v500 Systems](https://images.openai.com/static-rsc-4/JS_cHZdLf_imsOGxCNurPRvIfeDgcHdZYUV4oz8Ok2RVVR1YeRKZneYov0XHswZFi7I8ZoaR10voMp-ePY7kk4AsBwEWLxgR9Xe3FRS3PHO3t7lW4clw8656MTE3AVzMVzYBFnk5RNO4kUFTOK-1J5MvqUHn4rxxyLXIGrEXCLo?purpose=inline)

[v500.com](https://www.v500.com/services/show-highlights/?utm_source=chatgpt.com)

現在の `review_triage.py` の機能を活用する。

### **表示する情報**

- 判断が必要な内容
- 問題となっている理由
- 原文の引用
- 文書の位置
- AIが提示する解釈候補
- その他の回答

### **回答方法**

各項目について次の選択肢を提供する。

1. 提示された解釈を選択
2. 自分の言葉で説明
3. 未規定として承認

未規定は `UNSPECIFIED` として保存する。

### **重要なUX**

全件を一括して未規定承認する機能は残す。ただし、主ボタンにしない。

主アクションは「回答して次へ進む」とする。

回答の途中保存、未回答件数の表示、原文へのジャンプを必須とする。

## **画面04：パイプライン実行**

**目的：生成処理の進捗と、ユーザーの対応が必要な状態を分かりやすく表示する。**

[AI Governance and Control for Enterprise Work | Yeeflow](https://images.openai.com/static-rsc-4/0LJeYqJCPoID93Qv_PnSWnIDCu7auY_TwXUmwXrjw3DDCcuZ8AdoeJ-rsdIu_LCtZ2x1yWlJ9v6RJolDTUqNs95miUIY5q1wOMgB3MZNn-2EQ5qWyoneEZ2j9pHIOrZo7ppLrTDKuybOemqLs_AxKQCbTQvavIrml861r7BNhmY?purpose=inline)

[yeeflow.com](https://www.yeeflow.com/ai-governance?utm_source=chatgpt.com)

### **画面構成**

上部：

- プロジェクト名
- Run ID（詳細情報として）
- 実行状態
- 開始日時
- 処理進捗

中央：

| 表示する工程             | ユーザー向け表示         |
| ------------------ | ---------------- |
| INGESTING          | 文書を読み込んでいます      |
| EXTRACTING_RULES   | 業務ルールを抽出しています    |
| AWAITING_APPROVAL  | 業務上の判断を確認しています   |
| GENERATING_CQ      | 業務上の質問を整理しています   |
| DEFINING_TERMS     | 用語を定義しています       |
| DESIGNING_ONTOLOGY | 知識モデルを構築しています    |
| GENERATING_SPARQL  | 質問への回答方法を生成しています |
| VALIDATING         | 知識モデルを検証しています    |
| REPAIRING          | 検出された問題を修復しています  |
| AUDITING_FIDELITY  | 原文との整合性を確認しています  |
| COMPLETED          | 生成が完了しました        |

実際の13状態機械は変更せず、UIでユーザー向けの工程名に変換する。

### **状態ごとの表示**

- RUNNING：現在の工程と進捗を表示。
- AWAITING_APPROVAL：初期レビュー画面に誘導。
- NEEDS_REVIEW：対応が必要な問題を表示。
- FAILED：失敗理由、ログ、再実行可能性を表示。
- COMPLETED：知識モデルの確認画面に誘導。

イベントログは通常表示しない。必要な場合に展開する。

## **画面05：生成完了・プロジェクト概要**

**目的：生成された知識モデルの全体像と、残っている改善事項を把握する。**

[senia. — Weniger suchen. Mehr steuern.](https://images.openai.com/static-rsc-4/c07mWJP6P0Bgq9dofep4_27aTmmLiR5szd7gGqCZk1It60eVyXdmMGOxZY9Lki725u-4pVZJCCu4OQU4D7HWq1C3AALTnOeWeHBIlszge35e-b4M7ZBxOCRenD2z1UGT2NacM0lkLUsZlxz2le8XYNwhj4LaNISxGJ-aUysOEgQ?purpose=inline)

[senia.digital](https://senia.digital/?utm_source=chatgpt.com)

生成完了後は、単に「成功」と表示するのではなく、生成物と品質を要約する。

### **表示項目**

- 業務ルール数
- 用語数
- 業務上の質問数
- オントロジーのクラス数
- プロパティ数
- 公理数
- 検証結果
- 忠実性監査結果
- 未対応Issue数
- 出典追跡可能性

### **主アクション**

- 問題・改善事項を確認
- 業務上の質問をテスト
- 知識モデルを確認
- 外部TTLを取り込む
- エクスポート



重要

&#x20;生成が完了していても、品質上の問題が残っている場合は、その事実を明示する。



`COMPLETED` はパイプラインの完了を意味し、業務知識が完全であることを保証する状態ではない。

また、`NEEDS_REVIEW` のRunでも、確定済みの成果物がある場合は部分的に閲覧できるようにする。

# **4. 中核機能：Issue Center**

## **4.1 Issueの共通モデル**

CQ、Fidelity Audit、Validation、外部GraphRAG、ユーザーの指摘などを、共通のIssueとして管理する。

### **Issueの分類**

| 分類                    | 内容             |
| --------------------- | -------------- |
| MISSING_KNOWLEDGE     | 必要な知識が不足       |
| INCORRECT_KNOWLEDGE   | 知識の内容が誤っている    |
| AMBIGUOUS_KNOWLEDGE   | 解釈が曖昧          |
| SOURCE_MISMATCH       | 原文と知識モデルの不整合   |
| UNANSWERABLE_QUESTION | 業務上の質問に回答できない  |
| STRUCTURAL_PROBLEM    | モデルの構造上の問題     |
| EXTERNAL_FINDING      | 外部システムで発見された問題 |
| PROVENANCE_PROBLEM    | 根拠が不明・不適切      |

これらはUI向けの分類であり、既存のfailure schemaや診断コードをそのまま置き換えるものではない。

元の検出結果を保持し、Issue分類にマッピングする。

## **4.2 Issueのステータス**

1. **Open**

   新しく検出された問題
2. **Investigating**

   原文・関連成果物を確認中
3. **Needs Decision**

   ドメインエキスパートの判断待ち
4. **Proposed**

   AIの修正案が作成された状態
5. **Applied**

   変更が適用された状態
6. **Verified**

   再検証で解決を確認した状態
7. **Deferred / Accepted**

   対応保留または既知の問題として受容

注意点：

- `Applied` と `Verified` は区別する。
- 修正が適用されただけでは問題解決と判定しない。
- `Deferred` は解決済みとは扱わない。
- `Accepted` は意図的に現状を許容する判断として記録する。
- 再検証で問題が再発した場合は、Issueを再オープンする。

## **4.3 Issue一覧画面**

表示項目：

- タイトル
- 業務的な問題の説明
- 発見元
- 重要度
- 関連する原文数
- 関連する生成物数
- ステータス
- 最終更新

フィルター：

- 未対応
- 判断待ち
- 修正提案あり
- 検証待ち
- 外部システム由来
- 発見元
- 重要度

検索はIssueのタイトル・説明・原文・関連成果物を対象とする。

重複検出された問題は統合できるようにし、複数の発見元を1つのIssueに紐付ける。

## **4.4 Issue詳細画面**

[Junior | Your AI powered legal assistant | UseJunior](https://images.openai.com/static-rsc-4/r3xnWvlHbUtTeo1XO00fOSvGcjlvXe5Y0rt8tnypYN3r-wL2rSsLuEh7av7X3vCCQRc0-o9L0DWR0dqpUx1M36BKalHSrX7UW_RIfcmiq3FCC6K1xUyBk5W4fsbJDHBhrZ_ME_qwiq0P0yOBpgIH5mk_QSa0_vX_GTtQxsPUdVQ?purpose=inline)

[usejunior.com](https://usejunior.com/?utm_source=chatgpt.com)

3ペイン構成とする。

| ペイン | 内容                   |
| --- | -------------------- |
| 左   | Issue概要、分類、発見元、影響範囲  |
| 中央  | 原文ビューアー、関連情報、証拠      |
| 右   | AIアシスタント、自然言語入力、変更提案 |

### **左ペイン**

- 問題のタイトル
- 業務的な説明
- 発見元
- 重要度
- ステータス
- 関連Issue
- 関連する知識モデル要素
- 影響範囲

### **中央ペイン**

- 原文の該当箇所
- 前後の文章
- ページ・段落情報
- 引用ハイライト
- 関連する業務ルール
- 関連する質問
- 関連するモデル要素
- 生成元・外部参照元

複数の根拠がある場合は、タブまたはリストで切り替える。

### **右ペイン**

- AIによる問題の要約
- 会話履歴
- 自然言語入力
- 修正指示
- 変更提案の表示
- 修正案の承認・却下

右ペインのAIは、Issueに関連する情報を自動的にコンテキストとして取得する。

ユーザーに公理IDやファイルパスを入力させない。

# **5. 共通トレーサビリティ機能**

本アプリケーションの重要な差別化機能であり、全画面共通の機能として実装する。

## **5.1 トレーサビリティの対象**

| 対象        | 追跡先                  |
| --------- | -------------------- |
| 原文        | 業務ルール、用語、質問、モデル      |
| 業務ルール     | 原文、関連公理、質問           |
| 用語        | 原文、関連ルール、モデル         |
| CQ        | 原文、関連ルール、SPARQL、回答結果 |
| 公理        | 原文、ルール、関連Issue       |
| SPARQL    | CQ、公理、実行結果           |
| Issue     | 原文、生成物、検証結果、外部情報     |
| ChangeSet | 変更対象、Issue、判断、検証結果   |

## **5.2 原文ビューアー**

文書の表示は、PDFやDOCXのプレビューに対応する。

機能：

- ページ移動
- 検索
- テキスト選択
- 該当箇所のハイライト
- 関連する生成物の一覧表示
- 関連Issueの表示
- 原文からの改善事項作成

原文の選択範囲から直接Issueを作成できるようにする。

例えば、ユーザーが原文の一文を選択して「この記述が知識モデルに反映されていない」と指摘すれば、その引用を根拠としたIssueを作成する。

## **5.3 関連性ナビゲーション**

各生成物の詳細に「関連情報」を表示する。

関連情報は、単なるファイルリンクではなく、意味的な関係を辿れるようにする。

例：

```plaintext
業務規程.pdf p.12
  ├─ RULE-024
  │    ├─ TERM-Order
  │    ├─ AX-018
  │    └─ CQ-007
  └─ RULE-025
       ├─ AX-021
       └─ CQ-009
```

この関係は多対多で管理する。

# **6. AI修正ワークフロー**

## **6.1 基本設計**

ユーザーは業務上の正しい状態を自然言語で説明する。

AIはそれを実現するための修正を、構造化された変更セットに変換する。

```plaintext
Issue選択
   ↓
原文・根拠確認
   ↓
ユーザーが業務上の正しい姿を説明
   ↓
AIが関連成果物を調査
   ↓
修正案を生成
   ↓
変更内容・影響範囲を提示
   ↓
ユーザー承認
   ↓
ChangeSet適用
   ↓
Validation / Fidelity Audit / CQ再評価
   ↓
結果確認
   ↓
Verified または Issue再オープン
```

## **6.2 AIへのコンテキスト**

AIは最低限、次の情報を取得する。

- 対象Issue
- 原文と引用
- 関連業務ルール
- 用語定義
- 関連CQ
- 関連公理
- 関連SPARQL
- 現在のモデルVersion
- 既存の検証結果
- 過去の変更履歴
- ユーザーが入力した業務上の判断

AIは不足情報がある場合、追加質問を行う。

回答できない事項について勝手に業務ルールを作らない。

## **6.3 修正提案の表示**

修正案は、技術的な差分と業務的な説明の両方を持つ。

**修正提案の例**

承認待ち

**業務上の変更**\
注文と受注を別の概念として扱い、与信確認完了後に受注が確定するように変更します。

**影響範囲**

- 用語定義：2件
- 業務ルール：1件
- 業務上の質問：2件
- 知識モデル：4件
- SPARQL：2件

  **確認が必要な事項**\
  与信確認に失敗した場合の業務上の扱いが未規定です。

  追加判断が必要

  却下

  承認して適用

この内容はUIイメージであり、実際の変更対象や件数はAIの分析結果から取得する。

## **6.4 変更承認ポリシー**

| 変更の種類        | 承認        |
| ------------ | --------- |
| 明らかな形式エラーの修正 | 条件付き自動    |
| 出典参照の修復      | 条件付き自動    |
| 用語の意味変更      | 必須        |
| 新しい業務ルール追加   | 必須        |
| クラス・関係の意味変更  | 必須        |
| CQの新規追加      | 必須または設定可能 |
| 外部モデルとの統合    | 必須        |

自動修復を許可する場合でも、変更履歴と差分は必ず保存する。

## **6.5 修正後の検証**

修正対象だけでなく、影響を受ける関連成果物も検証する。

- JSON Schema
- 出典整合性
- Turtle構文
- SHACL
- SPARQL
- CQの回答可能性
- Fidelity Audit
- Repair Diff

既存の決定論的gateを維持し、AIの判断だけで検証を通過させない。

# **7. 外部TTLインポートとGraphRAGフィードバック**

## **7.1 目的**

生成した知識モデルを外部アプリケーションで利用し、そこで発見した問題や改善案を本アプリケーションに戻す。

外部TTLのインポートは、生成後の任意のタイミングで実行できる。

## **7.2 インポート導線**

```plaintext
外部TTLを選択
    ↓
メタデータ入力
    ↓
TTLパース・構造検証
    ↓
比較対象Versionを選択
    ↓
構造差分の算出
    ↓
意味的な差分の分析
    ↓
差分レビュー
    ↓
Issueとして登録
    ↓
AIによる改善提案
```

### **インポート設定**

| 項目           | 内容                         |
| ------------ | -------------------------- |
| ファイル         | TTL                        |
| インポート元       | GraphRAG / Other / Unknown |
| 外部システム名      | 任意                         |
| 外部モデルVersion | 任意                         |
| 比較対象         | 既存のKnowledge Model Version |
| 目的           | 比較 / ベースライン / 統合候補         |

## **7.3 インポートモード**

1. 比較：外部TTLとの差異をIssueとして抽出する。
2. ベースライン：外部TTLを新しいモデルの基準として登録する。
3. 統合：外部TTLの要素を既存モデルへの追加候補として扱う。

初期リリースでは「比較」を優先実装する。

## **7.4 比較画面**

表示する情報：

- 追加された概念
- 削除された概念
- 関係性の違い
- 制約の違い
- IRI・Namespaceの違い
- 意味的に一致している可能性がある要素
- 既存原文に根拠があるか
- ユーザーの判断が必要か

構造的差分と意味的差分は区別する。

外部TTLに存在する要素を、無条件に正しいものとして取り込まない。

## **7.5 GraphRAGからのフィードバック**

将来的にはTTLのインポートだけでなく、外部システムの利用結果もIssueとして登録できる設計にする。

例えば、

- 検索結果が期待と異なる
- 特定の質問に回答できない
- 関係性の推論が成立しない
- 必要なエンティティが検索結果に含まれない
- 誤った関係性を使って検索される

といった情報をIssueとして取り込む。

外部システムの指摘には、可能な限り次の情報を持たせる。

- 外部システム名
- 使用したモデルVersion
- 入力質問
- 期待する結果
- 実際の結果
- 問題の説明
- 関連するTTL
- 関連する知識モデル要素

ただし、GraphRAGの検索失敗が必ずオントロジーの問題とは限らない。検索設定、チャンク化、Embedding、インデックスなどが原因の可能性もあるため、AIは原因を分類し、知識モデル側の問題と断定しないこと。

# **8. 業務上の質問（CQ）管理**

CQは専門用語として前面に出さず、「この知識モデルで答えられる質問」として提供する。

## **8.1 画面構成**

- 質問一覧
- 質問のカテゴリ
- 質問の意図
- 関連原文
- 関連する業務ルール
- 回答可能性
- テスト結果
- 関連Issue

## **8.2 操作**

- 質問を追加する
- 自然言語で質問を編集する
- 質問の意図を説明する
- 回答テストを実行する
- 回答の根拠を確認する
- 問題があればIssueを作成する

### **受け入れ条件**

ドメインエキスパートがSPARQLを書かずに、自然言語で質問を追加できること。

AIは必要なSPARQLを生成し、既存のSPARQL検証環境で実行する。

質問に回答できない場合は、問題の説明と関連する原文・知識モデル要素を提示する。

# **9. 業務知識画面**

業務文書と生成物を横断して確認できる画面とする。

タブ構成：

- 原文
- 業務ルール
- 用語
- 業務上の質問

それぞれの要素に以下を表示する。

- 内容
- 原文の引用
- 出典
- 関連する生成物
- 関連Issue
- 最終更新Version

業務ルールや用語の内容に問題がある場合、その場からIssueを作成し、AI修正へ移動できるようにする。

直接的な編集UIは提供してもよいが、専門的な構造編集ではなく、自然言語による変更指示を標準とする。

# **10. 知識モデル画面**

知識モデルは専門家向けの編集画面ではなく、ドメインエキスパートが構造を理解するための閲覧・確認画面を中心に設計する。

[Ontology Service: Automatic Enterprise Knowledge Graphs](https://images.openai.com/static-rsc-4/3n1W5VPykMWUbbDw0VhouASOElPeCVrPKyfNcBjc_q5JPK9P-JczxKDR3-HfUhMNybTm4xRRGoCBXJzlhxWHJFy1sN7N5wCtKnbPOckC9Eu6w_UaQ7Y-FsQwumIdytCCvKybvMEOgaWyHEUyJRdfN9Zu6qkfLB728txHwrVkdc4?purpose=inline)

[kamiwaza.ai](https://www.kamiwaza.ai/ontology-service?utm_source=chatgpt.com)

### **表示モード**

1. 概念マップ：クラスや関係性を視覚的に表示。
2. 概念一覧：業務用語と説明を一覧表示。
3. 関係一覧：概念間の関係を業務用語で表示。
4. 詳細：選択した概念の説明、根拠、関連Issue。
5. 技術詳細：OWL / TTL / IRI / 公理を表示。

技術詳細は折りたたみ式とし、通常は隠す。

グラフ上の要素を選択すると、原文・業務ルール・関連Issueへ移動できるようにする。

# **11. 変更・バージョン管理**

## **11.1 ChangeSet**

修正はChangeSet単位で管理する。

ChangeSetは次の情報を持つ。

| フィールド              | 内容       |
| ------------------ | -------- |
| change_set_id      | 一意識別子    |
| title              | 変更内容     |
| description        | 業務的な変更理由 |
| issue_ids          | 関連Issue  |
| user_decision      | ユーザーの判断  |
| affected_artifacts | 変更対象     |
| before_snapshot    | 変更前      |
| after_snapshot     | 変更後      |
| validation_result  | 検証結果     |
| status             | 適用・検証状態  |
| created_at         | 作成日時     |
| created_by         | 作成者・AI   |

## **11.2 Version管理**

- 初回生成時に初期Versionを作成する。
- ChangeSetの適用・検証後に新Versionを確定できる。
- 確定済みVersionは不変とする。
- 変更中のドラフトを別に保持する。
- 任意のVersion間で差分を比較できる。
- 過去Versionから復元できる。

変更の適用とVersionの確定は区別する。

検証に失敗したChangeSetは、確定済みVersionに反映しない。

# **12. 技術アーキテクチャ・既存実装との接続方針**

今回のUI刷新では、既存のパイプラインを全面的に作り直す必要はない。

既存のPythonによる決定論的処理、pi SDKによるLLM実行、manifestによる状態管理を維持し、その上に新しいユーザー体験を構築する。

## **12.1 既存機能の再利用**

| 既存コンポーネント                   | 新UIでの利用      |
| --------------------------- | ------------ |
| `manifest.json`             | Run状態・進捗表示   |
| `rules/rules.json`          | 業務ルール管理      |
| `review/review.json`        | 初期レビュー       |
| `cqs/cqs.json`              | 業務上の質問管理     |
| `terminology/glossary.json` | 用語管理         |
| `ontology/assertions.json`  | 知識モデルの根拠情報   |
| `ontology/ontology.ttl`     | OWL / TTLの出力 |
| `sparql/`                   | 質問への回答テスト    |
| `validation/`               | 品質チェック       |
| `fidelity/fidelity.json`    | 原文との整合性確認    |
| `repair/`                   | 自動修復         |
| `report/`                   | レポート出力       |

## **12.2 新規追加するデータモデル**

既存成果物を直接変更するのではなく、UI操作・改善管理のための独立したデータモデルを追加する。

| モデル               | 用途            |
| ----------------- | ------------- |
| Project           | プロジェクト情報      |
| Version           | 確定済み知識モデル     |
| Issue             | 問題・改善事項       |
| IssueEvidence     | Issueの根拠      |
| TraceLink         | 成果物間の関連       |
| ExternalImport    | 外部TTLの取り込み履歴  |
| ChangeSet         | 修正内容のまとまり     |
| Decision          | ドメインエキスパートの判断 |
| Draft             | 編集中の状態        |
| ValidationSummary | 変更後の検証結果      |

既存のファイルシステムベースの永続化を維持する場合、まずはRun・Project配下のJSONファイルで実装可能とする。

将来的に複数ユーザー、並行編集、検索性能、変更履歴の拡張が必要になった場合に、データベース導入を検討する。

## **12.3 追加する主要バックエンド機能**

以下をUIとバックエンドの契約として設計する。

| 機能              | 操作              |
| --------------- | --------------- |
| Issue管理         | 作成・取得・更新・統合     |
| Traceability    | 関連要素・出典の取得      |
| AI修正            | コンテキスト取得・提案生成   |
| ChangeSet       | 作成・承認・却下・適用     |
| Validation      | 再検証・結果取得        |
| External Import | TTL取込・比較・Issue化 |
| Version管理       | 作成・比較・復元        |
| CQテスト           | 質問追加・実行・結果取得    |

### **重要な設計制約**

- `transition.py` を状態変更の唯一の入口として維持する。
- TypeScript側でmanifestの状態を書き換えない。
- LLMの出力を直接成果物として確定しない。
- JSON Schemaと決定論的gateを維持する。
- 修正対象外の成果物が変更されていないことを検証する。
- ChangeSetの適用とVersion確定を分離する。
- 確定済みVersionを不変にする。
- 既存CLIからも新しい修正管理機能を利用できる構造を目指す。

## **12.4 修正パイプラインの位置づけ**

既存の修復機構は廃止しない。

役割を次のように分ける。

| 修正タイプ                  | 処理             |
| ---------------------- | -------------- |
| 明確な構文・形式エラー            | 既存の自動修復        |
| 診断可能な局所的エラー            | 既存の最小パッチ修復     |
| CQの期待値と異なる             | AI分析＋業務判断      |
| Fidelity Auditの意味的な不一致 | AI分析＋業務判断      |
| 外部TTLとの意味的な差異          | AI分析＋業務判断      |
| 業務ルールの不足               | ドメインエキスパートとの対話 |
| 判断不能な業務上の曖昧さ           | ユーザーへの追加質問     |

自動修復できる問題と、人間の判断が必要な問題を同じIssue Centerに集約する。

ただし、実際の修復経路はそれぞれの診断結果に応じて維持する。

# **13. UIデザインシステム**

Software Factoryには、画面単位のデザインだけでなく、共通のデザインルールも指定する。

## **13.1 デザイン方針**

**デザインキーワード**

- Professional
- Minimal
- Information-rich
- Evidence-driven
- AI-assisted
- Enterprise SaaS

参考とするプロダクトの特徴：

| 参考      | 取り入れる要素         |
| ------- | --------------- |
| Linear  | ナビゲーション、Issue管理 |
| GitHub  | 差分確認、承認、変更履歴    |
| Notion  | 文書・業務知識の閲覧      |
| Figma   | 詳細インスペクター、パネル構成 |
| Protégé | オントロジーの構造表示     |

特定製品のUIをそのまま模倣せず、それぞれの優れた操作パターンを採用する。

## **13.2 カラー**

| 用途         | 推奨色                |
| ---------- | ------------------ |
| Primary    | Blue               |
| AI操作       | Violet             |
| Success    | Green              |
| Warning    | Amber              |
| Error      | Red                |
| Background | White / Light Gray |
| Border     | Neutral Gray       |
| Text       | Dark Gray          |

色だけで状態を表現せず、ラベルとアイコンを併用する。

## **13.3 レイアウト**

- 左サイドバー：固定幅 240px程度
- メインコンテンツ：可変幅
- Issue詳細：3ペイン
- 原文ビューアー：広い中央領域
- AIアシスタント：右側固定パネル
- 詳細ログ：必要な場合だけ展開

画面幅が狭い場合は3ペインを2ペインまたはタブ表示に切り替える。

## **13.4 共通UIコンポーネント**

Software Factoryで共通コンポーネントとして実装する。

- ProjectCard
- IssueCard
- IssueStatusBadge
- SourceViewer
- EvidenceReference
- TraceabilityPanel
- AIChatPanel
- ChangeSetReview
- DiffViewer
- ValidationSummary
- QuestionTestPanel
- OntologyExplorer
- ImportWizard
- VersionSelector
- ActivityTimeline
- PipelineStatus

これらを画面ごとに独立実装しない。

# **14. 画面間のナビゲーションと状態管理**

特に重要なのは、どの画面からでも関連する問題・根拠・生成物に移動できること。

以下を共通動作として定義する。

| 操作                 | 遷移先                        |
| ------------------ | -------------------------- |
| Issueの原文引用を選択      | Source Viewer              |
| 原文から関連ルールを選択       | Rule Detail                |
| ルールから関連する公理を選択     | Knowledge Model Detail     |
| CQの回答失敗を選択         | Issue Detail               |
| 公理の関連Issueを選択      | Issue Detail               |
| ChangeSetの変更対象を選択  | 対象成果物の詳細                   |
| Validationの失敗項目を選択 | Issue Detail               |
| 外部TTLの差異を選択        | External Comparison Detail |

遷移後も、直前に見ていたプロジェクト、Version、Issueのコンテキストを保持する。

パンくずリストを表示する。

例：

`プロジェクト / 受発注管理 / 問題・改善事項 / 注文と受注の区別`

# **15. 非機能・操作要件**

| 項目       | 要件                              |
| -------- | ------------------------------- |
| レスポンシブ   | デスクトップを最優先。タブレット対応              |
| アクセシビリティ | キーボード操作、適切なコントラスト               |
| 状態更新     | Run・検証の状態を定期的に反映                |
| エラー処理    | エラー原因とユーザーの次の操作を表示              |
| データ保全    | 確定済みVersionを保護                  |
| 監査       | ユーザー判断・AI提案・適用結果を記録             |
| 再現性      | 変更時のモデル・入力・Versionを記録           |
| 性能       | 大規模なグラフや文書でも段階的に読み込む            |
| セキュリティ   | ローカルファイル、API接続先、成果物へのアクセスを適切に制御 |

# **16. 開発フェーズと実装優先順位**

Software Factoryには、以下の順番で実装するよう指示する。

| Phase | 実装対象                   | 優先度 |
| ----- | ---------------------- | --- |
| 1     | 共通レイアウト・ホーム・プロジェクト作成   | P0  |
| 2     | 初期レビュー・パイプライン実行・完了画面   | P0  |
| 3     | Issue Center・Issue詳細   | P0  |
| 4     | 原文ビューアー・トレーサビリティ       | P0  |
| 5     | AI修正・ChangeSet・差分レビュー  | P0  |
| 6     | 修正後の検証・Version管理       | P0  |
| 7     | CQ管理・回答テスト             | P1  |
| 8     | 外部TTLインポート・比較          | P1  |
| 9     | 知識モデルのグラフ表示            | P1  |
| 10    | GraphRAGなど外部システムとの連携拡張 | P2  |

## **16.1 MVPの完成条件**

MVPでは、以下のユーザーフローが最後まで動作することを必須とする。

1. 新しいプロジェクトを作成する。
2. 業務文書をアップロードする。
3. パイプラインを実行する。
4. 初期レビュー項目に回答する。
5. 生成された知識モデルを確認する。
6. CQまたは忠実性監査から発見された問題をIssueとして確認する。
7. Issueから原文の該当箇所に移動する。
8. 自然言語で業務上の正しい姿を説明する。
9. AIが修正案を作成する。
10. 変更前後の差分と影響範囲を確認する。
11. 修正を承認して適用する。
12. 検証・監査を再実行する。
13. 結果を確認し、新しいVersionとして確定する。

さらに、外部TTLをインポートし、比較結果をIssueとして登録できることをMVPの追加要件とする。ただし、外部TTLからの自動統合は初期リリースでは対象外とする。

## **16.2 受け入れテスト**

Software Factoryには、最低限以下のシナリオをテストとして実装させる。

| ID    | シナリオ                | 期待結果               |
| ----- | ------------------- | ------------------ |
| AT-01 | DOCXをアップロード         | ProjectとRunが作成される  |
| AT-02 | レビュー項目に回答           | review\.jsonに正しく反映 |
| AT-03 | UNSPECIFIEDで承認      | 未規定の判断が保持される       |
| AT-04 | Run完了               | 成果物・検証結果が表示される     |
| AT-05 | Fidelity findingを表示 | Issueと原文が紐付く       |
| AT-06 | 原文から生成物を確認          | 関連成果物へ移動できる        |
| AT-07 | 自然言語で修正指示           | ChangeSetが生成される    |
| AT-08 | 修正を却下               | 確定済み成果物に変更がない      |
| AT-09 | 修正を適用               | 対象成果物だけが更新される      |
| AT-10 | 検証に失敗               | Versionは確定されない     |
| AT-11 | 検証に成功               | 新Versionを確定できる     |
| AT-12 | 外部TTLをインポート         | 構文検証・比較ができる        |
| AT-13 | 外部TTLの差異を確認         | Issueとして登録できる      |
| AT-14 | 過去Versionを復元        | 元の状態を再現できる         |
| AT-15 | Issueを解決            | 修正・検証履歴が残る         |

特にAT-05、AT-06、AT-07、AT-09、AT-10を重点テストとする。

# **17. Software Factoryへの実装指示**

以下を実装時の共通制約とする。

### **必ず守ること**

1. 既存バックエンドの動作を理解してから実装する。
2. 既存のパイプライン、状態機械、JSON Schema、決定論的gateを破壊しない。
3. 現在のRun Consoleを単純に装飾し直すだけの実装にしない。
4. ドメインエキスパートがOWLやSPARQLを知らなくても操作できるUIにする。
5. Issueを中心に、原文・生成物・検証結果を相互に追跡可能にする。
6. AIによる修正は必ず構造化されたChangeSetを経由させる。
7. 変更前後の差分を表示し、適用前の承認を可能にする。
8. 検証に失敗した変更を確定済みVersionに反映しない。
9. 外部TTLは比較を標準とし、無条件に既存モデルへ統合しない。
10. すべての重要なユーザー判断と変更履歴を記録する。
11. 画面のボタンは実際の機能と接続し、動作しないダミーUIを残さない。
12. 既存のCLIによる操作との互換性を維持する。

### **実装の進め方**

一括して全画面を作るのではなく、以下の単位で開発・検証する。

- 共通レイアウトとデザインシステム
- 新規プロジェクトから生成完了まで
- Issue Centerと原文トレーサビリティ
- AI修正とChangeSet
- 検証とVersion管理
- 外部TTLの取り込み
- CQ・知識モデルの高度な閲覧

各段階で実際の既存成果物を利用した統合テストを実施する。

バックエンドに不足するAPIやデータモデルがあれば、フロントエンドだけで無理に補完せず、必要なバックエンド変更を明示して実装する。

# **18. 最終的な完成イメージ**

今回の刷新で実現するべきUXを、ユーザーの一連の行動として定義する。

## **Knowledge Modeling Studio**

ドメインエキスパートのための知識モデル改善環境

01 / Create

**業務文書を投入する**

業務文書をアップロードし、知識モデルの生成を開始する。

[📤 Uploading Documents | DocTrack Documentation](https://images.openai.com/static-rsc-4/lrVi4DK-0ZViL8GQzoKUj3kHdX0ReFVszwH4fe-6kYch8Z53hzrdqwP-IMnEkQ_gWw4VErMBlHgH99cWFtCRoVQmAMV8Cyk_EUjtjHOkB6zkXxm0VxaSJdj5yMWoLd4WD-FPNjc-KR1R8jBYT6me_kzuRSyQ4S1J0IiCwMbW6xY?purpose=inline)

[doctrack.ai](https://doctrack.ai/help/docs/Fileupload/?utm_source=chatgpt.com)

02 / Review

**重要な業務判断だけ行う**

AIが判断できない曖昧点を原文と照合し、回答または未規定として承認する。

03 / Generate

**知識モデルが生成される**

進捗を確認し、完了後に業務知識と品質を確認する。

[WhyHowAI](https://images.openai.com/static-rsc-4/SP35sjhc1gdpuH-WNQKbXyBTaOLP0mwG3cBKhiRVXIN-jmPG2eisOfKTVrC1SKnr9QU1u89iyB7yFwS6--BaqEavkLo-tl12htdlb-pQ4TXdmho8NgS2FIQHkqugR4HZlUMLEQTgQgYHKLTLzqxb_AHz7ip24TctfjOqL424F7I?purpose=inline)

[whyhow.ai](https://www.whyhow.ai/?utm_source=chatgpt.com)

04 / Discover

**改善すべき問題を発見する**

CQ、忠実性監査、検証、外部GraphRAGからの指摘を一か所に集約する。

[Issue Tracking & Issue Log Software | Onplana](https://images.openai.com/static-rsc-4/kV-x5YAxfGPJDbd9C32-06FSuK6Ta1lQbZBWa--roqGl1PsmzCixCnsM2mfudKZ_rftr-xc-DsN_RaPTufMGuu6vICmRUGbGJf4DFZM6foCzB_b_SpKGwk1IIFo107o5lLezQc0nmlEsN2q5lj1alE1wAB6k6EmOZLjhbqDR2Xs?purpose=inline)

[onplana.com](https://onplana.com/issue-tracking?utm_source=chatgpt.com)

05 / Improve

**業務上の正しい姿をAIに伝える**

原文を確認し、自然言語で業務上の意味や必要な修正を説明する。

06 / Verify

**修正内容を確認して検証する**

変更差分、影響範囲、検証結果を確認し、Versionを確定する。

07 / Evolve

**外部利用の知見を取り込む**

GraphRAGなどで利用して発見した問題を取り込み、次の改善につなげる。

## **最終的な設計判断**

今回のプロジェクトで最も重要なのは、次の3つです。

**① Issue Centerを中心に据える。**

パイプラインの完了後、ユーザーがどこから問題を発見し、どこから修正を始めるかを明確にする。

**② 原文と生成物を双方向に結び付ける。**

問題を見つけたときに、根拠となる原文、関連ルール、質問、知識モデルの要素へ迷わず移動できるようにする。

**③ AIをオントロジー編集者ではなく、業務知識の実装担当として位置づける。**

ユーザーは「どうあるべきか」を説明する。AIはそれを構造化し、修正案を作成し、影響範囲を分析し、検証する。

この役割分担を徹底する。

**Software Factoryに対する最終的なプロダクト要求は、次の一文に集約できます。**

> 業務文書から知識モデルを生成し、そのモデルに対する問題を原文の根拠とともに発見でき、ドメインエキスパートが自然言語で業務上の正しい姿を指示することで、AIが安全に知識モデルを修正・検証し、外部アプリケーションでの利用結果も継続的に取り込める統合型Knowledge Modeling Studioを構築する。

この仕様を基本設計書としてSoftware Factoryに渡し、まずは**新規プロジェクト作成から、Issueの発見、AI修正、再検証、Version確定までの一連の縦断的なユーザーフロー**を完成させる方針を推奨します。
