import argparse
import logging
import os
import re
from pathlib import Path

import pandas as pd

from config import AppConfig
from ollama_pool import OllamaPool

logger = logging.getLogger(__name__)


def safe_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "_", str(name))


def build_prompt(problem: str, group_df: pd.DataFrame) -> str:
    cases = ""
    for idx, row in enumerate(group_df.itertuples(), 1):
        cases += f"""
案例{idx}：
行为描述：{row.行为描述}
处罚结果：{row.处罚结果}
"""

    return f"""
你是金融监管分析专家，请基于以下案例整理形成处罚分析资料。

要求：
1. 严格输出Markdown
2. 本报告以"资料整理"为目标，而非简要总结，需尽可能保留原始信息
3. 不要过度概括，不要压缩细节，要让阅读者直接了解实际情况
4. 语言风格：正式、客观、偏监管通报风格
5. 禁止输出任何解释性话语（如"以下是分析"等）

结构如下：

# {problem}

## 案例1
### 行为描述
（基于原始内容整理，保留关键事实、时间、主体、行为过程，不要一句话概括）

### 处罚结果
（完整呈现处罚措施、金额、对象等，简洁）

### 法律依据
（如原文未体现，写"需人工补充"，不要编造）

---

（按案例逐条展开，不要合并，不要省略）

案例数据：
{cases}
"""


def main(input_file: str, output_dir: str, model: str | None = None, config_path: str = "config.yaml") -> None:
    config = AppConfig.from_yaml(config_path)

    model = model or config.ollama.model

    pool = OllamaPool(
        servers=config.ollama.servers,
        model=model,
        timeout=config.ollama.timeout,
        options=config.ollama.options,
    )

    df = pd.read_excel(input_file)

    required_cols = ["违规问题", "行为描述", "处罚结果"]
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise ValueError(f"缺少字段: {missing}")

    os.makedirs(output_dir, exist_ok=True)

    grouped = df.groupby("违规问题")
    for problem, group in grouped:
        logger.info(f"Processing: {problem}")

        prompt = build_prompt(problem, group)
        try:
            thinking, result_md = pool.call(prompt)
        except Exception:
            logger.exception(f"Ollama error for: {problem}")
            continue

        filepath = Path(output_dir) / f"{safe_filename(problem)}.md"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(result_md.strip())

        logger.info(f"Saved: {filepath}")

    logger.info(f"Done. Output: {output_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate Markdown analysis reports from Excel")
    parser.add_argument("--input", required=True, help="Input xlsx file path")
    parser.add_argument("--output", default="output-md", help="Output markdown directory")
    parser.add_argument("--model", default=None, help="Ollama model name (default: from config.yaml)")
    parser.add_argument("--config", default="config.yaml", help="Config file path")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    main(args.input, args.output, args.model, args.config)
