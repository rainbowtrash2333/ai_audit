import logging
import queue

from ollama import Client

logger = logging.getLogger(__name__)

# 使用唯一对象作为哨兵值，避免与 None 合法结果混淆
_SENTINEL = object()


class OllamaPool:
    """线程安全的 Ollama 服务器资源池。

    每台服务器按 concurrency 放入相应数量的槽位。
    工作线程调用 call() 时自动借用一个槽位，用完后归还，
    槽位耗尽时后续请求自动阻塞等待。
    """

    def __init__(
        self,
        servers: list[dict],
        model: str,
        timeout: int = 300,
        system_prompt: str | None = None,
        options: dict | None = None,
    ):
        self.model = model
        self.timeout = timeout
        self.system_prompt = system_prompt or ""
        self.options = options or {}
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
        url = self._pool.get()
        logger.debug(f"Acquired slot: {url}  (remaining={self._pool.qsize()})")
        try:
            return self._call_server(url, prompt)
        finally:
            self._pool.put(url)
            logger.debug(f"Released slot: {url}  (remaining={self._pool.qsize()})")

    def _call_server(self, url: str, prompt: str) -> tuple[str, str]:
        client = Client(host=url, timeout=self.timeout)
        messages = []

        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.append({"role": "user", "content": prompt})

        stream = client.chat(
            model=self.model,
            messages=messages,
            stream=True,
            options=self.options,
        )

        thinking_parts: list[str] = []
        text_parts: list[str] = []

        for chunk in stream:
            msg = chunk.message if hasattr(chunk, "message") else {}
            t = getattr(msg, "thinking", None) or (
                msg.get("thinking") if isinstance(msg, dict) else None
            )
            c = getattr(msg, "content", None) or (
                msg.get("content") if isinstance(msg, dict) else None
            )

            if t:
                thinking_parts.append(t)
                logger.debug(f"[thinking] {t}")

            if c:
                text_parts.append(c)
                logger.debug(f"[content] {c}")

        thinking = "".join(thinking_parts)
        text = "".join(text_parts)
        logger.debug(f"[{url}] thinking={len(thinking)}chars  text={len(text)}chars")
        return thinking, text
