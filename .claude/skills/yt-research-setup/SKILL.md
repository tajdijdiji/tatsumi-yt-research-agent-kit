---
name: yt-research-setup
description: YouTube リサーチキットの初回セットアップと環境チェック。「リサーチの準備をして」「セットアップして」「APIキーを入れたい」「動くか確認して」と言われたとき、または ytr.py がキーや環境のエラーで止まったときに使う。
---

# yt-research-setup

## 手順
1. 環境チェック
   ```
   python3 scripts/ytr.py check
   ```
   - Python が 3.8 未満なら、python.org から入れ直すよう伝える
2. APIキーが「なし」なら、持ち主にこの順で案内する（キーそのものは画面に出させない）
   1. https://console.cloud.google.com/ を開き、プロジェクトを作る
   2. 「APIとサービス」→「ライブラリ」で「YouTube Data API v3」を探して「有効にする」
   3. 「APIとサービス」→「認証情報」→「認証情報を作成」→「APIキー」
   4. 作ったキーの「APIの制限」で YouTube Data API v3 だけに絞る（漏れたときの被害を減らす）
   5. ターミナルで `cp .env.example .env` を実行し、.env をテキストエディタで開いて `YOUTUBE_API_KEY=` の後ろに貼る
   - あなた（Claude）は .env を開かない。持ち主に貼ってもらう
3. キー無しでも動きを見せる
   ```
   python3 scripts/selftest.py
   ```
   「結果: OK」なら、架空データで全コマンドが動いている
4. キーを入れたあと、1回だけ本番で試す（search を1回使う）
   ```
   python3 scripts/ytr.py search "やってみたいジャンルの言葉" --max 10
   ```

## よくあるエラー
- 「YouTube Data API v3 が有効になっていません」→ 手順2-2 をやり直す。有効にした直後は反映に少し時間がかかることがあるので、少し待ってから試す
- 「APIキーが正しくありません」→ .env の前後に空白や引用符が入っていないか
- 「今日の利用枠を使い切りました」→ 太平洋時間の0時に戻る。翌日に回す

## 報告
- check の結果（OK/NG）と、NG ならどこで止まったか
