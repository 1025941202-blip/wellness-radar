"""信源雷达本地站点：网页 + JSON API。

用法: python3 -m radar.server  （默认端口 8787）

路由:
  /            精选（score >= 7），含今日选题 Top3
  /all         全部动态
  /daily       AI 日报（按天聚合）
  /about       关于
  /api/items   JSON，参数 mode=selected|all、cat=分类、q=关键词、limit
"""
import json
import os
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote

from radar import db
from radar.common import load_env, load_sources, season_context

CATEGORIES = ["饮食营养", "运动健身", "睡眠身心", "慢病预防", "辟谣澄清", "研究新知"]

# 样式遵循屿鹿设计规范 v1（~/Projects/yulu-design）theme-paper 纸墨主题 + 养生定制动效
STYLE = """
:root{
  --bg:#f3f5f0; --panel:#ecefe9;
  --card:rgba(255,255,255,.55); --card-hover:rgba(255,255,255,.85);
  --line:#cfd8d0; --line-strong:#b5c2b7;
  --text:#202621; --dim:#515a54; --faint:#7b847f;
  --pine:#1f6b5f; --pine-wash:rgba(31,107,95,.07); --pine-line:rgba(31,107,95,.28);
  --clay:#b75e3b; --clay-ink:#fff8f2;
  --clay-plate:linear-gradient(135deg,#c96f49,#a8512c);
  --clay-wash:rgba(183,94,59,.07); --clay-line:rgba(183,94,59,.3);
  --brass:#a8853f; --brass-wash:rgba(202,167,91,.14); --brass-line:rgba(168,133,63,.36);
  --blue:#3c6382; --blue-wash:rgba(60,99,130,.08); --blue-line:rgba(60,99,130,.26);
  --font-display:"Noto Serif SC","Songti SC",serif;
  --font-body:"Noto Sans SC",-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
  --font-mono:"IBM Plex Mono","SF Mono",Menlo,monospace;
}
*{margin:0;padding:0;box-sizing:border-box}
body{
  background:
    linear-gradient(90deg, rgba(20,35,29,.04) 1px, transparent 1px),
    linear-gradient(180deg,#f3f5f0 0%,#e9eee8 56%,#f8f6f0 100%);
  background-size:96px 96px,auto;
  color:var(--text);font-family:var(--font-body);line-height:1.75;
  -webkit-font-smoothing:antialiased;overflow-x:hidden;
}
/* 漂浮的松绿/赭石光晕，缓慢呼吸 */
body::before,body::after{
  content:"";position:fixed;border-radius:50%;filter:blur(90px);pointer-events:none;z-index:0;
}
body::before{width:560px;height:560px;left:-160px;top:-180px;background:rgba(31,107,95,.13);animation:drift1 22s ease-in-out infinite alternate}
body::after{width:480px;height:480px;right:-150px;bottom:-160px;background:rgba(202,167,91,.16);animation:drift2 26s ease-in-out infinite alternate}
@keyframes drift1{from{transform:translate(0,0) scale(1)}to{transform:translate(90px,70px) scale(1.15)}}
@keyframes drift2{from{transform:translate(0,0) scale(1.1)}to{transform:translate(-80px,-60px) scale(.95)}}
@keyframes fadeUp{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes sway{from{transform:rotate(-3deg)}to{transform:rotate(4deg)}}
@media(prefers-reduced-motion:reduce){*,body::before,body::after{animation:none!important;transition:none!important}}
a{color:inherit;text-decoration:none}
.wrap{max-width:880px;margin:0 auto;padding:0 20px;position:relative;z-index:1}
.sidebar{position:fixed;top:0;left:0;bottom:0;width:212px;background:rgba(236,239,233,.92);backdrop-filter:blur(8px);border-right:1px solid var(--line);padding:24px 14px 18px;display:flex;flex-direction:column;gap:4px;z-index:10}
.logo{font-family:var(--font-display);font-size:19px;font-weight:700;color:var(--pine);white-space:nowrap;padding:0 12px;margin-bottom:4px}
.logo-sub{padding:0 12px;margin-bottom:18px;color:var(--faint);font-family:var(--font-mono);font-size:10.5px;letter-spacing:2px;text-transform:uppercase}
.sidebar a{display:block;padding:9px 12px;border-radius:10px;color:var(--dim);font-size:14px;transition:.18s;white-space:nowrap}
.sidebar a:hover{color:var(--text);background:var(--pine-wash);transform:translateX(3px)}
.sidebar a.on{color:var(--clay-ink);background:var(--clay-plate);font-weight:700;box-shadow:0 6px 16px rgba(168,81,44,.25)}
.leaf-decor{margin:18px 10px 8px;color:var(--pine);opacity:.5}
.leaf-decor svg{animation:sway 7s ease-in-out infinite alternate;transform-origin:bottom center}
.sidebar .foot{margin-top:auto;font-size:11.5px;color:var(--faint);padding:0 12px;line-height:1.7}
main{margin-left:212px;position:relative;z-index:1}
.hero{padding:52px 0 12px;text-align:center;position:relative}
.hero h1{font-family:var(--font-display);font-size:38px;font-weight:600;letter-spacing:1px;animation:fadeUp .7s ease both}
.hero h1 em{font-style:normal;color:var(--clay)}
.hero p{color:var(--dim);margin-top:12px;font-size:13.5px;animation:fadeUp .7s .12s ease both}
.hero .herb{position:absolute;top:8px;right:2%;width:84px;color:var(--pine);opacity:.35;pointer-events:none}
.hero .herb svg{animation:sway 6s ease-in-out infinite alternate;transform-origin:bottom center}
.top3{margin:30px 0 6px;border:1px solid var(--brass-line);border-radius:14px;background:linear-gradient(160deg,rgba(202,167,91,.12),rgba(255,255,255,.5)),var(--panel);padding:18px 20px;box-shadow:0 18px 48px rgba(20,35,29,.07);animation:fadeUp .7s .2s ease both}
.top3 h2{font-family:var(--font-mono);font-size:12px;color:var(--brass);letter-spacing:2.5px;margin-bottom:10px;text-transform:uppercase}
.top3 ol{list-style:none;counter-reset:n}
.top3 li{counter-increment:n;display:flex;gap:12px;padding:8px 0;font-size:14.5px;border-top:1px dashed var(--line)}
.top3 li:first-child{border-top:none}
.top3 li::before{content:counter(n,decimal-leading-zero);flex:0 0 28px;height:20px;border-radius:4px;background:var(--clay-plate);color:var(--clay-ink);font-family:var(--font-mono);font-weight:700;font-size:11px;display:flex;align-items:center;justify-content:center;margin-top:4px;box-shadow:inset 0 1px 0 rgba(255,255,255,.3)}
.top3 li b{color:var(--text)}
.top3 li b a:hover{color:var(--clay)}
.top3 li span{color:var(--dim)}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:24px 0 6px}
.chip{padding:6px 16px;border-radius:999px;border:1px solid var(--line);background:rgba(255,255,255,.5);color:var(--dim);font-size:13.5px;cursor:pointer;transition:.18s;display:inline-block}
.chip:hover{color:var(--text);border-color:var(--line-strong);transform:translateY(-2px)}
.chip.on{background:var(--clay-plate);color:var(--clay-ink);border-color:transparent;font-weight:700;box-shadow:0 6px 14px rgba(168,81,44,.22)}
.search{margin-left:auto;display:flex;align-items:center;gap:6px;border:1px solid var(--line);background:rgba(255,255,255,.5);border-radius:999px;padding:6px 14px}
.search input{background:none;border:none;outline:none;color:var(--text);font-size:13.5px;width:130px}
.search input::placeholder{color:var(--faint)}
.date{margin:28px 0 4px;font-family:var(--font-display);font-size:16px;font-weight:600;color:var(--dim);display:flex;align-items:center;gap:10px}
.date::after{content:"";flex:1;height:1px;background:var(--line)}
.date i{font-style:normal;font-weight:400;font-family:var(--font-body);font-size:12.5px;color:var(--faint)}
.card{border:1px solid var(--line);background:var(--card);border-radius:14px;padding:18px 20px;margin:14px 0;
  box-shadow:0 10px 30px rgba(20,35,29,.05);
  transition:border-color .2s,background .2s,transform .2s,box-shadow .2s;animation:fadeUp .55s ease both}
.card:nth-of-type(2){animation-delay:.06s}.card:nth-of-type(3){animation-delay:.12s}
.card:nth-of-type(4){animation-delay:.18s}.card:nth-of-type(5){animation-delay:.24s}
.card:hover{border-color:var(--pine-line);background:var(--card-hover);transform:translateY(-3px);box-shadow:0 22px 48px rgba(20,35,29,.1)}
.meta{display:flex;align-items:center;gap:10px;font-size:12.5px;color:var(--faint);flex-wrap:wrap}
.meta .time{font-family:var(--font-mono);font-size:11.5px}
.src{color:var(--dim)}
.ev{font-family:var(--font-mono);font-size:10.5px;font-weight:700;letter-spacing:1px;padding:1px 9px;border-radius:999px}
.ev-strong{color:var(--pine);background:var(--pine-wash);border:1px solid var(--pine-line)}
.ev-mid{color:var(--brass);background:var(--brass-wash);border:1px solid var(--brass-line)}
.ev-weak{color:var(--clay);background:var(--clay-wash);border:1px solid var(--clay-line)}
.ev-doubt{color:#8a5a5a;background:rgba(160,90,90,.08);border:1px solid rgba(160,90,90,.3)}
.score{margin-left:auto;display:inline-flex;align-items:center;gap:5px;font-family:var(--font-mono);font-weight:700;color:var(--clay-ink);background:var(--clay-plate);padding:2px 11px;border-radius:4px;font-size:11px;letter-spacing:1.5px;box-shadow:0 2px 8px rgba(168,81,44,.25),inset 0 1px 0 rgba(255,255,255,.3)}
.card h3{margin:9px 0 6px;font-family:var(--font-display);font-size:17px;font-weight:600;line-height:1.5}
.card h3 a:hover{color:var(--pine);text-decoration:underline}
.sum{font-size:14px;color:var(--dim)}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.tag{font-size:11.5px;color:var(--blue);background:var(--blue-wash);border:1px solid var(--blue-line);padding:1px 9px;border-radius:999px}
.why{margin-top:12px;font-size:13.5px;color:var(--dim);border-top:1px dashed var(--line);padding-top:10px}
.why b{color:var(--pine);font-weight:600}
.idea{margin-top:10px;background:var(--clay-wash);border:1px solid var(--clay-line);border-radius:10px;padding:10px 14px;font-size:13.5px}
.idea b{color:var(--clay);font-weight:700}
.idea i{font-style:normal;color:#6e4a3a}
.risk{margin-top:8px;display:flex;gap:8px;align-items:baseline;font-size:12.5px;color:var(--dim);background:rgba(160,90,90,.06);border-left:3px solid rgba(160,90,90,.45);border-radius:0 8px 8px 0;padding:8px 12px}
.risk b{color:#8a5a5a;font-weight:700;white-space:nowrap}
.season-pill{display:inline-flex;gap:10px;align-items:center;margin-top:14px;padding:6px 18px;border-radius:999px;background:var(--pine-wash);border:1px solid var(--pine-line);color:var(--pine);font-size:13px;animation:fadeUp .7s .18s ease both}
.season-pill b{font-family:var(--font-display);font-weight:700}
.season-pill span{color:var(--dim);font-size:12px}
.empty{text-align:center;color:var(--faint);padding:50px 0}
.about{margin-top:28px;font-size:14.5px;color:var(--dim)}
.about h2{font-family:var(--font-display);font-size:17px;margin:26px 0 8px;color:var(--pine)}
.about li{margin-left:20px;margin-top:4px}
.about code{background:rgba(255,255,255,.6);border:1px solid var(--line);border-radius:6px;padding:1px 8px;font-size:12.5px;font-family:var(--font-mono)}
footer{margin-top:50px;border-top:1px solid var(--line);padding:24px 0 40px;text-align:center;color:var(--faint);font-size:12.5px}
@media(max-width:760px){
  .sidebar{position:sticky;bottom:auto;width:auto;flex-direction:row;align-items:center;gap:6px;padding:10px 14px;border-right:none;border-bottom:1px solid var(--line);overflow-x:auto}
  .logo{margin-bottom:0;font-size:16px}.logo-sub,.leaf-decor,.sidebar .foot{display:none}
  main{margin-left:0}
  .hero h1{font-size:27px}.hero .herb{display:none}.search{margin-left:0;width:100%}.search input{width:100%}
}
"""

# 内联 SVG 草本装饰（三片叶的小枝，currentColor 上色）
HERB_SVG = """<svg viewBox="0 0 100 120" fill="none" xmlns="http://www.w3.org/2000/svg">
<path d="M50 118 C50 80 50 50 50 28" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
<path d="M50 64 C30 58 20 42 22 24 C40 28 52 42 50 64 Z" fill="currentColor" opacity=".55"/>
<path d="M50 78 C68 74 80 60 80 42 C62 44 50 58 50 78 Z" fill="currentColor" opacity=".4"/>
<path d="M50 30 C44 18 46 8 54 2 C62 10 60 22 50 30 Z" fill="currentColor" opacity=".7"/>
</svg>"""

PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{style}</style>
</head>
<body>
<aside class="sidebar">
  <div class="logo">养生选题库</div>
  <div class="logo-sub">Wellness Radar</div>
  <a href="/" class="{on_home}">🌿 精选</a>
  <a href="/all" class="{on_all}">📰 全部动态</a>
  <a href="/daily" class="{on_daily}">📅 养生日报</a>
  <a href="/about" class="{on_about}">💡 关于</a>
  <a href="/api/items?mode=selected">🔌 API</a>
  <div class="leaf-decor" style="width:46px">{herb}</div>
  <div class="foot">每日自动抓取国内外健康信源<br>摘要与选题由 AI 生成<br>引用前请回原文核对</div>
</aside>
<main>
<div class="wrap">
{content}
<footer>养生选题库 · 试验版 · 信源：{footer_sources}<br>
摘要与选题由 DeepSeek 按博主定位自动生成，并标注证据等级 · 内容仅供选题参考，不构成医疗建议，身体不适请及时就医</footer>
</div>
</main>
</body>
</html>"""

HERO = """<div class="hero">
  <div class="herb">{herb}</div>
  <h1>科学养生的<em>选题库</em></h1>
  <p>抓取国内外健康信源 · 标注证据等级 · 自动生成「给博主的选题角度」 · {meta}</p>
  <div class="season-pill">🌾 <b>{term}</b> 第 {term_day} 天 <span>距{next_term}还有 {days_to_next} 天 · {season}养生窗口</span></div>
</div>"""

EVIDENCE_CLASS = {"强": "ev-strong", "中": "ev-mid", "弱": "ev-weak", "存疑": "ev-doubt"}

CARD = """<div class="card">
  <div class="meta"><span class="time">{time}</span><span class="src">{source}</span>{ev_html}<span class="score">精选 · {score100}</span></div>
  <h3><a href="{url}" target="_blank" rel="noopener">{title}</a></h3>
  <div class="sum">{summary}</div>
  {tags_html}{why_html}{idea_html}
</div>"""


def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


CN_TZ = timezone(timedelta(hours=8))  # 受众在国内，展示一律北京时间


def local_str(utc_str, fmt):
    try:
        dt = datetime.strptime(utc_str or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return dt.astimezone(CN_TZ).strftime(fmt)
    except ValueError:
        return ""


def display_title(it):
    """聚合日报类条目优先用 LLM 聚焦后的标题。"""
    return it.get("title_zh") or it["title"]


def render_card(it):
    tags = []
    try:
        tags = json.loads(it.get("tags") or "[]")
    except ValueError:
        pass
    tags_html = ""
    if tags:
        tags_html = "<div class='tags'>" + "".join(
            "<span class='tag'>{}</span>".format(esc(t)) for t in tags) + "</div>"
    why_html = ""
    if it.get("why_zh"):
        why_html = "<div class='why'><b>推荐理由：</b>{}</div>".format(esc(it["why_zh"]))
    idea_html = ""
    if it.get("idea_zh"):
        idea_html = "<div class='idea'><b>🎯 选题角度：</b><i>{}</i></div>".format(esc(it["idea_zh"]))
    if it.get("risk_zh"):
        idea_html += "<div class='risk'><b>⚠ 小红书风控</b><span>{}</span></div>".format(esc(it["risk_zh"]))
    ev_html = ""
    if it.get("evidence"):
        ev_html = "<span class='ev {}'>证据 · {}</span>".format(
            EVIDENCE_CLASS.get(it["evidence"], "ev-doubt"), esc(it["evidence"]))
    return CARD.format(
        time=local_str(it["published_at"], "%H:%M") or "--:--",
        source=esc(it["source"]),
        score100="{:.0f}".format((it["score"] or 0) * 10),
        url=esc(it["url"]), title=esc(display_title(it)),
        summary=esc(it["summary_zh"] or it["excerpt"] or ""),
        tags_html=tags_html, why_html=why_html, idea_html=idea_html, ev_html=ev_html,
    )


def render_feed(items):
    if not items:
        return "<div class='empty'>暂无内容</div>"
    parts, last_day = [], None
    for it in items:
        day = local_str(it["published_at"], "%Y-%m-%d") or "未知日期"
        if day != last_day:
            last_day = day
            parts.append("<div class='date'>{}</div>".format(day))
        parts.append(render_card(it))
    return "\n".join(parts)


def render_top3(picks):
    if not picks:
        return ""
    lis = []
    for p in picks:
        lis.append("<li><div><b><a href='{}' target='_blank' rel='noopener'>{}</a></b> —— <span>{}</span></div></li>".format(
            esc(p["url"]), esc(display_title(p)), esc(p["idea_zh"] or p["summary_zh"] or "")))
    return ("<div class='top3'><h2>📌 今日最值得做的 {} 个选题</h2><ol>{}</ol></div>"
            .format(len(lis), "".join(lis)))


def render_bar(path, active_cat, q):
    chips = []
    base = path
    chips.append("<a class='chip {}' href='{}'>全部</a>".format("on" if not active_cat else "", base))
    for c in CATEGORIES:
        href = "{}?cat={}".format(base, quote(c))
        chips.append("<a class='chip {}' href='{}'>{}</a>".format("on" if active_cat == c else "", href, c))
    search = ("<form class='search' action='{}' method='get'>🔍 "
              "<input name='q' placeholder='搜索关键词…' value='{}'></form>").format(base, esc(q or ""))
    return "<div class='bar'>{}{}</div>".format("".join(chips), search)


def render_daily(conn):
    days = db.daily_days(conn, take=7)
    if not days:
        return "<div class='empty'>暂无日报</div>"
    parts = []
    for d in days:
        parts.append("<div class='date'>{} <i>精选 {} / 共 {} 条</i></div>".format(
            d["d"], d["selected"] or 0, d["total"]))
        picks = db.top_picks(conn, day=d["d"], limit=3)
        parts.append(render_top3(picks).replace("今日最值得做的", "当日最值得做的"))
        for it in db.items_of_day(conn, d["d"], min_score=7, limit=12):
            parts.append(render_card(it))
    return "\n".join(parts)


def render_about():
    sources = load_sources()
    src_lis = "".join("<li>{}（{}）</li>".format(esc(s["name"]), esc(s["url"])) for s in sources)
    return """<div class="about">
<h2>这是什么</h2>
<p>「青禾」是一个示例养生博主——这个站是「信源雷达」模板换赛道的试验：抓取国内外健康信源，外文自动转中文，由 DeepSeek 按博主定位打分、生成摘要、推荐理由和选题角度，并为每条内容标注<b>证据等级</b>（强/中/弱/存疑）。精选页只展示 7 分（70）以上内容。</p>
<h2>证据等级怎么看</h2>
<ul>
<li><b>强</b>：权威机构指南、大样本人群研究、系统综述</li>
<li><b>中</b>：一般人群研究、设计较好的临床试验</li>
<li><b>弱</b>：小样本、动物/细胞实验、专家个人观点——选题时需向读者交代局限</li>
<li><b>存疑</b>：来源不明或与主流共识冲突——只适合做辟谣题材</li>
</ul>
<h2>信源清单</h2><ul>{src_lis}</ul>
<h2>怎么换成你自己的</h2>
<p>改 <code>config/sources.json</code>（信源清单）和 <code>config/persona.md</code>（你的定位与选题口味），
然后跑 <code>python3 -m radar.ingest --rescore</code>，这个站就是你的了。</p>
<h2>Agent 接入</h2>
<p>JSON 接口：<code>/api/items?mode=selected|all&amp;cat=分类&amp;q=关键词&amp;limit=200</code>，无需鉴权。</p>
<p><b>免责声明：本站内容仅供内容创作选题参考，不构成医疗建议；如有健康问题请咨询医生。</b></p>
</div>""".format(src_lis=src_lis)


def page(title, content, active, footer_sources):
    return PAGE.format(
        title=title, style=STYLE, content=content, herb=HERB_SVG,
        on_home="on" if active == "home" else "",
        on_all="on" if active == "all" else "",
        on_daily="on" if active == "daily" else "",
        on_about="on" if active == "about" else "",
        footer_sources=footer_sources,
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "SourceRadar"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass  # 静默访问日志

    def _send(self, status, content_type, body):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        q = (params.get("q") or [None])[0]
        cat = (params.get("cat") or [None])[0]
        footer_sources = " / ".join(s["name"] for s in load_sources())
        conn = db.connect()
        try:
            if parsed.path == "/api/items":
                mode = (params.get("mode") or ["selected"])[0]
                limit = min(int((params.get("limit") or ["200"])[0]), 500)
                items = db.query_items(conn, mode=mode, q=q, cat=cat, limit=limit)
                self._send(200, "application/json", json.dumps(
                    {"mode": mode, "count": len(items), "items": items}, ensure_ascii=False))
            elif parsed.path == "/":
                s = db.stats(conn)
                meta = "库内 {} 条 · 精选 {} 条 · 最近抓取 {}".format(
                    s["total"], s["selected"] or 0,
                    local_str(s.get("last_fetch"), "%m-%d %H:%M") or "—")
                sc = season_context()
                content = (HERO.format(meta=meta, herb=HERB_SVG, term=sc["term"], term_day=sc["term_day"],
                                       next_term=sc["next_term"], days_to_next=sc["days_to_next"], season=sc["season"])
                           + render_top3(db.top_picks(conn, limit=3))
                           + render_bar("/", cat, q)
                           + render_feed(db.query_items(conn, mode="selected", q=q, cat=cat, limit=120)))
                self._send(200, "text/html", page("养生选题库 · 精选", content, "home", footer_sources))
            elif parsed.path == "/all":
                content = (render_bar("/all", cat, q)
                           + render_feed(db.query_items(conn, mode="all", q=q, cat=cat, limit=200)))
                self._send(200, "text/html", page("养生选题库 · 全部动态", content, "all", footer_sources))
            elif parsed.path == "/daily":
                self._send(200, "text/html", page("养生选题库 · 养生日报", render_daily(conn), "daily", footer_sources))
            elif parsed.path == "/about":
                self._send(200, "text/html", page("养生选题库 · 关于", render_about(), "about", footer_sources))
            else:
                self._send(404, "text/plain", "not found")
        finally:
            conn.close()


def main():
    load_env()
    port = int(os.environ.get("PORT", "8787"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("信源雷达运行在 http://127.0.0.1:{}".format(port))
    server.serve_forever()


if __name__ == "__main__":
    main()
