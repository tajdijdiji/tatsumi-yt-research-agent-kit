#!/bin/bash
# 毎週のリサーチを回すスクリプト（cron / launchd / タスク スケジューラから呼ぶ）
# 下の KEYWORDS と CHANNELS を書き換えて使います。
# キー無しで試す: DRY_RUN=1 bash scripts/weekly_research.sh
set -u

KEYWORDS=("家計簿" "節約")          # 毎週見るキーワード（3つまで推奨）
CHANNELS=("@sample-camp-lab")        # 毎週見る競合（@ハンドル / UC... ）

# どこから呼ばれても動くように、このファイルの場所から絶対パスを作る
KIT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PY="$(command -v python3 || echo /usr/bin/python3)"
EXTRA=()
[ "${DRY_RUN:-0}" = "1" ] && EXTRA=(--dry-run)

echo "=== $(date '+%Y-%m-%d %H:%M') weekly research start"
status=0
"$PY" "$KIT_DIR/scripts/ytr.py" quota --keywords "${#KEYWORDS[@]}" --channels "${#CHANNELS[@]}" || exit 1
for kw in "${KEYWORDS[@]}"; do
  "$PY" "$KIT_DIR/scripts/ytr.py" search "$kw" --days 7 ${EXTRA[@]+"${EXTRA[@]}"} || status=1
done
for ch in "${CHANNELS[@]}"; do
  "$PY" "$KIT_DIR/scripts/ytr.py" channel "$ch" --max 20 ${EXTRA[@]+"${EXTRA[@]}"} || status=1
done
# 30日を過ぎた取得データを消す（YouTube API デベロッパーポリシー対応）
"$PY" "$KIT_DIR/scripts/ytr.py" clean --yes
echo "=== done (status=$status)"
exit $status
