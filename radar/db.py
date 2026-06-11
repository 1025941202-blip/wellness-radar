"""SQLite 存储层。"""
import os
import sqlite3

from radar.common import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    url          TEXT UNIQUE NOT NULL,
    source       TEXT NOT NULL,
    title        TEXT NOT NULL,
    excerpt      TEXT,
    published_at TEXT,
    fetched_at   TEXT NOT NULL,
    score        REAL,
    summary_zh   TEXT,
    category     TEXT,
    llm_status   TEXT NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_score ON items(score DESC);
CREATE INDEX IF NOT EXISTS idx_items_status ON items(llm_status);
"""

# 后加的列，connect() 时自动迁移
EXTRA_COLUMNS = [("tags", "TEXT"), ("why_zh", "TEXT"), ("idea_zh", "TEXT"), ("title_zh", "TEXT"),
                 ("evidence", "TEXT"), ("risk_zh", "TEXT")]

ITEM_FIELDS = ("url, source, title, excerpt, published_at, score, summary_zh,"
               " category, tags, why_zh, idea_zh, title_zh, evidence, risk_zh")


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(items)")}
    for col, coltype in EXTRA_COLUMNS:
        if col not in existing:
            conn.execute("ALTER TABLE items ADD COLUMN {} {}".format(col, coltype))
    conn.commit()
    return conn


def insert_items(conn, items):
    """批量插入，按 url 去重。返回新插入条数。"""
    inserted = 0
    for it in items:
        cur = conn.execute(
            "INSERT OR IGNORE INTO items (url, source, title, excerpt, published_at, fetched_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (it["url"], it["source"], it["title"], it["excerpt"], it["published_at"], it["fetched_at"]),
        )
        inserted += cur.rowcount
    conn.commit()
    return inserted


def pending_items(conn, limit):
    rows = conn.execute(
        "SELECT id, source, title, excerpt FROM items WHERE llm_status = 'pending'"
        " ORDER BY published_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def reset_all_pending(conn):
    """把所有条目重置为待处理（重新打分用）。"""
    conn.execute("UPDATE items SET llm_status = 'pending'")
    conn.commit()


def save_llm_result(conn, item_id, r):
    conn.execute(
        "UPDATE items SET score = ?, summary_zh = ?, category = ?, tags = ?,"
        " why_zh = ?, idea_zh = ?, title_zh = ?, evidence = ?, risk_zh = ?, llm_status = 'done' WHERE id = ?",
        (r["score"], r["summary"], r["category"], r["tags"], r["why"], r["idea"],
         r.get("title_zh", ""), r.get("evidence", ""), r.get("risk", ""), item_id),
    )


def mark_failed(conn, item_ids):
    conn.executemany("UPDATE items SET llm_status = 'failed' WHERE id = ?", [(i,) for i in item_ids])


def query_items(conn, mode="selected", q=None, cat=None, limit=200):
    where = ["llm_status = 'done'"]
    args = []
    if mode == "selected":
        where.append("score >= 7")
    if cat:
        where.append("category = ?")
        args.append(cat)
    if q:
        where.append("(title LIKE ? OR summary_zh LIKE ? OR idea_zh LIKE ?)")
        args += ["%" + q + "%"] * 3
    sql = ("SELECT " + ITEM_FIELDS + " FROM items WHERE " + " AND ".join(where)
           + " ORDER BY published_at DESC LIMIT ?")
    args.append(limit)
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


# published_at 存 UTC；分组和展示一律按北京时间（UTC+8）
LOCAL_DAY = "date(replace(replace(published_at,'T',' '),'Z',''), '+8 hours')"


def top_picks(conn, day=None, limit=3):
    """某天（默认最近一天，北京时间）分数最高、带选题角度的条目。"""
    if day is None:
        row = conn.execute(
            "SELECT " + LOCAL_DAY + " AS d FROM items WHERE llm_status='done'"
            " ORDER BY published_at DESC LIMIT 1").fetchone()
        if not row:
            return []
        day = row["d"]
    rows = conn.execute(
        "SELECT " + ITEM_FIELDS + " FROM items WHERE llm_status='done'"
        " AND " + LOCAL_DAY + " = ? AND idea_zh != '' AND idea_zh IS NOT NULL"
        " ORDER BY score DESC, published_at DESC LIMIT ?",
        (day, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def daily_days(conn, take=7):
    """最近 N 天（北京时间）的日期与条数（仅精选）。"""
    rows = conn.execute(
        "SELECT " + LOCAL_DAY + " AS d, COUNT(*) AS total,"
        " SUM(CASE WHEN score >= 7 THEN 1 ELSE 0 END) AS selected"
        " FROM items WHERE llm_status='done' GROUP BY d ORDER BY d DESC LIMIT ?",
        (take,),
    ).fetchall()
    return [dict(r) for r in rows]


def items_of_day(conn, day, min_score=7, limit=15):
    rows = conn.execute(
        "SELECT " + ITEM_FIELDS + " FROM items WHERE llm_status='done'"
        " AND " + LOCAL_DAY + " = ? AND score >= ?"
        " ORDER BY score DESC, published_at DESC LIMIT ?",
        (day, min_score, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def stats(conn):
    row = conn.execute(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN llm_status = 'pending' THEN 1 ELSE 0 END) AS pending,"
        " SUM(CASE WHEN llm_status = 'done' THEN 1 ELSE 0 END) AS done,"
        " SUM(CASE WHEN score >= 7 THEN 1 ELSE 0 END) AS selected,"
        " MAX(fetched_at) AS last_fetch"
        " FROM items"
    ).fetchone()
    return dict(row)
