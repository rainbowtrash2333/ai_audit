from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class OllamaServer:
    url: str
    concurrency: int = 1

    def __post_init__(self):
        self.url = self.url.rstrip("/")


@dataclass
class OllamaConfig:
    model: str = "deepseek-r1:7b"
    servers: list[dict] = field(default_factory=list)
    timeout: int = 300
    options: dict = field(default_factory=lambda: {
        "temperature": 0.2,
        "top_p": 0.7,
        "top_k": 1,
        "repeat_penalty": 1.15,
        "num_predict": 512,
        "presence_penalty": 0.0,
        "frequency_penalty": 0.2,
        "seed": 42,
        "stop": ["<|endoftext|>"],
    })
    system_prompt: str = (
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

    def get_servers(self) -> list[OllamaServer]:
        return [OllamaServer(**s) for s in self.servers]

    @property
    def total_slots(self) -> int:
        return sum(s.get("concurrency", 1) for s in self.servers)


@dataclass
class DifyConfig:
    api_key: str = ""
    base_url: str = ""
    top_k: int = 8
    score_threshold: float = 0.0
    retry_attempts: int = 3
    retry_delay: float = 3.0

    def __post_init__(self):
        self.base_url = self.base_url.rstrip("/")


@dataclass
class DataConfig:
    audit_prompts: str = "./data/audit_prompts.xlsx"
    projects: str = "./data/projects.xlsx"
    output: str = "./output/processed_audit.xlsx"


@dataclass
class LoggingConfig:
    level: str = "INFO"
    file: str = "./logs/auto_dify.log"
    max_bytes: int = 10 * 1024 * 1024
    backup_count: int = 5


@dataclass
class AppConfig:
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    dify: DifyConfig = field(default_factory=DifyConfig)
    data: DataConfig = field(default_factory=DataConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)

    @classmethod
    def from_yaml(cls, path: str = "config.yaml") -> "AppConfig":
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        ollama = OllamaConfig(**raw.get("ollama", {}))
        dify = DifyConfig(**raw.get("dify", {}))
        data = DataConfig(**raw.get("data", {}))
        logging = LoggingConfig(**raw.get("logging", {}))
        return cls(ollama=ollama, dify=dify, data=data, logging=logging)
