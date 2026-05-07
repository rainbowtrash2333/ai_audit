import logging
import logging.handlers
import queue
import threading
import time
from pathlib import Path

import pandas as pd
import yaml

from data_loader import load_audit_prompts, load_projects
from dify_client import DifyClient
from ollama_pool import OllamaPool
from processor import build_prompt, parse_matched


# ──────────────────────────── 初始化 ────────────────────────────

def setup_logging(level: str, log_file: str, max_bytes: int, backup_count: int) -> None:
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    fmt = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    handlers: list[logging.Handler] = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(
            log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
        ),
    ]
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format=fmt,
        handlers=handlers,
        force=True,
    )


def load_config(path: str = "config.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ──────────────────────────── 生产者：Dify 查询（单线程）────────────────────────────

def dify_producer(
        rows: list[dict],
        dify_cfg: dict,
        work_q: queue.Queue,
) -> None:
    """单线程顺序查询 Dify，将 (row, contents) 放入 work_q。"""
    logger = logging.getLogger("producer")
    dify = DifyClient(dify_cfg["base_url"], dify_cfg["api_key"])
    for row in rows:
        tag = f"[{row.get('name') or row.get('kb_id', '?')}] {row['audit_question'][:40]}"
        contents = None
        for attempt in range(1, 4):
            try:
                contents = dify.retrieve(
                    row["kb_id"],
                    row["audit_keywords"],
                    top_k=dify_cfg.get("top_k", 8),
                    score_threshold=dify_cfg.get("score_threshold", 0.0),
                )
                logger.info(f"Retrieved  {tag}")
                break
            except Exception:
                logger.warning(f"Dify error (attempt {attempt}/3) {tag}", exc_info=True)
                if attempt < 3:
                    time.sleep(3)
        work_q.put((row, contents))  # contents=None 表示 3 次均失败
    work_q.put(None)  # 哨兵：通知消费者生产结束


# ──────────────────────────── 消费者：Ollama 推理（多线程）────────────────────────────

def ollama_consumer(
        work_q: queue.Queue,
        result_q: queue.Queue,
        pool: OllamaPool,
) -> None:
    """从 work_q 取任务，调用 Ollama，将结果放入 result_q。"""
    logger = logging.getLogger("consumer")
    while True:
        item = work_q.get()
        if item is None:
            work_q.put(None)  # 传递哨兵给其他消费者后退出
            break
        row, contents = item
        tag = f"[{row.get('name') or row.get('kb_id', '?')}] {row['audit_question'][:40]}"
        if contents is None:
            result_q.put({**row, "matched": False, "thinking": "", "text": "ERROR"})
            continue
        try:
            prompt = build_prompt(knowledge=contents, audit_question=row["audit_question"],
                                  audit_content=row["audit_content"])
            thinking, text = pool.call(prompt)
            matched = parse_matched(text)
            logger.info(f"Done   {tag}  matched={matched}")
            result_q.put({**row, "matched": matched, "thinking": thinking, "text": text})
        except Exception:
            logger.exception(f"Ollama error  {tag}")
            result_q.put({**row, "matched": False, "thinking": "", "text": "ERROR"})


# ──────────────────────────── 写入线程 ────────────────────────────

def writer_thread(result_q: queue.Queue, output_file: str, total: int) -> None:
    """独立线程负责将结果顺序追加写入 Excel，避免多线程并发写文件。"""
    logger = logging.getLogger("writer")
    saved = 0
    while saved < total:
        result = result_q.get()
        row_df = pd.DataFrame([result])
        with pd.ExcelWriter(
                output_file, mode="a", if_sheet_exists="overlay", engine="openpyxl"
        ) as writer:
            sheet = writer.sheets.get("Sheet1") or writer.book.active
            row_df.to_excel(writer, index=False, header=False, startrow=sheet.max_row)
        saved += 1
        logger.info(f"Saved {saved}/{total}")


# ──────────────────────────── 入口 ────────────────────────────

def main() -> None:
    config = load_config()

    log_cfg = config.get("logging", {})
    setup_logging(
        level=log_cfg.get("level", "INFO"),
        log_file=log_cfg.get("file", "./logs/auto_dify.log"),
        max_bytes=log_cfg.get("max_bytes", 10 * 1024 * 1024),
        backup_count=log_cfg.get("backup_count", 5),
    )
    logger = logging.getLogger(__name__)
    logger.info("=== auto-dify started ===")

    dify_cfg = config["dify"]
    ollama_cfg = config["ollama"]
    data_cfg = config.get("data", {})

    pool = OllamaPool(
        servers=ollama_cfg["servers"],
        model=ollama_cfg["model"],
        timeout=ollama_cfg.get("timeout", 300),
    )

    projects = load_projects(data_cfg.get("projects", "./data/projects.xlsx"))
    prompts = load_audit_prompts(data_cfg.get("audit_prompts", "./data/audit_prompts.xlsx"))

    df = pd.merge(projects, prompts, on="audit_type", how="inner")
    total = len(df)
    logger.info(f"Total tasks: {total}")

    output_file = data_cfg.get("output", "./output/processed_audit.xlsx")
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)

    # 写入表头（空 DataFrame）
    df.iloc[0:0].assign(matched=False, thinking="", text="").to_excel(output_file, index=False)
    logger.info(f"Output file initialized: {output_file}")

    rows = df.to_dict("records")
    work_q: queue.Queue = queue.Queue(maxsize=10)
    result_q: queue.Queue = queue.Queue()

    # 生产者：单线程顺序查询 Dify（避免并发 400 错误）
    producer = threading.Thread(
        target=dify_producer, args=(rows, dify_cfg, work_q), daemon=True, name="dify-producer"
    )
    producer.start()

    # 消费者：多线程并发调用 Ollama（槽位数决定并发度）
    num_consumers = pool.total_slots
    logger.info(f"Starting {num_consumers} Ollama consumer thread(s)")
    consumers = [
        threading.Thread(
            target=ollama_consumer, args=(work_q, result_q, pool),
            daemon=True, name=f"ollama-consumer-{i}",
        )
        for i in range(num_consumers)
    ]
    for t in consumers:
        t.start()

    # 写入线程
    writer = threading.Thread(
        target=writer_thread, args=(result_q, output_file, total), daemon=True, name="writer"
    )
    writer.start()

    producer.join()
    for t in consumers:
        t.join()
    writer.join()

    logger.info(f"=== All done. Results saved to {output_file} ===")


if __name__ == "__main__":
    main()
