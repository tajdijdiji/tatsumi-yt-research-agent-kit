#!/usr/bin/env python3
"""selftest.py - APIキー無しで、キットの全コマンドが動くかを架空データで確かめる。

  python3 scripts/selftest.py

一時フォルダに書き出すので research/ は汚れません。ネット通信もしません。
"""
import glob
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YTR = [sys.executable, os.path.join(ROOT, "scripts", "ytr.py")]
results = []


def run(name, args, expect=0):
    p = subprocess.run(YTR + args, capture_output=True, text=True, env=dict(os.environ, YOUTUBE_API_KEY=""))
    ok = p.returncode == expect
    results.append((ok, name, p.returncode, expect))
    if not ok:
        print("--- %s の出力\n%s%s" % (name, p.stdout, p.stderr))
    return p


def main():
    tmp = tempfile.mkdtemp(prefix="ytr_selftest_")
    o = ["--out", tmp]
    run("search（架空データ）", ["search", "節約 家計簿", "--dry-run"] + o)
    run("channel（@ハンドル）", ["channel", "@sample-camp-lab", "--dry-run"] + o)
    run("channel（URL形式）", ["channel", "https://www.youtube.com/@sample-solo-camp", "--dry-run"] + o)
    run("channel（存在しない→エラー）", ["channel", "@no-such-channel", "--dry-run"] + o, expect=1)
    run("compare（3ジャンル）", ["compare", "節約", "キャンプ", "スマホ", "--dry-run"] + o)
    run("search（キー無し・dry-runなし→止まる）", ["search", "テスト"] + o, expect=1)
    run("quota（見積もり）", ["quota", "--keywords", "3", "--channels", "2"])
    run("quota（枠オーバー→1）", ["quota", "--keywords", "500"], expect=1)

    src = sorted(glob.glob(os.path.join(tmp, "*_search_*.json")))[0]
    rows = json.load(open(src, encoding="utf-8"))["rows"]
    assert rows and all(r["fetched_at"] for r in rows), "取得日時が入っていない"
    board = os.path.join(tmp, "board.md")
    run("board（ひな形）", ["board", src, "--out", board])
    run("check-board（ひな形のまま→NG）", ["check-board", board, "--source", src], expect=1)

    good = os.path.join(tmp, "good.md")
    with open(good, "w", encoding="utf-8") as f:
        f.write(open(os.path.join(ROOT, "examples", "idea_board_filled.md"), encoding="utf-8").read())
    run("check-board（記入例→OK）", ["check-board", good, "--source", src])

    copy = os.path.join(tmp, "copy.md")
    with open(copy, "w", encoding="utf-8") as f:
        f.write("### 企画1\n- 仮タイトル: %s\n- 参考: %s\n- 学んだ型: 公開\n- 自分だけの要素: 自分の家計簿を3か月つけた記録\n"
                % (rows[0]["title"], rows[0]["url"]))
    run("check-board（タイトル丸写し→NG）", ["check-board", copy, "--source", src], expect=1)

    old = os.path.join(tmp, "20250101-0000_search_old.json")
    open(old, "w").write("{}")
    os.utime(old, (0, 0))
    run("clean（30日超を削除）", ["clean", "--yes", "--out", tmp])
    results.append((not os.path.exists(old), "clean 後に古いファイルが消えた", "-", "-"))
    results.append((os.path.exists(good), "clean は企画ボードを消さない", "-", "-"))

    # YouTube API デベロッパー ポリシー（README「根拠」）に沿っているかを中身で確かめる
    md = open(src[:-5] + ".md", encoding="utf-8").read()
    results.append(("上回" not in md and "倍" not in md and "比率" not in md.split("> ")[0], "レポートに独自の指標（比率・倍率・上回り判定）が無い", "-", "-"))
    btxt = open(board, encoding="utf-8").read()
    results.append((rows[0]["title"] not in btxt and "再生 " not in btxt, "企画ボードに他チャンネルの題名・数字を写さない", "-", "-"))
    old31 = os.path.join(tmp, "20250101-0000_channel_old31.json")
    open(old31, "w").write("{}")
    os.utime(old31, (0, 0))
    run("clean（--days 90 でも30日で消す）", ["clean", "--yes", "--days", "90", "--out", tmp])
    results.append((not os.path.exists(old31), "保存期限は30日より長くできない", "-", "-"))

    for ok, name, code, exp in results:
        print("%s  %s" % ("OK" if ok else "NG", name) + ("" if ok else "（終了コード %s / 期待 %s）" % (code, exp)))
    bad = [r for r in results if not r[0]]
    print("結果: " + ("OK（%d項目）" % len(results) if not bad else "NG %d項目" % len(bad)))
    print("出力の見本: " + tmp)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
