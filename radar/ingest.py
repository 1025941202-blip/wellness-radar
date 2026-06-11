"""抓取管道：拉信源 → 去重入库 → DeepSeek 打分。

用法:
  python3 -m radar.ingest             # 跑一轮
  python3 -m radar.ingest --loop 900  # 每 15 分钟跑一轮（常驻）
  python3 -m radar.ingest --rescore   # 全库重新打分（改了 persona 或 prompt 后用）
"""
import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from radar import db, feeds, llm
from radar.common import load_env, load_sources

BATCH_SIZE = 10
LLM_WORKERS = 4


def fetch_all(sources):
    items, errors = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(feeds.fetch_feed, s): s for s in sources}
        for fut in as_completed(futures):
            source = futures[fut]
            try:
                got = fut.result()
                items.extend(got)
                print("  抓取 {:<16} {} 条".format(source["name"], len(got)))
            except Exception as e:
                errors.append((source["name"], e))
                print("  抓取 {:<16} 失败: {}".format(source["name"], e))
    return items, errors


def process_pending(conn, max_items):
    pending = db.pending_items(conn, max_items)
    if not pending:
        return 0
    batches = [pending[i : i + BATCH_SIZE] for i in range(0, len(pending), BATCH_SIZE)]
    processed = 0
    # LLM 调用并发跑，SQLite 写入留在主线程
    with ThreadPoolExecutor(max_workers=LLM_WORKERS) as pool:
        futures = {pool.submit(llm.score_batch, b): b for b in batches}
        for fut in as_completed(futures):
            batch = futures[fut]
            try:
                results = fut.result()
            except RuntimeError as e:
                print("  LLM 批次失败，跳过 {} 条: {}".format(len(batch), e))
                db.mark_failed(conn, [b["id"] for b in batch])
                conn.commit()
                continue
            for i, item in enumerate(batch):
                r = results.get(i)
                if r:
                    db.save_llm_result(conn, item["id"], r)
                else:
                    db.mark_failed(conn, [item["id"]])
            conn.commit()
            processed += len(batch)
            print("  LLM 已处理 {}/{}".format(processed, len(pending)))
    return processed


def run_once():
    sources = load_sources()
    conn = db.connect()
    print("== 抓取 {} 个信源 ==".format(len(sources)))
    items, _ = fetch_all(sources)
    new_count = db.insert_items(conn, items)
    print("== 抓到 {} 条，新增 {} 条 ==".format(len(items), new_count))
    max_llm = int(os.environ.get("MAX_LLM_PER_RUN", "150"))
    processed = process_pending(conn, max_llm)
    print("== 本轮 LLM 处理 {} 条 | 库内统计: {} ==".format(processed, db.stats(conn)))
    conn.close()


def main():
    load_env()
    if "DEEPSEEK_API_KEY" not in os.environ:
        sys.exit("缺少 DEEPSEEK_API_KEY，请在项目根目录 .env 中配置")
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", type=int, metavar="SECONDS", help="循环模式，每 N 秒跑一轮")
    parser.add_argument("--rescore", action="store_true", help="全库重置为待处理后重新打分")
    args = parser.parse_args()
    if args.rescore:
        conn = db.connect()
        db.reset_all_pending(conn)
        total = db.stats(conn)["total"]
        conn.close()
        os.environ["MAX_LLM_PER_RUN"] = str(max(total, 150))
        print("已重置 {} 条为待处理，开始重新打分".format(total))
    if args.loop:
        while True:
            try:
                run_once()
            except Exception as e:
                print("本轮失败: {}".format(e))
            time.sleep(args.loop)
    else:
        run_once()


if __name__ == "__main__":
    main()
