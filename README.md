# 【永久保存版】YouTubeのリサーチ 完全丸投げ自動化エージェント構築キット

YouTube の「ジャンル選び・競合調べ・ネタ探し」を、Claude Code にまるごと任せるためのキットです。

## これで何ができるか

- 「どのジャンルで始める？」を、公式データで見比べて決められます
- 競合チャンネルや伸びている動画を、毎回同じ形のレポートにまとめてもらえます
- 集めたデータから「出典つきの企画案」まで作り、丸写しや誇張がないかを自動で点検します

YouTube へ投稿・コメントなどの書き込みは一切しません。データを読むだけです。

## 必要なもの

- **Claude Code**（有料。Anthropic の Pro / Max プランなど。料金は公式サイトで確認してください）
- **Python 3.8 以上**（無料。Mac には最初から入っていることが多いです）
- **Google アカウント**と **YouTube Data API v3 の APIキー**（無料で作れます。決められた利用枠の範囲で使います）
- 追加のライブラリは要りません（pip install 不要）

APIキーが無くても、架空のサンプルデータで全部の動きを試せます。

## 5分セットアップ

ターミナルに、1行ずつコピーして貼り付けてください。

```
git clone https://github.com/tajdijdiji/tatsumi-yt-research-agent-kit.git
cd tatsumi-yt-research-agent-kit
python3 scripts/selftest.py
```

最後に「結果: OK」と出れば、キットは動いています（ここまでAPIキー不要）。

### APIキーを入れる

1. https://console.cloud.google.com/ を開き、新しいプロジェクトを作ります
2. 「APIとサービス」→「ライブラリ」で「YouTube Data API v3」を探し、「有効にする」を押します
3. 「APIとサービス」→「認証情報」→「認証情報を作成」→「APIキー」を押します
4. できたキーの「APIの制限」で、YouTube Data API v3 だけに絞っておくと安心です
5. ターミナルで次を実行し、できた `.env` をテキストエディタで開いて、`YOUTUBE_API_KEY=` の後ろにキーを貼ります

```
cp .env.example .env
python3 scripts/ytr.py check
```

「APIキー: あり」と出れば準備完了です。キーは画面に表示されません。

### Claude Code を開く

```
claude
```

このフォルダで開くと、Claude Code が `CLAUDE.md`・スキル・サブエージェントを自動で読み込みます。
最初に `CLAUDE.md` の「持ち主のこと」の【】を埋めると、企画の質が上がります（Claude Code に「CLAUDE.md の持ち主のことを一緒に埋めて」と頼んでも大丈夫です）。

## 使い方（Claude Code にこう話しかける）

**ジャンルを決めたいとき**

> 「家計簿」「一人キャンプ」「シニアのスマホ活用」の3つで、どのジャンルが始めやすいか比べて

**伸びている動画を知りたいとき**

> 「家計簿」で最近90日に伸びている動画を調べて、気づきを3つ教えて

**競合を調べたいとき**

> @〇〇〇 と @△△△ のチャンネルを調べて、まねできる型と、私ならではの差を出して

**企画まで作ってほしいとき**

> さっきのリサーチから企画を5つ作って。規約チェックまでやって

**毎週自動で回したいとき**

> 毎週月曜の朝9時に「家計簿」と「節約」のリサーチを自動で回したい

手で動かすこともできます。

```
python3 scripts/ytr.py search "家計簿" --days 90
python3 scripts/ytr.py channel @ハンドル名
python3 scripts/ytr.py compare "家計簿" "一人キャンプ" "スマホ"
python3 scripts/ytr.py board research/<さっきのファイル>.json
```

キー無しで試すときは、どれも最後に `--dry-run` を付けます。

## 中に入っているもの

**スキル（.claude/skills/）**

- yt-research-setup … 初めての準備と環境チェック
- yt-genre-compare … ジャンル候補を2〜5個見比べる
- yt-keyword-research … 1つのキーワードで伸びている動画を集める
- yt-competitor-research … 競合チャンネルの最近の動画を調べる
- yt-idea-board … 出典つきの企画ボードを作って点検する
- yt-weekly-research … 毎週のリサーチを定期実行にする

**サブエージェント（.claude/agents/）**

- yt-data-collector … データを集める係
- yt-research-analyst … 事実と仮説を分けて分析する係
- yt-idea-planner … 企画ボードを埋める係
- yt-policy-checker … 規約・丸写し・誇張を点検する係

**スクリプト（scripts/）**

- ytr.py … 本体。公式APIで集めて、Markdown・CSV・JSON で保存します
- selftest.py … キー無しで全コマンドを試す動作確認
- weekly_research.sh … 毎週のリサーチ用（cron などから呼びます）

**見本（examples/）**

- sample_api/ … 動作確認用の架空データ（実在のチャンネルではありません）
- output/ … 架空データで作ったレポートの見本
- idea_board_filled.md … 企画ボードの記入例

できたレポートは `research/` に保存されます。CSV は Excel や Google スプレッドシートでそのまま開けます。

## 利用枠（クォータ）のこと

YouTube Data API には、1日に使える量の上限があります（2026年12月5日に公式ドキュメントで確認）。

- 検索（search）は、1日100回まで
- それ以外（動画・チャンネルの情報など）は、合わせて1日10,000まで。1回につき1を使います
- 太平洋時間の0時（日本時間の16時か17時）に戻ります

このキットでは、キーワード1つで検索1回と、ほかに数回を使います。競合チャンネルの調査は検索を使いません。
始める前に `python3 scripts/ytr.py quota --keywords 3` で見積もれます。
上限は変わることがあります。最新は公式の [Quota Calculator](https://developers.google.com/youtube/v3/determine_quota_cost) で確かめてください。

## よくあるつまずき

**「YOUTUBE_API_KEY がありません」**
`.env` が無いか、キーを貼っていません。`cp .env.example .env` をしてから貼ってください。

**「YouTube Data API v3 が有効になっていません」**
セットアップの2をやり直してください。有効にした直後は、少し待ってから試してください。

**「APIキーが正しくありません」**
貼るときに前後に空白や「"」が入っていないか見てください。

**「今日の利用枠を使い切りました」**
翌日（日本時間の夕方以降）に戻ります。キーワードを減らして分けて実行してください。

**定期実行が動かない**
パスを絶対パスで書いているか、パソコンがスリープしていないかを確かめてください。定期実行はホームフォルダから動くので、相対パスだと失敗します。

**python3 が見つからない（Windows）**
`python` で試すか、python.org から入れ直して「Add Python to PATH」にチェックを入れてください。

## 注意（規約と使い方のルール）

**データの取り方**
YouTube の画面を自動で読み込む（スクレイピング）のではなく、公式の YouTube Data API だけを使います。
使う前に [YouTube API サービス利用規約](https://developers.google.com/youtube/terms/api-services-terms-of-service) と [デベロッパー ポリシー](https://developers.google.com/youtube/terms/developer-policies) を読んでください。

**数字の扱い**
デベロッパー ポリシーでは、APIで取った統計データを30日を超えて保存しないことや、APIのデータから独自の指標を作らないことが求められています。
このキットは、数字を API の値そのままで表示し、取得日時を付け、`python3 scripts/ytr.py clean --yes` で30日を過ぎたデータを消します。

**根拠（YouTube API サービス デベロッパー ポリシーの原文）**

確認日: 2026-12-05（下の3ページの英語の原文を開いて確認。ページの「最終更新」は developer-policies が 2026-11-06 UTC、ほか2つが 2026-09-14 UTC）
根拠 URL
- デベロッパー ポリシー本文: https://developers.google.com/youtube/terms/developer-policies （III.E.2・III.E.4.b〜d・III.E.4.g・III.E.4.h・III.L・IV 定義）
- ポリシーの公式ガイド: https://developers.google.com/youtube/terms/developer-policies-guide （「Only offer metrics that are available via YouTube's API services」の節）
- 派生指標と保存の追加ポリシー: https://developers.google.com/youtube/terms/derived-metrics-policy
- API サービス利用規約: https://developers.google.com/youtube/terms/api-services-terms-of-service

原文の要点
- IV 定義: ログイン（User Credentials）無しで取れる API データ＝「Non-Authorized Data」。API キーで取る他チャンネルの再生回数・登録者数・題名などはこれにあたる。本人が OAuth で許可して取るデータ＝「Authorized Data」
- III.E.4.d: Non-Authorized Data は、必要な分だけ一時的に保存してよいが 30 暦日を超えない。30 日を過ぎたら削除するか取り直す
- III.E.4.b: 「Non-Authorized Data として取った統計を 30 日を超えて保存してはならない」。例として「チャンネル所有者の許可なく、登録者数を 30 日を超えて保存してはならない」
- III.E.4.e・f: 保存したデータは今の値に近づける努力をし、表示は最新の値で。過去の値を出すときは「いつの値か」が分かる形で
- III.E.4.h: API データを独自に計算した似た数字で置き換えない／API データから新しい指標・派生データを作らない。API 以外の数字を並べて出すときは、YouTube のデータではなく自分の製品のものだと、はっきり示す
- ガイドの禁止例: 独自に計算した平均や比率でチャンネルに独自の「スコア」を付ける／チャンネル間で再生を順位付け・追跡してゲーム化する／ほかのデータと混ぜる。
  ガイドの「使ってよい」例: API データだけを足す・引く・平均・掛ける・割る程度で組み合わせたもの（例: 再生回数などで並べた上位の動画、増えた・減った登録者数、平均の長さ）。外部のデータは混ぜない
- III.E.2: API データは、同じコンテンツ所有者（YouTube と契約した所有者）のチャンネル以外は集計しない。YouTube の事業（利用・収益など）を推し量る目的で集計しない
- III.L と追加ポリシー: 派生指標を作ることや、統計を最長 36 か月保存できる特例は、監査を受けて申請し、承認された開発者だけ。このキットの利用者は承認を受けていない前提で作っています

このキットでの扱い（2026-12-05 に見直しました）
- 他チャンネルの数字は API の値そのまま（再生回数・高評価数・コメント数・登録者数）と取得日時だけを出します。比率・倍率・スコアは作りません
- 以前の版にあった「再生回数がチャンネル登録者数を上回っている動画」の判定と本数は外しました（再生と登録者の比べは、API の数字から新しい指標を作ることにあたるため）。かわりに「登録者1万人未満のチャンネルの動画」を再生回数の多い順に、両方の数字を並べて載せ、見比べは人が行います
- 並べ替え（再生回数の多い順）・本数の数え上げ・登録者1万人未満などのしきい値での絞り込みは、このキットが行ったもので YouTube の指標ではないと、各レポートの冒頭に明記しています
- 保存は取得から30日まで。`clean` は --days に30より大きい値を入れても30日で消し、取得日はファイル名の日時と更新日時の古いほうで判断します。毎週のスクリプトも最後に clean を回します
- 30日を過ぎても残す企画ボードには、他チャンネルの題名・数字を写さず URL だけを載せます
- このキットは自分のチャンネルの非公開の数字（Analytics）を扱いません。自分のチャンネルの数字を本人の許可（OAuth）で取るのは「Authorized Data」で、III.E.4.b により本人の同意の範囲で保存できる（30日ごとに許可が続いているかの確認が必要）別の扱いです。分析キット（tatsumi-yt-analytics-agent-kit）を使ってください

**まねしてよいもの・いけないもの**
競合から学ぶのは「テーマ」と「切り口の型」だけです。他人の動画・音声・サムネ・台本・タイトルをそのまま使うこと、転載や無断の切り抜きはしないでください。
YouTube のスパム・欺瞞行為・詐欺に関するポリシーや、収益化の「再利用されたコンテンツ」のルールに反する使い方（同じ中身の量産、なりすまし、内容と違う釣りタイトルなど）は勧めません。

**収益について**
このキットはリサーチを楽にする道具です。再生回数や収益を約束するものではありません。

**APIキーの管理**
`.env` は `.gitignore` に入っていて、GitHub には上がりません。キーを人に見せたり、チャットに貼ったりしないでください。

## ライセンス

MIT License（LICENSE を参照）。外部のライブラリは使っていません。
