import logging
import queue

from ollama import Client

logger = logging.getLogger(__name__)


class OllamaPool:
    """线程安全的 Ollama 服务器资源池。
    每台服务器按 concurrency 放入相应数量的槽位。
    工作线程调用 call() 时自动借用一个槽位，用完后归还，
    槽位耗尽时后续请求自动阻塞等待。
    """

    def __init__(self, servers: list[dict], model: str, timeout: int = 300):
        self.model = model
        self.timeout = timeout
        self._pool: queue.Queue[str] = queue.Queue()
        self._total_slots = 0

        for server in servers:
            url = server["url"].rstrip("/")
            slots = server.get("concurrency", 1)
            for _ in range(slots):
                self._pool.put(url)
            self._total_slots += slots
            logger.info(f"Registered Ollama server {url} with {slots} slot(s)")

        logger.info(
            f"OllamaPool ready: {len(servers)} server(s), "
            f"{self._total_slots} total slot(s), model={model}"
        )

    @property
    def total_slots(self) -> int:
        return self._total_slots

    def call(self, prompt: str) -> tuple[str, str]:
        """从池中借用一个服务器槽位，发送请求后归还。

        Returns:
            (thinking, text) 元组
        """
        url = self._pool.get()  # 阻塞直到有空闲槽位
        logger.debug(f"Acquired slot: {url}  (remaining={self._pool.qsize()})")
        try:
            thinking, text = self._call_server(url, prompt)
            return thinking, text
        finally:
            self._pool.put(url)
            logger.debug(f"Released slot: {url}  (remaining={self._pool.qsize()})")

    def _call_server(self, url: str, prompt: str) -> tuple[str, str]:
        client = Client(host=url, timeout=self.timeout)
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个审计判断模型。\n"
                    "任务：只根据语义判断，不做文本质量分析。\n"
                    "必须遵守：\n"
                    "1. 忽略分词产生的空格（如：实 地 开 展）。\n"
                    "2. 忽略错别字、同音字、近似字。\n"
                    "3. 忽略数字错误或格式问题。\n"
                    "4. 忽略语法、标点、排版问题。\n"
                    "5. 不得评价文本质量，不得纠错。\n"
                    "6. 禁止过多 thinking\n"
                    "7. 不允许回忆审计材料，只根据当前提供材料判断\n"
                    "只输出最终判断结果，不要解释。"
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ]
        stream = client.chat(
            model=self.model,
            messages=messages,
            stream=True,
            options={
                # 核心：降低随机性（越低越稳定）
                "temperature": 0.2,

                # 控制输出集中度（建议配合 temperature 使用）
                "top_p": 0.7,

                # 限制胡乱扩展
                "top_k": 1,

                # 防止重复（你之前说会重复，这个很关键）
                "repeat_penalty": 1.15,

                # 控制最大输出长度（审计场景建议短一点）
                "num_predict": 512,

                # 避免跑偏（可选）
                "presence_penalty": 0.0,
                "frequency_penalty": 0.2,

                # 固定随机种子（重要：保证可复现）
                "seed": 42,
                "stop": ["<|endoftext|>"]
            }
        )
        thinking_parts: list[str] = []
        text_parts: list[str] = []

        for chunk in stream:
            msg = chunk.message if hasattr(chunk, "message") else {}
            # print(f'\n{msg}')
            t = getattr(msg, "thinking", None) or (
                msg.get("thinking") if isinstance(msg, dict) else None
            )
            c = getattr(msg, "content", None) or (
                msg.get("content") if isinstance(msg, dict) else None
            )

            if t:
                thinking_parts.append(t)
                # 实时显示思考内容
                print(f"{t}", end='', flush=True)  # 或者 logger.debug(f"[thinking] {t}")

            if c:
                text_parts.append(c)
                # 实时显示输出内容
                print(f"{c}", end='', flush=True)  # 或者 logger.debug(f"[content] {c}")

        # 循环结束后，可汇总完整内容
        thinking = "".join(thinking_parts)
        text = "".join(text_parts)
        logger.debug(
            f"[{url}] thinking={len(thinking)}chars  text={len(text)}chars"
        )
        return thinking, text
