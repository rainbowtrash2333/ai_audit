import logging
import logging.handlers
import queue
import threading
import time
from pathlib import Path

import pandas as pd

from config import AppConfig, DifyConfig
from data_loader import load_audit_prompts, load_projects
from dify_client import DifyClient
from ollama_pool import OllamaPool
from processor import build_prompt, parse_matched

logger = logging.getLogger(__name__)
_SENTINEL = object()


# ──────────────────────────── 日志 ────────────────────────────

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


# ──────────────────────────── 生产者 ────────────────────────────

def _dify_producer(
    rows: list[dict],
    dify_cfg: DifyConfig,
    work_q: queue.Queue,
    num_consumers: int,
) -> None:
    """单线程顺序查询 Dify，将 (row, contents) 放入 work_q。
    完成后放入 N 个哨兵（每个消费者一个）通知退出。"""
    log = logging.getLogger("producer")
    dify = DifyClient(dify_cfg.base_url, dify_cfg.api_key)

    for row in rows:
        tag = f"[{row.get('name') or row.get('kb_id', '?')}] {row['audit_question'][:40]}"
        contents = None
        for attempt in range(1, dify_cfg.retry_attempts + 1):
            try:
                contents = dify.retrieve(
                    row["kb_id"],
                    row["audit_keywords"],
                    top_k=dify_cfg.top_k,
                    score_threshold=dify_cfg.score_threshold,
                )
                log.info(f"Retrieved  {tag}")
                break
            except Exception:
                log.warning(f"Dify error (attempt {attempt}/{dify_cfg.retry_attempts}) {tag}", exc_info=True)
                if attempt < dify_cfg.retry_attempts:
                    time.sleep(dify_cfg.retry_delay)
        work_q.put((row, contents))

    for _ in range(num_consumers):
        work_q.put(_SENTINEL)
    log.info("Producer finished")


# ──────────────────────────── 消费者 ────────────────────────────

def _ollama_consumer(
    work_q: queue.Queue,
    result_q: queue.Queue,
    pool: OllamaPool,
) -> None:
    """从 work_q 取任务，调用 Ollama，将结果放入 result_q。"""
    log = logging.getLogger("consumer")
    while True:
        item = work_q.get()
        if item is _SENTINEL:
            break

        row, contents = item
        tag = f"[{row.get('name') or row.get('kb_id', '?')}] {row['audit_question'][:40]}"

        if contents is None:
            result_q.put({**row, "matched": False, "thinking": "", "text": "DIFY_ERROR"})
            log.warning(f"Dify failed for {tag}")
            continue

        try:
            prompt = build_prompt(
                knowledge=contents,
                audit_question=row["audit_question"],
                audit_content=row["audit_content"],
            )
            thinking, text = pool.call(prompt)
            matched = parse_matched(text)
            log.info(f"Done   {tag}  matched={matched}")
            result_q.put({**row, "matched": matched, "thinking": thinking, "text": text})
        except Exception:
            log.exception(f"Ollama error  {tag}")
            result_q.put({**row, "matched": False, "thinking": "", "text": "OLLAMA_ERROR"})


# ──────────────────────────── 流水线 ────────────────────────────

def run_pipeline(config: AppConfig) -> None:
    log = logging.getLogger(__name__)
    log.info("=== auto-dify started ===")

    pool = OllamaPool(
        servers=config.ollama.servers,
        model=config.ollama.model,
        timeout=config.ollama.timeout,
        system_prompt=config.ollama.system_prompt,
        options=config.ollama.options,
    )

    projects = load_projects(config.data.projects)
    prompts = load_audit_prompts(config.data.audit_prompts)
    df = pd.merge(projects, prompts, on="audit_type", how="inner")
    total = len(df)
    log.info(f"Total tasks: {total}")

    if total == 0:
        log.warning("No tasks to process after merge. Check audit_type consistency.")
        return

    output_file = config.data.output
    Path(output_file).parent.mkdir(parents=True, exist_ok=True)

    rows = df.to_dict("records")
    num_consumers = pool.total_slots

    work_q: queue.Queue = queue.Queue(maxsize=num_consumers * 2)
    result_q: queue.Queue = queue.Queue()

    # 启动线程
    producer = threading.Thread(
        target=_dify_producer,
        args=(rows, config.dify, work_q, num_consumers),
        name="dify-producer",
    )
    producer.start()

    consumers = [
        threading.Thread(
            target=_ollama_consumer,
            args=(work_q, result_q, pool),
            name=f"ollama-consumer-{i}",
        )
        for i in range(num_consumers)
    ]
    for t in consumers:
        t.start()

    log.info(f"Started {num_consumers} Ollama consumer thread(s)")

    # 收集所有结果（阻塞等待）
    results: list[dict] = []
    for i in range(total):
        result = result_q.get()
        results.append(result)
        log.debug(f"Collected result {i + 1}/{total}")

    # 等待所有线程退出
    producer.join()
    for t in consumers:
        t.join()
    log.info("All threads finished")

    # 一次性写入 Excel
    result_df = pd.DataFrame(results)
    result_df.to_excel(output_file, index=False)
    log.info(f"=== All done. Results saved to {output_file} ===")


# ──────────────────────────── 入口 ────────────────────────────

def main() -> None:
    config = AppConfig.from_yaml()

    setup_logging(
        level=config.logging.level,
        log_file=config.logging.file,
        max_bytes=config.logging.max_bytes,
        backup_count=config.logging.backup_count,
    )

    run_pipeline(config)


if __name__ == "__main__":
    main()
