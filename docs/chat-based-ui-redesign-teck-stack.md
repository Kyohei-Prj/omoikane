今回のアプリケーションであれば、私は **React + TypeScriptをフロントエンドの中心に据え、AG-UIをAIエージェントとの通信プロトコルとして採用し、A2UIは必要な部分に限定して導入する構成**を推奨します。

特に、提示いただいたAG-UIとA2UIは、今回のアプリケーションの方向性とかなり相性がよい技術です。

ただし、両者は競合するフレームワークではなく、解決する問題が異なります。

- **AG-UI**：AIエージェントとフロントエンドの間で、イベントや状態をやり取りするためのプロトコル。
- **A2UI**：AIエージェントがUIの構造を宣言し、フロントエンド側がそれを安全にレンダリングするための仕組み。

今回のアプリケーションでは、次のように役割を分けるのがよいと考えます。

| レイヤー      | 役割                | 推奨技術                      |
| --------- | ----------------- | ------------------------- |
| UI        | 左右ペイン、グラフ、レビュー画面  | React + TypeScript        |
| UIコンポーネント | デザインシステム          | shadcn/ui + Tailwind CSS  |
| AI通信      | Agentイベント・ストリーミング | AG-UI                     |
| 動的UI      | AIによる構造化UI生成      | A2UI（部分採用）                |
| グラフ       | オントロジー可視化         | React Flow / Cytoscape.js |
| サーバー      | API・Run管理         | 現行Bun/TypeScriptを維持       |
| Pipeline  | 決定論的処理・検証         | 現行Pythonを維持               |
| 状態管理      | UI状態              | Zustand                   |
| データ検証     | API・イベントの型検証      | Zod                       |

この構成のポイントは、既存のPythonによる決定論的パイプラインを捨てずに、フロントエンドとAIエージェントのインターフェースを刷新することです。

# **1. AG-UIとA2UIの評価**

## **AG-UI：かなり積極的に採用したい**

[NANDA: The Internet Stack for AI Agents | by Rahulshah | Medium](https://images.openai.com/static-rsc-4/E3ekybfrho0wm94RgrkTx7E38aN2lcyeIj7sQ7uQHulxGoMYaGQi4PLsM8ziY4-CBXshq_Ph3OdKghfx8v1UqqFgs0-8QXpEiAmYGrut7RZO9aCKVaBnkY7hzmC2p6TN6WBbgUvxk1yad3E3MbQgelv5uH6muAWj0A7WqVEaz30?purpose=inline)

[**AG-UI**](https://github.com/ag-ui-protocol/ag-ui/?utm_source=chatgpt.com)

採用推奨

Agent ↔ User Interaction Protocol

AG-UIは、今回のような長時間実行されるAIワークフローに適しています。

通常のチャットAPIでは、リクエストを送り、回答を受け取るだけです。

しかし今回のアプリケーションでは、次のようなイベントを扱う必要があります。

- Pipelineの開始・終了
- 現在実行中の工程
- LLMのストリーミング回答
- 自動修復の開始・終了
- レビュー待ちによる処理の中断
- ユーザーによる承認
- 修正提案の生成
- 修正反映と再検証
- 検証結果や監査結果の更新

AG-UIは、こうしたイベントを標準化して扱えます。

現行のAG-UI 1.0では、31種類のイベントが8つのファミリーに分類されています。また、HTTP + SSEなどの通信方式に対応しています。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



### **今回のアプリケーションとの対応**

| AG-UIの機能               | アプリケーションでの用途         |
| ---------------------- | -------------------- |
| Text Message           | AIとのチャット             |
| Activity               | Pipelineの進捗表示        |
| State Snapshot / Delta | Runや成果物の状態同期         |
| Tool Call              | 修正・検証処理の可視化          |
| Human-in-the-loop      | レビュー・修正承認            |
| Custom Event           | Finding、修復結果など独自イベント |
| Subagent               | 将来的なAgent単位の進捗表示     |

特に重要なのは、**Human-in-the-loopとState Management**です。

例えば、レビュー工程でユーザーの判断が必要になった場合、AI側の実行を中断し、UIで回答を受け付け、回答後に処理を再開する設計ができます。

これは現在の `AWAITING_APPROVAL` や `NEEDS_REVIEW` と非常に相性がよいです。

### **私ならAG-UIをこう使う**

既存の13状態機械はそのまま維持します。

AG-UIは状態機械の代替ではありません。

**AG-UIと既存Pipelineの役割分担**

**React Frontend**

チャット、進捗、レビュー、Findings、成果物

AG-UI / SSE

**TypeScript Agent Gateway**

AG-UIイベント変換、セッション管理、ユーザー操作の受付

内部API

**LLM / pi SDK**

自然言語の理解、修正案生成

**Python Pipeline**

状態遷移、検証、修復、監査

例えば、Python側で検証が終わったら、TypeScript側が結果を受け取り、AG-UIのActivityやCustom Eventとしてフロントエンドに送信します。

これにより、Pythonの実装をAG-UIに依存させずに済みます。

## **A2UI：部分的な採用を推奨**

[A2UI is now on Microlaunch](https://images.openai.com/static-rsc-4/a0BI97e5kT8uDKf-_PbPDtHMBVuq8TsZWoyT-fjI2FJFCx44KeHc7G0NO-avU7ETpVFX9G7s5mhnxQ8zOmgxa3uzaxOc2RPuaQ4X0xDN7f7sVuKoomyvGjG00XGFou4TWoTfRrby9smHI2sjgbTIfEfBsLw-zXSNZx37xGbM09M?purpose=inline)

[**A2UI**](https://github.com/a2ui-project/a2ui?utm_source=chatgpt.com)

部分採用推奨

Agent-driven Generative UI

A2UIも今回のアプリケーションに面白い可能性があります。

A2UIは、AgentがUIの構造とデータをJSONベースで出力し、フロントエンドがネイティブのUIコンポーネントに変換する仕組みです。

React以外にもAngular、Lit、Flutterなどのレンダラーが用意されています。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub+1



例えば、LLMがFindingを発見したとき、単に文章で説明するのではなく、次のようなUIを生成できます。

- 業務ルールの比較カード
- 原文と生成結果の比較パネル
- 複数の解釈候補を選択するUI
- 修正内容の確認パネル
- CQの回答確認UI

### **A2UIが特に活きる場面**

例えば、忠実性監査で次のようなFindingが出たとします。

「契約終了後の状態が十分に表現されていない」

LLMが問題の性質に応じて、適切な確認UIを提示します。

**AIが生成した確認UI**

Dynamic UI

**契約終了後の状態について確認させてください。**

契約終了後の取り扱いは、実際の業務ではどれに該当しますか？

**契約は終了し、権利義務も終了する**

**一部の義務は契約終了後も存続する**

**契約の種類によって異なる**

補足説明

業務上のルールを自由に記述できます。

このようなUIを、findingの種類や不足情報に応じてAgentが動的に提示するのは非常に有効です。

### **ただし、A2UIにすべての画面を作らせるべきではない**

ここは重要です。

今回のアプリケーションには、以下のような比較的固定された画面があります。

- プロジェクト一覧
- 左右ペイン
- タブ
- オントロジーグラフ
- バージョン管理
- Findings一覧
- Pipelineの進捗表示

これらはReactで明示的に実装した方がよいです。

A2UIは、あくまでAgentが必要に応じて生成する補助的なUIに使います。

私なら次のように区別します。

| UI                | 実装方式    |
| ----------------- | ------- |
| Workspace全体       | React   |
| チャット              | React   |
| Pipeline進捗        | React   |
| Findings一覧        | React   |
| オントロジーグラフ         | React   |
| 修正提案              | React   |
| Findingに応じた質問フォーム | A2UIを検討 |
| 動的な選択肢・比較UI       | A2UIを検討 |
| 状況に応じた補助パネル       | A2UIを検討 |

また、A2UIが出力できるコンポーネントは、アプリ側で許可したWidget Catalogに限定します。LLMに任意のHTMLやJavaScriptを実行させる設計にはしません。

これは、業務知識を扱うアプリケーションとしても重要なセキュリティ上の方針です。

# **2. フロントエンドの推奨技術**

## **React + TypeScript + Vite**

第一推奨

Next.jsではなく、まずはViteを使ったReact SPAを推奨します。

理由は以下です。

1. 今回はSEOやサーバーサイドレンダリングが重要ではない。
2. 左右ペインやグラフなど、クライアント側のインタラクションが中心。
3. Bunの既存Webサーバーと組み合わせやすい。
4. AG-UIのイベントストリーミングとの統合がシンプル。
5. Python Pipelineとの責務分離を維持しやすい。

推奨構成は次のとおりです。

| 技術                                                                                                   | 用途              |
| ---------------------------------------------------------------------------------------------------- | --------------- |
| [React](https://react.dev/?utm_source=chatgpt.com)                                                   | UI構築            |
| [TypeScript](https://www.typescriptlang.org/?utm_source=chatgpt.com)                                 | 型安全性            |
| [Vite](https://vite.dev/?utm_source=chatgpt.com)                                                     | 開発・ビルド          |
| [shadcn/ui](https://ui.shadcn.com/docs?utm_source=chatgpt.com)                                       | UIコンポーネント       |
| [Tailwind CSS](https://tailwindcss.com/?utm_source=chatgpt.com)                                      | スタイリング          |
| [Zustand](https://zustand.docs.pmnd.rs/learn/guides/beginner-typescript.html?utm_source=chatgpt.com) | UI状態管理          |
| [TanStack Query](https://tanstack.com/query/latest?utm_source=chatgpt.com)                           | API・サーバーデータ管理   |
| [Zod](https://zod.dev/?utm_source=chatgpt.com)                                                       | データ・イベントのスキーマ検証 |

### **shadcn/uiを推奨する理由**

今回のUIは、一般的な管理画面よりも独自性が必要です。

例えば、

- 左右ペインのリサイズ
- Findingカード
- 修正提案カード
- 原文と修正内容の比較
- レビュー用の選択フォーム
- オントロジーの詳細パネル

これらを細かくカスタマイズしたくなります。

shadcn/uiはコンポーネントのソースコードをプロジェクト側に持つ設計なので、既存コンポーネントを自由に改変できます。

[image](https://www.google.com/s2/favicons?domain=https://ui.shadcn.com\&sz=32)

shadcn/ui+1



個人的には今回のようなAI中心の業務アプリケーションに非常に適していると思います。

## **画面状態管理**

ZustandとTanStack Queryは併用します。

役割を明確に分けるのが重要です。

| 状態                | 管理方法              |
| ----------------- | ----------------- |
| 選択中のプロジェクト        | Zustand           |
| 選択中のRun           | Zustand           |
| 左右ペインの幅           | Zustand           |
| 選択中のタブ            | Zustand           |
| 選択中のFinding       | Zustand           |
| チャット入力状態          | React local state |
| Run一覧             | TanStack Query    |
| Findings一覧        | TanStack Query    |
| 生成物               | TanStack Query    |
| Pipelineのリアルタイム状態 | AG-UI             |

AG-UIのState SnapshotやDeltaを受け取ったら、適切なフロントエンド状態に反映します。

ただし、Runの正式な状態はあくまで既存のmanifest.jsonを正本とし、Zustandに永続的な業務状態を持たせないようにします。

# **3. オントロジーグラフの技術選定**

ここは少し慎重に選びたい部分です。

候補は主に2つです。

[Showcase - React Flow](https://images.openai.com/static-rsc-4/NEODO3js3NU99ZXORBx5cPlZImSGvo3SVjyPCedxbYNNXwZyJ5LC8wWzhS6o-UPuO_7TUEPdLnZCIoH9Vc1gSByGd2yfWifDjbnR54672-k0RYhl5SltRAWZWvm0dKruXHPLOX291wuLKWxhGU-gt7Uop5joJm9BxxxQLE-9DGc?purpose=inline)

**① [React Flow (@xyflow/react)](https://reactflow.dev/?utm_source=chatgpt.com)**

第一候補

Reactとの親和性が高いノードベースのUIライブラリ。

- カスタムノード
- エッジのカスタマイズ
- ノードクリック
- ズーム・パン
- 独自の編集UI

[reveal.js](https://images.openai.com/static-rsc-4/owoobLdrl55Ry3ux6h9tyUbW8UWf2FUtGf3cX_-plzC3nXnQcrnIDXy8dqkaKdLpnCgSwucObmurP4L7wo9h1qq7yHWQSm5F1Q2BBcTB5750-k9bA418-nFEj7F9nnTxHeH2XjzwYQIHLZjYya_sIeqNnn7AAE4uQLE8OTYYaJc?purpose=inline)

**② [Cytoscape.js](https://js.cytoscape.org/?utm_source=chatgpt.com)**

大規模グラフ向け

グラフ理論・ネットワーク可視化に強いライブラリ。

- 多数のノードとエッジ
- グラフレイアウト
- ネットワーク分析
- 要素の検索・選択
- グラフ構造の操作

### **どちらを選ぶべきか？**

今回の用途なら、私は最初にReact Flowを試します。

理由は、オントロジーの可視化を単なるネットワーク図ではなく、業務知識を理解するためのインタラクティブな画面にしたいからです。

例えば、ノードを選択したときに、

- 業務上の定義
- 根拠となる原文
- 関連する業務ルール
- 関連するCQ
- その概念を使っている公理

を独自のノードや詳細パネルと連携させることができます。

ただし、ノード数が非常に多くなる場合や、ネットワーク分析が重要になる場合はCytoscape.jsの方が適しています。

[image](https://www.google.com/s2/favicons?domain=https://reactflow.dev\&sz=32)

React Flow+2



なお、グラフのデータモデルはReact Flowに依存させない方がよいです。内部ではOWL/RDF由来の独立したGraph DTOを保持し、表示ライブラリを交換できる設計にします。

# **4. バックエンドの推奨構成**

ここは全面的に作り直す必要はないと思います。

むしろ、現行のアーキテクチャはかなりよくできています。

特に、

- Pythonが決定論的処理を担当
- TypeScriptがLLM実行を担当
- manifest.jsonが状態の正本
- 修復前後の差分検証
- JSON Schemaによる成果物検証

という責務分離は維持すべきです。

私なら、次のように整理します。

**推奨バックエンド構成**

**Frontend: React SPA**

Workspace / Chat / Findings / Ontology Explorer

AG-UI / HTTP SSE

**Backend: Bun + TypeScript**

**API Layer**

Projects / Runs / Artifacts / Findings

**Agent Gateway**

AG-UI / pi SDK / Session / Tool orchestration

**Run Service**

Python CLIの起動・再開・状態取得

Internal API / subprocess

**Backend: Python**

**Pipeline**

Extraction / Generation

**Validation**

SHACL / SPARQL

**Repair**

Minimal Patch

**Audit**

Fidelity / Provenance

**Filesystem**

manifest.json / artifacts / snapshots / reports

## **Bunのままでよいか？**

はい。現段階ではBunを維持してよいと思います。

HTTPサーバーは現行の `node:http` でも構いませんが、APIのルーティングやミドルウェアを整理するなら、[Hono](https://hono.dev/?utm_source=chatgpt.com)を追加する選択肢があります。

ただし、AG-UI対応のためにバックエンド全体を別のフレームワークへ移行する必要はありません。

## **pi SDKとの接続**

ここは今回の実装で重要なポイントです。

READMEでは、LLMの実行に `@earendil-works/pi-coding-agent` を使用しています。

このSDKはTypeScript/BunからAgentSession、ツール、モデルなどを操作でき、実行中のイベントも取得できます。

[image](https://www.google.com/s2/favicons?domain=https://github.com\&sz=32)

GitHub



ただし、pi SDKのイベントとAG-UIのイベントは別物です。

そのため、次のようなAdapterを作ることを推奨します。

**Pi → AG-UI Adapter**

**pi SDK events**

Assistant message / Tool execution / Session events

**Event Mapper**

イベントの意味を判定し、AG-UI形式に変換

**AG-UI events**

TEXT_MESSAGE / TOOL_CALL / ACTIVITY / CUSTOM

このAdapterを設ければ、将来的にLLM実行基盤をpi SDKから別のAgent Frameworkに変更しても、フロントエンドを大幅に作り直す必要がありません。

# **5. 追加で採用したい技術**

ここからは、実装品質を上げるための技術です。

| 技術                                                                           | 用途          | 優先度 |
| ---------------------------------------------------------------------------- | ----------- | --- |
| [TanStack Router](https://tanstack.com/router/latest?utm_source=chatgpt.com) | 画面ルーティング    | 高   |
| [TanStack Query](https://tanstack.com/query/latest?utm_source=chatgpt.com)   | サーバー状態      | 高   |
| [Sonner](https://www.npmjs.com/package/sonner?utm_source=chatgpt.com)        | 通知・Toast    | 中   |
| [Playwright](https://playwright.dev/?utm_source=chatgpt.com)                 | E2Eテスト      | 高   |
| [Vitest](https://vitest.dev/?utm_source=chatgpt.com)                         | フロントエンドテスト  | 高   |
| [Storybook](https://storybook.js.org/?utm_source=chatgpt.com)                | UIコンポーネント開発 | 中   |
| [Mermaid](https://mermaid.js.org/?utm_source=chatgpt.com)                    | 処理フローなどの図示  | 低   |

特にPlaywrightは重要です。

今回のアプリケーションでは、単に画面が表示されることだけでなく、

- Pipelineがレビュー待ちで停止する
- ユーザーが回答する
- Pipelineが再開する
- Findingが表示される
- 修正案を生成する
- ユーザーが承認する
- 再検証が実行される

という一連のシナリオをテストする必要があります。

# **6. AG-UI導入時に設計しておきたいイベント**

AG-UIを導入する際、標準イベントだけに依存せず、アプリケーション固有のイベント設計を行うことをおすすめします。

例えば以下です。

| イベント                   | 用途          |
| ---------------------- | ----------- |
| `RUN_PROGRESS`         | Pipelineの進捗 |
| `STAGE_CHANGED`        | 現在の工程       |
| `FINDINGS_UPDATED`     | Findingの更新  |
| `REVIEW_REQUIRED`      | 人間による判断要求   |
| `REVISION_PROPOSED`    | 修正案の生成      |
| `REVISION_APPLIED`     | 修正反映        |
| `VALIDATION_COMPLETED` | 再検証完了       |
| `AUDIT_COMPLETED`      | 忠実性監査完了     |

これはAG-UIの標準イベント名ではなく、アプリケーション独自のCustom Eventとして設計する想定です。

例えば、次のようなイベントを送信します。

```json
{
  "type": "CUSTOM",
  "name": "FINDINGS_UPDATED",
  "value": {
    "run_id": "RUN-20261228-001",
    "unresolved_count": 3,
    "findings": [
      {
        "finding_id": "FID-001",
        "category": "FIDELITY",
        "severity": "HIGH",
        "status": "NEEDS_REVIEW"
      }
    ]
  }
}
```

実際の実装では、AG-UIのバージョンに対応したイベントスキーマに合わせてください。

## **特に注意したいこと：イベントと永続状態を分ける**

ここは重要なアーキテクチャ上の判断です。

AG-UIのイベントストリームはリアルタイム表示に使い、永続的な状態は既存のmanifest.jsonと成果物に保持します。

例えば、

- SSEが切断されてもRunの処理は継続する
- 再接続したらmanifestから最新状態を取得する
- 必要ならイベント履歴から途中の進捗を復元する
- ユーザーの承認内容は永続化してからPipelineを再開する

という設計です。

**AG-UIを状態機械の代わりにしないこと**がポイントです。

また、修正提案は必ず永続化し、承認時に対象Runのバージョンが変わっていないことを確認してから反映すると安全です。

# **7. 最終的な推奨Tech Stack**

私なら、以下の構成で新しいWebアプリケーションを開発します。

## **Recommended Tech Stack**

推奨構成

**Frontend**

| 技術             | 用途        |
| -------------- | --------- |
| React          | UI        |
| TypeScript     | 型安全性      |
| Vite           | ビルド       |
| Tailwind CSS   | CSS       |
| shadcn/ui      | UIコンポーネント |
| Zustand        | UI状態      |
| TanStack Query | API状態     |
| React Flow     | グラフ       |

**Agent Communication**

| 技術     | 用途                      |
| ------ | ----------------------- |
| AG-UI  | Agent-Frontend Protocol |
| A2UI   | Dynamic UI（部分採用）        |
| pi SDK | LLM実行                   |
| Zod    | イベント検証                  |

**Backend**

| 技術               | 用途                    |
| ---------------- | --------------------- |
| Bun              | Runtime               |
| TypeScript       | API / Agent Gateway   |
| Hono（任意）         | HTTP API              |
| Python 3.12+     | Pipeline              |
| rdflib / pySHACL | Ontology / Validation |

**Testing**

| 技術         | 用途        |
| ---------- | --------- |
| Vitest     | Unit Test |
| Playwright | E2E Test  |

# **8. 実際の導入順序**

一気に全部導入する必要はありません。

私なら次の順序で進めます。

| フェーズ | 実装内容                                  |
| ---- | ------------------------------------- |
| 1    | React + Vite + shadcn/uiでWorkspaceを構築 |
| 2    | 現行APIとmanifestを接続                     |
| 3    | AG-UIを導入してイベントストリーミングを実装              |
| 4    | pi SDKとAG-UIのAdapterを実装               |
| 5    | Findingsと自然言語修正フローを実装                 |
| 6    | React Flowでオントロジーを可視化                 |
| 7    | A2UIで動的なレビューUIを実験的に導入                 |
| 8    | Playwrightで一連のユーザーフローをテスト             |

A2UIは、最初から組み込む必要はありません。

まずReactでレビューUIを作り、その後、動的な質問フォームをAgentに生成させるメリットが明確になった段階で導入するのが合理的です。

# **9. 私ならこう判断する**

最後に、今回の2つのプロトコルについて、明確に結論を出します。

**AG-UI**

採用する

AIとの対話、長時間処理の進捗、Human-in-the-loop、修正処理のイベント通信に使う。

[AG-UI Documentation](https://docs.ag-ui.com/introduction?utm_source=chatgpt.com)

**A2UI**

部分採用・検証する

Agentが状況に応じて提示する質問フォーム、比較パネル、選択UIなどに使う。Workspaceの骨格はReactで実装する。

[A2UI Protocol Specification](https://github.com/a2ui-project/a2ui/blob/main/specification/v1_0/docs/a2ui_protocol.md?utm_source=chatgpt.com)

**React + TypeScript**

採用する

アプリケーション全体のUI基盤とする。

私が今回のプロジェクトで最も重視するのは、実はAG-UIやA2UIそのものよりも、**Agentと業務アプリケーションの責務を明確に分離すること**です。

特に次の3つは分離した方がよいです。

1. **Agent**：ユーザーの意図を理解し、業務上の問題を特定し、修正案を考える。
2. **Pipeline**：決定論的に成果物を変更し、検証し、監査する。
3. **Frontend**：問題を分かりやすく提示し、ユーザーの判断を受け付ける。

この3層が独立していれば、将来的にLLMやAgent Frameworkを変更しても、オントロジー生成・検証の仕組みやUIを大きく作り直す必要がありません。

**結論として、AG-UIは今導入する価値が高く、A2UIは拡張ポイントとして設計しておく、という組み合わせを強く推奨します。**
