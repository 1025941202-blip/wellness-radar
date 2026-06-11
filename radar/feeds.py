"""RSS / Atom 抓取与解析，容错优先，仅用标准库。"""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from radar.common import http_get

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _text(elem):
    if elem is None:
        return ""
    return "".join(elem.itertext()).strip()


def _strip_html(text, limit=500):
    text = TAG_RE.sub(" ", text)
    text = WS_RE.sub(" ", text).strip()
    return text[:limit]


def _parse_date(raw):
    """RFC822 或 ISO8601 → UTC ISO 字符串；解析失败返回当前时间。"""
    raw = (raw or "").strip()
    dt = None
    if raw:
        try:
            dt = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                dt = None
    if dt is None:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_entry(entry):
    """从 RSS <item> 或 Atom <entry> 提取统一字段。"""
    title, link, date_raw, desc = "", "", "", ""
    for child in entry:
        name = _local(child.tag)
        if name == "title":
            title = _text(child)
        elif name == "link":
            # Atom 的 link 在 href 属性；RSS 在文本
            href = child.get("href")
            rel = child.get("rel", "alternate")
            if href and rel == "alternate":
                link = href
            elif not href and not link:
                link = _text(child)
        elif name in ("pubDate", "published", "updated", "date") and not date_raw:
            date_raw = _text(child)
        elif name in ("description", "summary", "content", "encoded") and not desc:
            desc = _text(child)
    if not link:
        for child in entry:
            if _local(child.tag) in ("guid", "id"):
                candidate = _text(child)
                if candidate.startswith("http"):
                    link = candidate
    return title, link, date_raw, desc


def fetch_feed(source):
    """抓取并解析单个信源，返回统一条目列表。"""
    raw = http_get(source["url"])
    root = ET.fromstring(raw)
    entries = [e for e in root.iter() if _local(e.tag) in ("item", "entry")]
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = []
    for entry in entries[: source.get("max_items", 20)]:
        title, link, date_raw, desc = _parse_entry(entry)
        if not title or not link:
            continue
        items.append({
            "url": link,
            "source": source["name"],
            "title": WS_RE.sub(" ", title).strip()[:300],
            "excerpt": _strip_html(desc),
            "published_at": _parse_date(date_raw),
            "fetched_at": fetched_at,
        })
    return items
