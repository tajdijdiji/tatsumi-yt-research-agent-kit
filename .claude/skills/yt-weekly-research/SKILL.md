---
name: yt-weekly-research
description: 決まったキーワード・競合チャンネルのリサーチを毎週自動で回す仕組みを作る（cron / launchd / Windows タスク スケジューラ）。「毎週リサーチして」「定期実行にしたい」「自動で回して」と言われたときに使う。
---

# yt-weekly-research

## 手順
1. 持ち主に決めてもらう
   - 毎週見るキーワード（3つまで）と競合（3つまで）
   - 曜日と時刻（パソコンが起きている時間）
2. `scripts/weekly_research.sh` の先頭の KEYWORDS と CHANNELS を書き換える
3. 手で1回動かして、research/ にファイルが増えることを確かめる
   ```
   bash scripts/weekly_research.sh
   ```
   - キー無しで試すなら `DRY_RUN=1 bash scripts/weekly_research.sh`
4. 定期実行に登録する（パスは必ず絶対パス。定期実行はホームフォルダから動くため、相対パスは失敗する）
   - Mac / Linux: `crontab -e` に1行足す（例: 毎週月曜 9:00）
     ```
     0 9 * * 1 /bin/bash /絶対パス/tatsumi-yt-research-agent-kit/scripts/weekly_research.sh >> /絶対パス/tatsumi-yt-research-agent-kit/research/weekly.log 2>&1
     ```
   - Windows: タスク スケジューラで「基本タスクの作成」→ 操作に Git Bash の bash.exe と上の sh を指定
5. 登録したら `crontab -l` で載っているか確かめる

## 決まり
- 自動で行うのは「データを集めてファイルを作る」まで。企画を決める・投稿するのは人
- 週1回・数キーワードなら search 枠（1日100回）の範囲に十分収まる。増やす前に quota で見積もる
- パソコンがスリープ・電源オフだと動かない。持ち主にそれを伝える
- スクリプトは毎回 30日を過ぎたデータを消す（clean --yes）

## 報告
- 登録した行（cron の1行）と、次に動く日時
