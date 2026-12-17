# Threads自動集客システム

建設現場の作業員を Threads から集めて、LINE公式アカウントへ案内するための自動化システムです。
サーバーは不要で、GitHub Actions（GitHubの無料の自動実行機能）で動きます。

```
[スプレッドシート「投稿キュー」]
   ↑ 毎週月曜9:00 AIが翌週分21本の下書きを作る
   ↓ スマホで status を「承認」に変える
[15分ごと] 承認済みの投稿を予定時刻に Threads へ投稿
[15分ごと] 自分の投稿についたコメントを確認
      興味あり → LINE URL付きで自動返信
      質問     → 答え + LINE URL で自動返信
      雑談など → 返信せず Discord に「要確認」
      NGワード → 非表示
[毎日23:30] 数値をシートに記録 → Discord に日次レポート
[毎週木曜]  Threadsトークンの失効チェック・自動更新
```

---

## 目次

1. [最初にやること（セットアップ）](#1-最初にやることセットアップ)
2. [動作確認（DRY RUN）](#2-動作確認dry-run)
3. [本番スタート](#3-本番スタート)
4. [毎日の使い方](#4-毎日の使い方)
5. [設定の変え方](#5-設定の変え方)
6. [止め方](#6-止め方)
7. [よくあるエラー](#7-よくあるエラー)
8. [トークンの更新・取り直し](#8-トークンの更新取り直し)
9. [知っておくべき制約](#9-知っておくべき制約)
10. [完成チェックリスト（受け入れ条件）](#10-完成チェックリスト受け入れ条件)

---

## 1. 最初にやること（セットアップ）

所要時間の目安：1〜2時間。順番どおりに進めてください。
集めた値は最後に GitHub に登録します。**途中のメモは登録が終わったら削除**してください。

| 集めるもの | 登録名（Secret名） | 必須 |
|---|---|---|
| Threadsの長期アクセストークン | `THREADS_ACCESS_TOKEN` | ✅ |
| ThreadsのユーザーID | `THREADS_USER_ID` | 任意（空なら自動取得） |
| Anthropic APIキー | `ANTHROPIC_API_KEY` | ✅ |
| スプレッドシートID | `SPREADSHEET_ID` | ✅ |
| Google 鍵なし認証の設定（※Secret ではなく **Variables**） | `GCP_WIF_PROVIDER` / `GCP_SERVICE_ACCOUNT` | ✅ |
| Discord Webhook URL | `DISCORD_WEBHOOK_URL` | ✅ |
| GitHub トークン（トークン自動更新用） | `GH_PAT` | 任意（おすすめ） |

### 1-1. Threads アカウントの準備

1. 集客に使う Threads アカウント（Instagram連携）を用意します。
2. Threads アプリのプロフィール編集で、リンクに **LINE の URL（プロフィール用の流入経路URL）** を設定します。
   ※プロフィールはシステムでは変更しません。

### 1-2. Meta for Developers でアプリを作る

1. https://developers.facebook.com/ に Facebook アカウントでログインし、「マイアプリ」→「アプリを作成」。
2. ユースケースで **「Threads APIにアクセス」** を選んでアプリを作ります。
3. Threads のユースケースの設定画面で、次の5つの権限を追加します。
   `threads_basic` / `threads_content_publish` / `threads_read_replies` / `threads_manage_replies` / `threads_manage_insights`
4. 同じ設定画面で、**リダイレクト（コールバック）URL** に `https://localhost/` を登録します。
5. 「役割」→ Threadsテスターに、集客用の Threads アカウントを追加します。
6. Threads アプリ（またはWeb）で、設定 → アカウント → ウェブサイトのアクセス許可 の「招待」からテスター招待を承認します。
7. アプリの設定画面で **Threads アプリID** と **Threads アプリシークレット** を控えます。

> 画面の名前や場所は Meta 側で変わることがあります。見当たらない場合は
> 公式ドキュメント https://developers.facebook.com/docs/threads/get-started を確認してください。
> 自分のアカウントだけで使う場合、App Review（審査）は不要です。

### 1-3. 長期アクセストークンを取る

Mac のターミナルで、このフォルダに移動して次を実行します（追加インストール不要）。

```bash
python3 tools/get_token.py
```

1. 聞かれた順に「アプリID」「アプリシークレット」「リダイレクトURL（`https://localhost/`）」を入力
2. 表示されたURLをブラウザで開いて「許可」
3. 「このサイトにアクセスできません」と出ても大丈夫。**そのときのアドレスバーのURLを丸ごとコピー**して貼り付け
4. `THREADS_ACCESS_TOKEN`、`THREADS_USER_ID`、**失効日** が表示されます（失効日は 1-5 で使います）

トークンは60日で失効します。自動更新の仕組みは [8章](#8-トークンの更新取り直し) を参照。

### 1-4. Anthropic APIキー

1. https://console.anthropic.com/ でアカウントを作り、支払い方法を登録
2. 「API Keys」→「Create Key」で作成し、`sk-ant-…` で始まるキーを控える

費用の目安：週1回の下書き生成（Sonnet 5.5）＋コメント分類（Haiku 5.5）で **月数十円〜数百円**。
（Consoleの「Limits」で月の上限額を設定しておくと安心です）

### 1-5. Google スプレッドシートとサービスアカウント

1. Google スプレッドシートを新規作成（名前は自由。例「Threads集客」）。
   URL の `https://docs.google.com/spreadsheets/d/【ここ】/edit` の【ここ】が **SPREADSHEET_ID** です。
2. https://console.cloud.google.com/ でプロジェクトを作成。
3. 「APIとサービス」→「ライブラリ」で **Google Sheets API** を検索して「有効にする」。
4. 「IAMと管理」→「サービスアカウント」→「サービスアカウントを作成」（名前は例 `threads-bot`。ロールは不要）。
5. スプレッドシートの「共有」で、サービスアカウントのアドレス（`…@….iam.gserviceaccount.com`）を **編集者** で追加（通知はオフでOK）。
6. **鍵なし認証（Workload Identity 連携）** を設定します。鍵ファイルを作らず、GitHub Actions が実行のたびに Google から一時的な許可をもらう方式です
   （会社の Google Workspace では鍵の作成が組織ポリシーで禁止されていることが多いため、こちらを標準にしています）。
   Cloud Shell（コンソール右上の `>_` アイコン）で次を実行します。`PROJECT_ID`・`REPO`・`SA` は自分の値に置き換えてください。

   ```bash
   PROJECT_ID=（GCPのプロジェクトID）
   REPO=（GitHubのオーナー名/リポジトリ名）
   SA=threads-bot@${PROJECT_ID}.iam.gserviceaccount.com
   PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
   gcloud services enable iamcredentials.googleapis.com sts.googleapis.com --project=$PROJECT_ID
   gcloud iam workload-identity-pools create github --project=$PROJECT_ID --location=global --display-name="GitHub Actions"
   gcloud iam workload-identity-pools providers create-oidc github --project=$PROJECT_ID --location=global \
     --workload-identity-pool=github --issuer-uri="https://token.actions.githubusercontent.com" \
     --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
     --attribute-condition="assertion.repository=='${REPO}'"
   gcloud iam service-accounts add-iam-policy-binding $SA --project=$PROJECT_ID \
     --role=roles/iam.workloadIdentityUser \
     --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${REPO}"
   echo "GCP_WIF_PROVIDER=projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/providers/github"
   echo "GCP_SERVICE_ACCOUNT=${SA}"
   ```

7. 最後に表示された2行を、GitHub の **Settings → Secrets and variables → Actions → Variables** に登録します（Secrets ではありません。秘密の値ではないため）。
8. シートのタブは初回の `setup` で自動で作られます。作られた「システム」シートに、1-3 で表示された失効日を入れてください：

   | key | value |
   |---|---|
   | token_expires_at | 2027-01-22 10:00（←表示された失効日） |

   ※GH_PAT を登録する場合は、初回の自動更新後に自動で入るので空でもかまいません。

### 1-6. Discord Webhook

1. 通知を受けたい Discord サーバーのチャンネル → 「チャンネルの編集」→「連携サービス」→「ウェブフック」→「新しいウェブフック」
2. 「ウェブフックURLをコピー」したものが `DISCORD_WEBHOOK_URL` です。

### 1-7. GitHub に置く

1. https://github.com/new で **Private（非公開）** リポジトリを作成（例 `threads-auto`）。
2. このフォルダの中身を全部アップロード（「uploading an existing file」からドラッグ＆ドロップでも可）。
   `.github` フォルダも必ず含めてください（Macでは隠しフォルダなので Finder で `⌘ + Shift + .` で表示）。
3. リポジトリの **Settings → Secrets and variables → Actions**
   - 「Secrets」タブ →「New repository secret」で、上の表の値を1つずつ登録
   - 「Variables」タブ →「New repository variable」で `DRY_RUN` = `true` を登録（最初は必ず true）

### 1-8. （おすすめ）トークン自動更新用の GH_PAT

GH_PAT があると、Threadsトークンを毎週自動で更新し、GitHub Secrets も自動で書き換えます。
無い場合は失効が近づくと Discord に通知が来るので、手動で取り直します。

1. GitHub 右上アイコン → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token
2. Repository access：このリポジトリだけ
3. Permissions：**Secrets** を「Read and write」
4. 有効期限は最長に設定し、作ったトークンを `GH_PAT` として Secrets に登録
   （GH_PAT 自体の期限が来たら作り直してください）

### 1-9. config.yaml に求人情報と LINE URL を書く

GitHub 上で `config.yaml` を開き、鉛筆マークで編集します（[5章](#5-設定の変え方)参照）。
最低限、次を埋めてください。

- `job:` の各項目（特に `contract_type` の「〇〇」を整理済みの契約形態に）
- `line:` の `line_url_post` と `line_url_reply`（Lステップ等の流入経路URL）

---

## 2. 動作確認（DRY RUN）

DRY RUN 中は **Threads への投稿・返信・非表示を一切しません**。何をするはずだったかをログに出します。
（シートへの下書き追加・数値記録・Discord通知は行います。通知には【DRY RUN】が付きます）

1. GitHub のリポジトリ →「Actions」タブ → 左の「**手動実行**」→「Run workflow」
2. `job` = **setup**、`dry_run` = true で実行 → Discord に「🛠 セットアップ確認」が届き、全部 ✅ ならOK
3. 次に `job` = **all** で実行 → 全ジョブが通しで動きます
   - スプレッドシート「投稿キュー」に下書き21本が入る
   - 各ジョブのログ（実行結果をクリック → run → 実行）に「[DRY RUN] 〜するはずだった」と出る
4. 赤い ❌ が出た場合は [7章](#7-よくあるエラー) を見てください

---

## 3. 本番スタート

1. Settings → Secrets and variables → Actions → Variables で `DRY_RUN` を **false** に変更
2. これで自動実行が本番で動きます。最初の数日は Discord と Threads をこまめに確認してください。

自動実行のスケジュール（日本時間）：

| ワークフロー | いつ | 内容 |
|---|---|---|
| 15分ごと（投稿・返信） | 7:00〜22:45 の15分ごと | 承認済み投稿 → コメント返信 |
| 毎日（数値記録・レポート） | 毎日 23:30 | 数値記録 → 日次レポート |
| 毎週（振り返り・下書き生成） | 毎週月曜 9:00 | 振り返り → 翌週分の下書き |
| 毎週（トークン管理） | 毎週木曜 10:00 | 失効チェック・自動更新 |

---

## 4. 毎日の使い方

### 下書きを承認する（スマホでOK）

1. Google スプレッドシートアプリで「投稿キュー」を開く
2. 本文を読み、直したいところは **本文のセルを直接編集**（編集後の本文が投稿されます）
3. OKなら `status` を **承認** に（プルダウンで選べます）。使わないものは **却下**
4. 予定日時を過ぎた次の15分枠で投稿され、`投稿済み` になって投稿IDが入ります

| status | 意味 |
|---|---|
| 下書き | AIが作っただけ。投稿されない |
| 承認 | 予定日時になったら投稿される |
| 投稿済み | 投稿完了（投稿IDあり。二度と投稿されない） |
| 失敗 | 投稿できなかった（「エラー」列に理由）。直して「承認」に戻すと再投稿 |
| 却下 | 使わない |

- 本文中の `{line_url}` は投稿時に LINE の URL に置き換わります。消さないでください。
- 自分で書いた投稿を足したいときは、行を追加して id（何でもよい）・予定日時（`2026-12-01 12:15` の形）・本文・status=承認 を入れればOK。
- 画像付きにしたいときは「画像URL(任意)」に、ネット上で公開されている画像のURL（https://…jpg など）を入れます。

### Discord に届くもの

- 👀 要確認コメント（雑談・判断できないもの。必要なら Threads アプリで手動返信）
- 📊 日次レポート（毎晩）
- 📈 週次の振り返りと投稿タイプ比率の提案（**自動では変えません**）
- ❌ 投稿失敗・⚠️ エラー・🔑 トークン関連

### 返信ログ

「返信ログ」シートに、すべてのコメントと判定・対応（返信済み／非表示／要確認／返信しない）が残ります。
保存するのは Threads のユーザー名とコメント本文だけです。

---

## 5. 設定の変え方

設定はすべて `config.yaml` にあります。各項目に日本語の説明が書いてあります。

1. GitHub のリポジトリで `config.yaml` をクリック
2. 右上の **鉛筆マーク**（Edit this file）
3. 書き換えて、右上の「**Commit changes…**」→ もう一度「Commit changes」
4. 次の実行から反映されます

よく変える項目：

| やりたいこと | 変える場所 |
|---|---|
| 投稿時刻を変える | `posting.times` |
| 承認なしで自動投稿 | `posting.auto_approve: true`（おすすめしません） |
| 投稿タイプの比率 | `posting.type_ratio` |
| 日給・エリアなどの求人情報 | `job:` |
| 日給以外の魅力（社保・昇給・寮など） | `job.strengths`（事実だけ） |
| お金の話の計算（日給の例・月の出勤日数） | `job.wage_examples` / `job.monthly_work_days` |
| 投稿に使わせない言葉（会社名など） | `banned_phrases` |
| 働く人の声を追加 | `job.voices`（本人の了承を得た実際の声だけ） |
| LINE URL | `line:` |
| 返信の文面 | `reply.templates_interest` / `reply.answers` / `reply.answer_closings` |
| 反応するキーワード | `reply.interest_keywords` / `reply.question_keywords` |
| NGワード | `ng_words` |

### 設定を変えたあと、予定済みの投稿にも反映したいとき

GitHub の「Actions」→「手動実行」→「Run workflow」で job を選びます。

| job | すること |
|---|---|
| `approve` | 下書きをまとめて承認（予定時刻を過ぎた下書きは却下） |
| `rewrite` | 予定の投稿のうち、NGワード・使えない表現に引っかかるものだけ書き直す（status はそのまま） |
| `refresh` | 明日以降の未投稿分を、今の設定で全部作り直す（承認済みだったものは承認のまま） |
| `regenerate` | これから先の「下書き」だけを消して作り直す（承認済みは残す） |

**注意**：行頭のスペース（インデント）をずらすと読めなくなります。保存後に「テスト」ワークフローが ❌ になったら、直前の変更を見直してください。

---

## 6. 止め方

| 止め方 | 手順 | 用途 |
|---|---|---|
| **全部いったん止める** | Settings → Secrets and variables → Actions → Variables で `PAUSE` = `true` を追加（再開は `false` にするか削除） | 一番かんたん |
| 投稿・返信だけ止める | Variables の `DRY_RUN` を `true` に | 様子見したいとき |
| 特定の自動実行だけ止める | Actions → 左で対象のワークフロー → 右上「…」→ **Disable workflow** | 例：返信だけ止めたい |
| 特定の投稿だけ止める | シートの status を「却下」に | |

---

## 7. よくあるエラー

| Discord / ログに出る内容 | 原因と対処 |
|---|---|
| 必要なSecretsが未設定です | 表示された名前の Secret を登録（名前のスペルも確認） |
| スプレッドシートに接続できません | `SPREADSHEET_ID` の間違い、またはサービスアカウントの `client_email` をスプレッドシートに「編集者」で共有していない |
| スプレッドシートに接続できません（Permission denied / 403） | サービスアカウントがシートに「編集者」で共有されているか、Variables の `GCP_WIF_PROVIDER`・`GCP_SERVICE_ACCOUNT` が正しいかを確認 |
| Threads: HTTP 400 … Invalid OAuth access token / Session has expired | トークンの失効・貼り間違い → [8章](#8-トークンの更新取り直し) |
| Threads: HTTP 403 / 権限エラー | Metaアプリに5つの権限が入っているか、テスター招待を承認したか確認 |
| LINE URL（line_url_post）が config.yaml に未設定です | `config.yaml` の `line.line_url_post` を入れて、status を「承認」に戻す |
| NGワードを含みます | 本文を直して status を「承認」に戻す |
| 下書きが21本より少ない／作れなかった枠がある | AIの下書きがルール違反（文字数・NG語など）で3回作り直しても通らなかった枠。手で書き足してOK |
| Claude: 呼び出しに失敗（credit / billing） | Anthropic Console の残高・支払い方法を確認 |
| 投稿上限（250件）／返信上限（1,000件） | 24時間で自然に回復します |
| 「テスト」ワークフローが ❌ | 直前に編集した `config.yaml` の書き方（インデント・引用符）を確認 |

ログの見方：Actions → 対象の実行 → `run` → `実行` を開くと、日本語のログが見られます（トークン等は `***` で隠れます）。

---

## 8. トークンの更新・取り直し

- **GH_PAT あり**：毎週木曜に自動更新し、GitHub Secrets も自動で書き換えます。Discord に「🔑 自動更新しました」が届きます。
- **GH_PAT なし**：失効14日前から Discord に警告が来ます。届いたら次の手順で取り直してください。

取り直し手順：
1. [1-3](#1-3-長期アクセストークンを取る) の `python3 tools/get_token.py` をもう一度実行
2. GitHub の Secrets で `THREADS_ACCESS_TOKEN` を新しい値に更新（Update）
3. 新しい失効日を保存：Actions →「手動実行」→ `job` = token、`set_token_expires_at` に失効日（例 `2027-03-23 00:00`）を入れて実行
   （スプレッドシート「システム」シートの `token_expires_at` を直接書き換えても同じです）

失効警告のテスト：Actions →「手動実行」→ `job` = token、`fake_token_expires_at` に `今日から7日後の日付`（例 `2026-12-01 00:00`）を入れて実行 → Discord に警告が届けばOK（このときトークン更新はしません）。

---

## 9. 知っておくべき制約

- **GitHub Actions の時刻は数分〜十数分遅れることがあります**（混雑時）。「15分以内に返信」は目安です。
- **夜間（22:45〜7:00）は15分ごとの実行を止めています**。夜のコメントへの返信は朝7時以降になります。
  理由：非公開リポジトリの無料枠（GitHub Free で月 $12 分 ≒ Linuxで約2,000分）に収めるため。
  15分ごと×24時間にすると月約2,900分になり、超過分は1分あたり約$0.006（月数百円程度）かかります。
  24時間動かしたい場合は `.github/workflows/frequent.yml` の cron を `"*/15 * * * *"` に変更してください。
- **投稿ごとのリンククリック数は Threads API では取れません**。API で取れるのはアカウント全体の「URL別クリック数」だけなので、日次では LINE の URL へのクリック合計を記録しています。投稿ごとの効果は、Lステップ等の流入経路分析で見てください（`line.add_tracking_params: true` にすると `?src=threads&pid=投稿ID` が付きます。LINE側が対応している場合だけ）。
- コメント取得は **ポーリング方式**（15分ごとに取りに行く）です。Webhook方式は App Review とビジネス認証が必要なため将来対応。`threads_bot/comment_source.py` に同じ形のクラスを作れば差し替えられます。
- 返信は「自分の投稿へのコメント」だけ。**他人の投稿への自動返信・自動フォロー・自動いいねはしません**（アカウント停止リスクのため）。
- DM は送りません。すべて LINE に案内します。
- AI は config に書いた事実だけを使い、**架空の体験談・誇大な収入表現は作らない**ように指示・チェックしています。それでも投稿前に必ず人の目で確認してください（そのための承認フローです）。

---

## 10. 完成チェックリスト（受け入れ条件）

| 条件 | 確認方法 |
|---|---|
| DRY_RUN で全ジョブが動く | 手動実行 `job=all`, `dry_run=true` が ✅ |
| 週次で21本の下書き・NGワードなし | 上の実行後、「投稿キュー」に下書き21本 |
| 承認 → 次の15分枠で投稿 | `DRY_RUN=false` にして1本を承認（予定日時を現在より前に）→ 15〜30分後に「投稿済み」 |
| 「興味あります」→ LINE URL付き返信 | テスト用アカウントで投稿にコメント → 次の15分枠で返信 |
| 同じ人の2回目は返信しない | 同じアカウントでもう一度コメント → 返信ログに「同じ人へ自動返信済み」 |
| NG語コメントは非表示 | 「身分証不要？」などとコメント → 非表示になり、返信ログに「非表示」 |
| 日次レポート | 手動実行 `job=insights` → Discord に📊 |
| トークン失効警告 | [8章](#8-トークンの更新取り直し) のテスト |

---

## 開発者向けメモ

```
threads_bot/
  __main__.py        実行入口（python -m threads_bot <job>）
  config.py          config.yaml と環境変数
  threads_api.py     公式Threads APIクライアント（DRY_RUN時は書き込みしない）
  store.py           スプレッドシート（MemoryStoreはテスト用）
  classifier.py      コメント判定（ルール → Claude）と返信方針
  comment_source.py  コメント取得（ポーリング。Webhook化はここを差し替え）
  generator.py       下書き生成（媒体非依存）
  learning.py        伸びた投稿の抽出・比率提案
  textcheck.py       NGワード・文字数・絵文字・ハッシュタグ
  jobs/              setup / post / reply / weekly / insights / token
tools/get_token.py   初回のトークン取得
tests/               pytest
```

ローカルでテスト：

```bash
pip install -r requirements.txt -r requirements-dev.txt && python -m pytest -q
```
