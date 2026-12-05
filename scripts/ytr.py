#!/usr/bin/env python3
"""ytr.py - YouTube リサーチ丸投げキットの本体（標準ライブラリのみ・Python 3.8+）

YouTube Data API v3（公式API）で公開データだけを取り、
CSV / JSON / Markdown のリサーチ資料を作ります。

  python3 scripts/ytr.py check
  python3 scripts/ytr.py search "キーワード" --days 90
  python3 scripts/ytr.py channel @handle
  python3 scripts/ytr.py compare "ジャンルA" "ジャンルB" "ジャンルC"
  python3 scripts/ytr.py board research/<ファイル>.json
  python3 scripts/ytr.py check-board research/<ボード>.md
  python3 scripts/ytr.py clean

APIキーが無くても --dry-run で examples/sample_api の架空データを使って全部試せます。

方針（YouTube API デベロッパーポリシーに合わせています）
- 数字は API の値をそのまま出します。独自の指標（比率・スコア）は作りません。
- 取ったデータには取得日時を付け、30日を過ぎたら clean で消します（--days に30より大きい値を入れても30で消します）。
- 再生回数と登録者数の比べ（比率・「上回った」判定）もしません。両方の数字を並べ、見比べは人が行います。
- 長く残す企画ボードには、他チャンネルの題名・数字を写さず URL だけを載せます。
- 根拠: developers.google.com/youtube/terms/developer-policies III.E.4.b・d・h（2026-12-05 原文確認。README「規約について」）
- 投稿・コメント・高評価など「書き込み」は一切しません。
"""
import argparse
import csv
import datetime as dt
import difflib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_DIR = os.path.join(ROOT, "examples", "sample_api")
API_BASE = "https://www.googleapis.com/youtube/v3/"
DISCLOSURE = (
    "数字（再生回数・高評価数・コメント数・登録者数）は YouTube Data API の値をそのまま載せています（取得日時つき）。"
    "件数の数え上げや並べ替えはこのキットが行ったもので、YouTube の公式指標ではありません。"
)
RETENTION_DAYS = 30

# 1回あたりの消費量（公式: https://developers.google.com/youtube/v3/determine_quota_cost 2026-12-05 確認）
# search.list は専用の枠（1日100回）。それ以外は合計 10,000/日 の枠から 1 ずつ。
COST = {"search": 1, "videos": 1, "channels": 1, "playlistItems": 1}
SEARCH_DAILY_LIMIT = 100
OTHER_DAILY_LIMIT = 10000


# ---------------------------------------------------------------- 共通

def now_utc():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def pt_today():
    """クォータは太平洋時間の0時に戻る。夏時間は考えず UTC-8 で概算。"""
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=8)).strftime("%Y-%m-%d")


def load_env():
    """リポジトリ直下の .env を読む（値は画面に出さない）。"""
    path = os.path.join(ROOT, ".env")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def out_dir(arg):
    d = os.path.abspath(os.path.expanduser(arg)) if arg else os.path.join(ROOT, "research")
    os.makedirs(d, exist_ok=True)
    return d


def slug(text):
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", text).strip("_")
    return s[:40] or "research"


def die(msg, code=1):
    print("エラー: " + msg, file=sys.stderr)
    sys.exit(code)


def iso_duration_to_text(s):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return ""
    d, h, mi, se = (int(x or 0) for x in m.groups())
    h += d * 24
    return "%d:%02d:%02d" % (h, mi, se) if h else "%d:%02d" % (mi, se)


def iso_duration_to_sec(s):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return 0
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def to_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def fmt_num(v):
    return "非公開" if v is None else "{:,}".format(v)


# ---------------------------------------------------------------- クォータ記録

def quota_log_path():
    return os.path.join(ROOT, "research", ".quota_log.json")


def quota_load():
    p = quota_log_path()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("date") == pt_today():
                return data
        except (ValueError, OSError):
            pass
    return {"date": pt_today(), "search": 0, "other": 0}


def quota_add(endpoint):
    data = quota_load()
    key = "search" if endpoint == "search" else "other"
    data[key] += COST[endpoint]
    os.makedirs(os.path.dirname(quota_log_path()), exist_ok=True)
    with open(quota_log_path(), "w", encoding="utf-8") as f:
        json.dump(data, f)


# ---------------------------------------------------------------- APIクライアント

class ApiError(Exception):
    pass


FRIENDLY = {
    "quotaExceeded": "今日の利用枠を使い切りました。太平洋時間の0時（日本時間の16時か17時）に戻ります。",
    "dailyLimitExceeded": "今日の利用枠を使い切りました。太平洋時間の0時に戻ります。",
    "keyInvalid": "APIキーが正しくありません。.env の YOUTUBE_API_KEY を確かめてください。",
    "badRequest": "リクエストの形が正しくありません。キーワードやIDを確かめてください。",
    "accessNotConfigured": "Google Cloud で「YouTube Data API v3」が有効になっていません。README のセットアップ手順 3 を見てください。",
    "forbidden": "このデータを見る権限がありません（非公開の可能性）。",
    "ipRefererBlocked": "APIキーの制限（IP / リファラー）で弾かれました。キーの制限設定を確かめてください。",
}


class LiveClient:
    def __init__(self, key):
        self.key = key

    def call(self, endpoint, **params):
        params = {k: v for k, v in params.items() if v not in (None, "")}
        params["key"] = self.key
        url = API_BASE + endpoint + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            reason, message = "", ""
            try:
                err = json.loads(e.read().decode("utf-8"))
                message = err["error"].get("message", "")
                reason = err["error"]["errors"][0].get("reason", "")
            except Exception:
                pass
            if "API key not valid" in message:
                reason = "keyInvalid"
            elif reason not in ("keyInvalid", "accessNotConfigured", "ipRefererBlocked"):
                # キーが通った後の失敗は枠を消費することがあるので、多めに見積もるため記録する
                quota_add(endpoint)
            raise ApiError(FRIENDLY.get(reason, "YouTube API がエラーを返しました（HTTP %s %s）" % (e.code, reason)))
        except urllib.error.URLError as e:
            raise ApiError("ネットにつながりません: %s" % e.reason)
        quota_add(endpoint)
        return body


class DryRunClient:
    """examples/sample_api の架空データで API の動きをまねる。ネットにも出ないし枠も使わない。"""

    def __init__(self):
        def load(name):
            with open(os.path.join(SAMPLE_DIR, name), encoding="utf-8") as f:
                return json.load(f)
        self.videos = load("videos.json")["items"]
        self.channels = load("channels.json")["items"]
        self.playlist = load("playlistItems.json")

    def call(self, endpoint, **p):
        if endpoint == "search":
            q = p.get("q", "")
            items = [v for v in self.videos
                     if any(w in (v["snippet"]["title"] + v["snippet"].get("description", "") + " ".join(v["snippet"].get("tags", []))) for w in q.split())]
            if not items:
                items = self.videos[:]
            if p.get("order") == "viewCount":
                items.sort(key=lambda v: -int(v["statistics"].get("viewCount", 0)))
            items = items[: int(p.get("maxResults", 50))]
            return {"items": [{"id": {"kind": "youtube#video", "videoId": v["id"]},
                               "snippet": {"channelId": v["snippet"]["channelId"]}} for v in items]}
        if endpoint == "videos":
            ids = p["id"].split(",")
            return {"items": [v for v in self.videos if v["id"] in ids]}
        if endpoint == "channels":
            if p.get("forHandle"):
                h = p["forHandle"].lstrip("@").lower()
                return {"items": [c for c in self.channels if c["snippet"].get("customUrl", "").lstrip("@").lower() == h]}
            ids = p["id"].split(",")
            return {"items": [c for c in self.channels if c["id"] in ids]}
        if endpoint == "playlistItems":
            pid = p["playlistId"]
            pub = {v["id"]: v["snippet"]["publishedAt"] for v in self.videos}
            items = [i for i in self.playlist["items"] if i["snippet"]["playlistId"] == pid]
            items.sort(key=lambda i: pub.get(i["contentDetails"]["videoId"], ""), reverse=True)
            return {"items": items}
        raise ApiError("dry-run で未対応: " + endpoint)


def make_client(args):
    if args.dry_run:
        print("[dry-run] examples/sample_api の架空データを使います（ネット通信なし・枠の消費なし）")
        return DryRunClient()
    load_env()
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key or key.startswith("ここに"):
        die("YOUTUBE_API_KEY がありません。.env.example を .env にコピーしてキーを入れるか、--dry-run で試してください。")
    return LiveClient(key)


# ---------------------------------------------------------------- 取得処理

def chunks(seq, n=50):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def fetch_videos(client, ids):
    out = []
    for part in chunks(ids):
        res = client.call("videos", part="snippet,statistics,contentDetails", id=",".join(part), maxResults=50)
        out.extend(res.get("items", []))
    order = {v: i for i, v in enumerate(ids)}
    out.sort(key=lambda v: order.get(v["id"], 0))
    return out


def fetch_channels(client, ids):
    out = {}
    for part in chunks(sorted(set(ids))):
        res = client.call("channels", part="snippet,statistics,contentDetails", id=",".join(part), maxResults=50)
        for c in res.get("items", []):
            out[c["id"]] = c
    return out


def flatten(videos, channels, fetched_at):
    rows = []
    for v in videos:
        sn, st, cd = v.get("snippet", {}), v.get("statistics", {}), v.get("contentDetails", {})
        ch = channels.get(sn.get("channelId"), {})
        cst = ch.get("statistics", {})
        subs = None if cst.get("hiddenSubscriberCount") else to_int(cst.get("subscriberCount"))
        rows.append({
            "video_id": v["id"],
            "url": "https://www.youtube.com/watch?v=" + v["id"],
            "title": sn.get("title", ""),
            "published_at": sn.get("publishedAt", ""),
            "duration": iso_duration_to_text(cd.get("duration")),
            "duration_sec": iso_duration_to_sec(cd.get("duration")),
            "views": to_int(st.get("viewCount")),
            "likes": to_int(st.get("likeCount")),
            "comments": to_int(st.get("commentCount")),
            "channel_id": sn.get("channelId", ""),
            "channel_title": sn.get("channelTitle", "") or ch.get("snippet", {}).get("title", ""),
            "channel_subscribers": subs,
            "channel_video_count": to_int(cst.get("videoCount")),
            "tags": sn.get("tags", []),
            "fetched_at": fetched_at,
        })
    return rows


def save_all(rows, meta, base):
    """JSON（あとで board に使う）・CSV（スプレッドシート用）を保存する。"""
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "rows": rows}, f, ensure_ascii=False, indent=2)
    cols = ["video_id", "url", "title", "published_at", "duration", "views", "likes", "comments",
            "channel_title", "channel_subscribers", "channel_video_count", "fetched_at"]
    with open(base + ".csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def video_line(r):
    return "- [{t}]({u})\n  - 再生 {v} ／ 高評価 {l} ／ コメント {c} ／ 長さ {d} ／ 公開 {p}\n  - チャンネル: {ch}（登録者 {s}）".format(
        t=r["title"], u=r["url"], v=fmt_num(r["views"]), l=fmt_num(r["likes"]), c=fmt_num(r["comments"]),
        d=r["duration"] or "-", p=r["published_at"][:10], ch=r["channel_title"], s=fmt_num(r["channel_subscribers"]))


def report_common(rows, top=10):
    lines = []
    by_views = sorted([r for r in rows if r["views"] is not None], key=lambda r: -r["views"])
    lines.append("## 再生回数が多い順 上位%d本" % min(top, len(by_views)))
    lines.extend(video_line(r) for r in by_views[:top])
    # 再生回数と登録者数の比べ（比率・「上回った」の判定）は、API の数字から新しい指標を作ることになるので行わない
    # （YouTube API デベロッパー ポリシー III.E.4.h）。両方の数字を並べて載せ、見比べは人が行う。
    small_v = [r for r in by_views if r["channel_subscribers"] is not None and r["channel_subscribers"] < 10000]
    lines.append("")
    lines.append("## 登録者1万人未満のチャンネルの動画（再生回数の多い順・%d本）" % len(small_v))
    lines.append("再生回数と登録者数は API の値をそのまま並べています。登録者の外まで届いたかどうかは、人の目で見比べてください。")
    lines.extend(video_line(r) for r in small_v[:top]) if small_v else lines.append("- 該当なし")
    small = sorted({(r["channel_title"], r["channel_subscribers"]) for r in rows
                    if r["channel_subscribers"] is not None and r["channel_subscribers"] < 10000}, key=lambda x: x[1])
    lines.append("")
    lines.append("## 登録者1万人未満で上の一覧に出てくるチャンネル（%d件）" % len(small))
    lines.append("小さいチャンネルでも見られているなら、後から入る余地があるかもしれません（断定はできません）。")
    lines.extend("- %s（登録者 %s）" % (n, fmt_num(s)) for n, s in small[:15]) if small else lines.append("- 該当なし")
    durs = [r["duration_sec"] for r in rows if r["duration_sec"]]
    if durs:
        b = {"1分以下": 0, "1〜4分": 0, "4〜20分": 0, "20分超": 0}
        for s in durs:
            b["1分以下" if s <= 60 else "1〜4分" if s < 240 else "4〜20分" if s <= 1200 else "20分超"] += 1
        lines.append("")
        lines.append("## 動画の長さの内訳（本数）")
        lines.extend("- %s: %d本" % kv for kv in b.items())
    return lines


def write_report(path, title, meta, body_lines):
    head = [
        "# " + title,
        "",
        "- 取得日時（UTC）: " + meta["fetched_at"],
        "- 条件: " + meta.get("condition", ""),
        "- 使った枠（目安）: " + meta.get("quota_used", ""),
        "- 保存期限: 取得から%d日（過ぎたら `python3 scripts/ytr.py clean` で削除）" % RETENTION_DAYS,
        "",
        "> " + DISCLOSURE,
    ]
    if meta.get("dry_run"):
        head += ["", "> **これは架空のサンプルデータです（--dry-run）。実在のチャンネル・動画ではありません。**"]
    head.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(head + body_lines) + "\n")


def stamp():
    return dt.datetime.now().strftime("%Y%m%d-%H%M")


def do_search(client, keyword, args):
    since = (now_utc() - dt.timedelta(days=args.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    res = client.call("search", part="snippet", q=keyword, type="video", order=args.order, maxResults=args.max,
                      publishedAfter=since, regionCode=args.region, relevanceLanguage=args.lang,
                      videoDuration=None if args.duration == "any" else args.duration)
    ids = [i["id"]["videoId"] for i in res.get("items", []) if i.get("id", {}).get("videoId")]
    videos = fetch_videos(client, ids) if ids else []
    chans = fetch_channels(client, [v["snippet"]["channelId"] for v in videos]) if videos else {}
    used_other = (len(ids) + 49) // 50 + (len(chans) + 49) // 50
    cond = "キーワード「%s」／直近%d日／並び順 %s／長さ %s／地域 %s／言語 %s／最大%d件" % (
        keyword, args.days, args.order, args.duration, args.region, args.lang, args.max)
    return videos, chans, cond, "search 1回 + その他 %d" % used_other


# ---------------------------------------------------------------- コマンド

def cmd_check(args):
    ok = True
    print("Python: %s" % sys.version.split()[0] + ("  OK" if sys.version_info >= (3, 8) else "  NG（3.8以上が必要）"))
    ok &= sys.version_info >= (3, 8)
    load_env()
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    has_key = bool(key) and not key.startswith("ここに")
    print("APIキー: " + ("あり（値は表示しません）" if has_key else "なし → --dry-run なら試せます"))
    gi = os.path.join(ROOT, ".gitignore")
    ignored = os.path.exists(gi) and ".env" in open(gi, encoding="utf-8").read()
    print(".env が .gitignore に入っている: " + ("OK" if ignored else "NG"))
    ok &= ignored
    q = quota_load()
    print("今日（太平洋時間 %s）このキットで使った枠: search %d/%d回、その他 %d/%d" % (
        q["date"], q["search"], SEARCH_DAILY_LIMIT, q["other"], OTHER_DAILY_LIMIT))
    old = list_expired(os.path.join(ROOT, "research"))
    if old:
        print("30日を過ぎたデータが %d 件あります → python3 scripts/ytr.py clean" % len(old))
    print("結果: " + ("OK" if ok else "NG"))
    return 0 if ok else 1


def cmd_quota(args):
    s = args.keywords
    other = args.keywords * 2 + args.channels * 3
    print("見積もり（1キーワード=search 1回+videos/channels 各1、1チャンネル=channels+playlistItems+videos 各1、各50件まで）")
    print("- search: %d回（1日の上限 %d回）" % (s, SEARCH_DAILY_LIMIT))
    print("- その他: 約 %d（1日の上限 %d）" % (other, OTHER_DAILY_LIMIT))
    q = quota_load()
    left = SEARCH_DAILY_LIMIT - q["search"]
    print("- 今日の残り（このキット経由で数えた分だけ）: search 約%d回" % left)
    if s > left:
        print("→ 今日の search 枠が足りません。キーワードを減らすか明日に分けてください。")
        return 1
    return 0


def cmd_search(args):
    client = make_client(args)
    try:
        videos, chans, cond, used = do_search(client, args.keyword, args)
    except ApiError as e:
        die(str(e))
    fetched = now_utc().isoformat()
    rows = flatten(videos, chans, fetched)
    d = out_dir(args.out)
    base = os.path.join(d, "%s_search_%s" % (stamp(), slug(args.keyword)))
    meta = {"kind": "search", "keyword": args.keyword, "condition": cond, "fetched_at": fetched,
            "quota_used": used, "dry_run": bool(args.dry_run)}
    save_all(rows, meta, base)
    write_report(base + ".md", "キーワードリサーチ: " + args.keyword, meta, report_common(rows))
    print("動画 %d本 / チャンネル %d件 を取得しました" % (len(rows), len(chans)))
    for ext in (".md", ".csv", ".json"):
        print("保存: " + base + ext)
    return 0


def cmd_channel(args):
    client = make_client(args)
    target = args.channel.strip()
    try:
        if target.startswith("UC") and len(target) == 24:
            res = client.call("channels", part="snippet,statistics,contentDetails", id=target)
        else:
            m = re.search(r"@([\w.\-]+)", target)
            handle = m.group(1) if m else target
            res = client.call("channels", part="snippet,statistics,contentDetails", forHandle="@" + handle)
        items = res.get("items", [])
        if not items:
            die("チャンネルが見つかりません: %s（@ハンドル か UC から始まるIDを入れてください）" % target)
        ch = items[0]
        uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = client.call("playlistItems", part="contentDetails,snippet", playlistId=uploads, maxResults=args.max)
        ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])][: args.max]
        videos = fetch_videos(client, ids) if ids else []
    except ApiError as e:
        die(str(e))
    fetched = now_utc().isoformat()
    rows = flatten(videos, {ch["id"]: ch}, fetched)
    rows.sort(key=lambda r: r["published_at"], reverse=True)
    name = ch["snippet"]["title"]
    st = ch.get("statistics", {})
    d = out_dir(args.out)
    base = os.path.join(d, "%s_channel_%s" % (stamp(), slug(name)))
    meta = {"kind": "channel", "channel": name, "channel_id": ch["id"],
            "condition": "チャンネル「%s」の新しい順 最大%d本" % (name, args.max), "fetched_at": fetched,
            "quota_used": "その他 %d" % (2 + (len(ids) + 49) // 50), "dry_run": bool(args.dry_run)}
    save_all(rows, meta, base)
    subs = None if st.get("hiddenSubscriberCount") else to_int(st.get("subscriberCount"))
    body = ["## チャンネルの基本",
            "- 名前: %s" % name,
            "- URL: https://www.youtube.com/channel/%s" % ch["id"],
            "- 登録者: %s ／ 総再生: %s ／ 動画数: %s" % (fmt_num(subs), fmt_num(to_int(st.get("viewCount"))), fmt_num(to_int(st.get("videoCount")))),
            "- 開設: %s" % ch["snippet"].get("publishedAt", "")[:10],
            "",
            "## 新しい順（最大10本）"]
    body += [video_line(r) for r in rows[:10]]
    days = {}
    for r in rows:
        if r["published_at"]:
            wd = "月火水木金土日"[dt.datetime.strptime(r["published_at"][:10], "%Y-%m-%d").weekday()]
            days[wd] = days.get(wd, 0) + 1
    body += ["", "## 公開した曜日（UTC基準・本数）"] + ["- %s: %d本" % (k, days.get(k, 0)) for k in "月火水木金土日"]
    body += [""] + report_common(rows)
    write_report(base + ".md", "競合チャンネル: " + name, meta, body)
    print("チャンネル「%s」の動画 %d本 を取得しました" % (name, len(rows)))
    for ext in (".md", ".csv", ".json"):
        print("保存: " + base + ext)
    return 0


def cmd_compare(args):
    if len(args.keywords) < 2:
        die("比べるキーワードを2つ以上入れてください")
    client = make_client(args)
    d = out_dir(args.out)
    fetched = now_utc().isoformat()
    body, all_rows, total_other = [], [], 0
    for kw in args.keywords:
        try:
            videos, chans, cond, used = do_search(client, kw, args)
        except ApiError as e:
            die(str(e))
        rows = flatten(videos, chans, fetched)
        for r in rows:
            r["keyword"] = kw
        all_rows += rows
        by_views = sorted([r for r in rows if r["views"] is not None], key=lambda r: -r["views"])
        small = {r["channel_id"] for r in rows if r["channel_subscribers"] is not None and r["channel_subscribers"] < 10000}
        body += ["## 「%s」" % kw,
                 "- 取れた動画: %d本 ／ チャンネル: %d件" % (len(rows), len(chans)),
                 "- 登録者1万人未満のチャンネル: %d件" % len(small),
                 "- 再生回数の多い順 上位3本:"]
        body += ["  " + video_line(r).replace("\n", "\n  ") for r in by_views[:3]]
        body.append("")
        total_other += int(used.split()[-1])
    body += ["## 見比べ方（人が判断します）",
             "- 動画の本数が多い＝見たい人も作る人も多い。上位が大きいチャンネルばかりなら後から入りにくい",
             "- 小さいチャンネルが上位に混ざるジャンルは、切り口しだいで見てもらえる可能性がある",
             "- 自分が100本続けられるか・自分にしか出せない体験があるかを最後に足して決める"]
    base = os.path.join(d, "%s_compare_%s" % (stamp(), slug("_".join(args.keywords))))
    meta = {"kind": "compare", "keywords": args.keywords, "fetched_at": fetched,
            "condition": "キーワード %s／直近%d日／並び順 %s／最大%d件ずつ" % ("・".join(args.keywords), args.days, args.order, args.max),
            "quota_used": "search %d回 + その他 %d" % (len(args.keywords), total_other), "dry_run": bool(args.dry_run)}
    save_all(all_rows, meta, base)
    write_report(base + ".md", "ジャンル比較: " + " / ".join(args.keywords), meta, body)
    print("%dキーワードを比べました" % len(args.keywords))
    for ext in (".md", ".csv", ".json"):
        print("保存: " + base + ext)
    return 0


def cmd_board(args):
    with open(args.source, encoding="utf-8") as f:
        data = json.load(f)
    rows = sorted([r for r in data["rows"] if r.get("views") is not None], key=lambda r: -r["views"])[: args.top]
    tpl_path = os.path.join(ROOT, "templates", "idea_board.md")
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
    # 企画ボードは30日を過ぎても残すので、他チャンネルの題名・数字は写さず URL だけを載せる
    # （Non-Authorized Data の保存は30日まで。YouTube API デベロッパー ポリシー III.E.4.b・d）
    refs = "\n".join("%d. %s" % (i + 1, r["url"]) for i, r in enumerate(rows))
    out = tpl.replace("{{SOURCE}}", os.path.basename(args.source)).replace("{{FETCHED_AT}}", data["meta"]["fetched_at"]) \
             .replace("{{REFERENCES}}", refs or "（参考動画なし）")
    dst = args.out or os.path.join(os.path.dirname(os.path.abspath(args.source)), "%s_idea_board.md" % stamp())
    with open(dst, "w", encoding="utf-8") as f:
        f.write(out)
    print("企画ボードのひな形を作りました: " + os.path.abspath(dst))
    print("次: 【】を埋めて `python3 scripts/ytr.py check-board %s --source %s`" % (dst, args.source))
    return 0


def cmd_check_board(args):
    with open(args.board, encoding="utf-8") as f:
        text = f.read()
    src_titles = []
    if args.source:
        with open(args.source, encoding="utf-8") as f:
            src_titles = [r["title"] for r in json.load(f)["rows"]]
    ideas = re.split(r"^### ", text, flags=re.M)[1:]
    problems = []
    if not ideas:
        problems.append("「### 企画」の見出しが1つもありません")
    for block in ideas:
        name = block.splitlines()[0].strip()
        if "【" in block:
            problems.append("%s: 【】が残っています" % name)
        m = re.search(r"仮タイトル[:：]\s*(.+)", block)
        title = m.group(1).strip() if m else ""
        if not title:
            problems.append("%s: 仮タイトルがありません" % name)
        if not re.search(r"https://www\.youtube\.com/watch\?v=[\w-]+", block):
            problems.append("%s: 参考にした動画のURL（出典）がありません" % name)
        orig = re.search(r"自分だけの要素[:：]\s*(.+)", block)
        if not orig or len(orig.group(1).strip()) < 6:
            problems.append("%s: 「自分だけの要素」が空か短すぎます（体験・数字・検証など）" % name)
        for st in src_titles:
            if title and difflib.SequenceMatcher(None, title, st).ratio() >= 0.8:
                problems.append("%s: 仮タイトルが参考動画「%s」とほぼ同じです。言い回しを変えてください" % (name, st))
                break
    for w in ["月100万", "絶対稼げる", "確実に稼げる", "誰でも稼げる"]:
        if w in text:
            problems.append("誇大な表現「%s」があります" % w)
    print("企画 %d件を点検しました" % len(ideas))
    for p in problems:
        print("NG " + p)
    print("結果: " + ("OK（NG 0件）" if not problems else "NG %d件" % len(problems)))
    return 0 if not problems else 1


def list_expired(d, days=RETENTION_DAYS):
    """取得から days 日（上限30日）を過ぎた search / channel / compare の .md・.csv・.json。

    取得日時はファイル名の先頭（YYYYMMDD-HHMM）と更新日時の古いほうで判断する（コピーで更新日時が変わっても長く残らないように）。
    """
    days = min(days, RETENTION_DAYS)
    if not os.path.isdir(d):
        return []
    limit = dt.datetime.now().timestamp() - days * 86400
    out = []
    for n in os.listdir(d):
        p = os.path.join(d, n)
        m = re.match(r"(\d{8}-\d{4})_(search|channel|compare)_", n)
        if not (m and os.path.isfile(p)):
            continue
        try:
            t = min(dt.datetime.strptime(m.group(1), "%Y%m%d-%H%M").timestamp(), os.path.getmtime(p))
        except ValueError:
            t = os.path.getmtime(p)
        if t < limit:
            out.append(p)
    return out


def cmd_clean(args):
    d = out_dir(args.out)
    old = list_expired(d, args.days)
    for p in old:
        if args.yes:
            os.remove(p)
            print("削除: " + p)
        else:
            print("削除候補: " + p)
    if not old:
        print("%d日を過ぎた取得データはありません（%s）" % (args.days, d))
    elif not args.yes:
        print("消すときは --yes を付けて実行してください（企画ボード *_idea_board.md は消しません）")
    return 0


# ---------------------------------------------------------------- 入口

def main(argv=None):
    p = argparse.ArgumentParser(description="YouTube リサーチ丸投げキット（YouTube Data API v3・読み取りのみ）")
    sub = p.add_subparsers(dest="cmd")

    def common(sp, search=False):
        sp.add_argument("--dry-run", action="store_true", help="架空のサンプルデータで試す（APIキー不要）")
        sp.add_argument("--out", help="保存先フォルダ（既定: リポジトリの research/）")
        if search:
            sp.add_argument("--days", type=int, default=90, help="直近何日の動画か（既定90）")
            sp.add_argument("--max", type=int, default=50, choices=range(1, 51), metavar="1-50", help="取る本数（既定50）")
            sp.add_argument("--order", default="viewCount", choices=["viewCount", "relevance", "date", "rating"])
            sp.add_argument("--duration", default="any", choices=["any", "short", "medium", "long"])
            sp.add_argument("--region", default="JP")
            sp.add_argument("--lang", default="ja")

    sp = sub.add_parser("check", help="環境チェック")
    sp.set_defaults(func=cmd_check)
    sp = sub.add_parser("quota", help="使う枠の見積もり")
    sp.add_argument("--keywords", type=int, default=1)
    sp.add_argument("--channels", type=int, default=0)
    sp.set_defaults(func=cmd_quota)
    sp = sub.add_parser("search", help="キーワードで動画を集める")
    sp.add_argument("keyword")
    common(sp, True)
    sp.set_defaults(func=cmd_search)
    sp = sub.add_parser("channel", help="競合チャンネルの最近の動画を集める")
    sp.add_argument("channel", help="@ハンドル / UCから始まるID / チャンネルURL")
    common(sp)
    sp.add_argument("--max", type=int, default=50, choices=range(1, 51), metavar="1-50")
    sp.set_defaults(func=cmd_channel)
    sp = sub.add_parser("compare", help="ジャンル（キーワード）を見比べる")
    sp.add_argument("keywords", nargs="+")
    common(sp, True)
    sp.set_defaults(func=cmd_compare)
    sp = sub.add_parser("board", help="取ったデータから企画ボードのひな形を作る")
    sp.add_argument("source", help="search / channel / compare で保存した .json")
    sp.add_argument("--top", type=int, default=10)
    sp.add_argument("--out")
    sp.set_defaults(func=cmd_board)
    sp = sub.add_parser("check-board", help="企画ボードの点検（出典・オリジナル要素・タイトル丸写し）")
    sp.add_argument("board")
    sp.add_argument("--source", help="参考にした .json（タイトルの丸写しを調べる）")
    sp.set_defaults(func=cmd_check_board)
    sp = sub.add_parser("clean", help="30日を過ぎた取得データを消す")
    sp.add_argument("--days", type=int, default=RETENTION_DAYS, help="何日を過ぎたら消すか（上限30。それより大きい値は30として扱う）")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--out")
    sp.set_defaults(func=cmd_clean)

    args = p.parse_args(argv)
    if not args.cmd:
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
