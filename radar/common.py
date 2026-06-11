"""共用工具：.env 加载、HTTP 请求、路径常量、节气时令。仅用标准库。"""
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(ROOT, "data", "radar.db")
SOURCES_PATH = os.path.join(ROOT, "config", "sources.json")

USER_AGENT = "Mozilla/5.0 (Macintosh) SourceRadar/0.1 (+local)"

CN_TZ = timezone(timedelta(hours=8))

# 二十四节气近似日期（逐年误差 ±1 天，选题参考足够）
SOLAR_TERMS = [
    (1, 5, "小寒"), (1, 20, "大寒"), (2, 4, "立春"), (2, 19, "雨水"),
    (3, 5, "惊蛰"), (3, 20, "春分"), (4, 5, "清明"), (4, 20, "谷雨"),
    (5, 5, "立夏"), (5, 21, "小满"), (6, 5, "芒种"), (6, 21, "夏至"),
    (7, 7, "小暑"), (7, 22, "大暑"), (8, 7, "立秋"), (8, 23, "处暑"),
    (9, 7, "白露"), (9, 23, "秋分"), (10, 8, "寒露"), (10, 23, "霜降"),
    (11, 7, "立冬"), (11, 22, "小雪"), (12, 7, "大雪"), (12, 21, "冬至"),
]


def season_context(now=None):
    """当前节气与下一个节气（按北京时间）。返回 dict。"""
    now = now or datetime.now(CN_TZ)
    today = now.date()
    dates = []
    for year in (today.year - 1, today.year, today.year + 1):
        for m, d, name in SOLAR_TERMS:
            dates.append((datetime(year, m, d).date(), name))
    dates.sort()
    current, nxt = dates[0], dates[-1]
    for i, (dt, name) in enumerate(dates):
        if dt <= today:
            current = (dt, name)
        else:
            nxt = (dt, name)
            break
    seasons = {12: "冬", 1: "冬", 2: "冬", 3: "春", 4: "春", 5: "春",
               6: "夏", 7: "夏", 8: "夏", 9: "秋", 10: "秋", 11: "秋"}
    return {
        "date": today.strftime("%m月%d日"),
        "season": seasons[today.month] + "季",
        "term": current[1],
        "term_day": (today - current[0]).days + 1,
        "next_term": nxt[1],
        "days_to_next": (nxt[0] - today).days,
    }


def load_env():
    """把项目根目录 .env 里的键值读进 os.environ（不覆盖已有值）。"""
    path = os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


def http_get(url, timeout=30, _depth=0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        # Python 3.9 的 urllib 不会自动跟随 308
        if e.code == 308 and _depth < 3 and e.headers.get("Location"):
            return http_get(e.headers["Location"], timeout=timeout, _depth=_depth + 1)
        raise


def http_post_json(url, payload, headers=None, timeout=180):
    body = json.dumps(payload).encode("utf-8")
    all_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if headers:
        all_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=all_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_sources():
    with open(SOURCES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["sources"]
