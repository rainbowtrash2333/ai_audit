import pandas as pd
import requests
import argparse
import os
import re

OLLAMA_URL = "http://localhost:11434/api/generate"


def read_excel(path):
    return pd.read_excel(path)


# 防止文件名非法
def safe_filename(name):
    return re.sub(r'[\\/*?:"<>|]', "_", str(name))


def build_prompt(problem, group_df):
    cases = ""
    for idx, row in enumerate(group_df.itertuples(), 1):
        cases += f"""
案例{idx}：
行为描述：{row.行为描述}
处罚结果：{row.处罚结果}
"""

    prompt = f"""
你是金融监管分析专家，请基于以下案例整理形成处罚分析资料。

要求：
1. 严格输出Markdown
2. 本报告以“资料整理”为目标，而非简要总结，需尽可能保留原始信息
3. 不要过度概括，不要压缩细节，要让阅读者直接了解实际情况
4. 语言风格：正式、客观、偏监管通报风格
5. 禁止输出任何解释性话语（如“以下是分析”等）

结构如下：

# {problem}

## 案例1
### 行为描述
（基于原始内容整理，保留关键事实、时间、主体、行为过程，不要一句话概括）

### 处罚结果
（完整呈现处罚措施、金额、对象等，简洁）

### 法律依据
（如原文未体现，写“需人工补充”，不要编造）

---

（按案例逐条展开，不要合并，不要省略）

案例数据：
{cases}
"""

    return prompt


def call_ollama(prompt, model):
    resp = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    return resp.json()["response"]


def main(input_file, output_dir, model):
    df = read_excel(input_file)

    required_cols = ["违规问题", "行为描述", "处罚结果"]
    for col in required_cols:
        if col not in df.columns:
            raise ValueError(f"缺少字段: {col}")

    grouped = df.groupby("违规问题")

    os.makedirs(output_dir, exist_ok=True)

    for problem, group in grouped:
        print(f"处理: {problem}")

        prompt = build_prompt(problem, group)
        result_md = call_ollama(prompt, model)

        filename = safe_filename(problem) + ".md"
        filepath = os.path.join(output_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(result_md.strip())

    print(f"完成，输出目录: {output_dir}")



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="输入xlsx")
    parser.add_argument("--output", default="output-md", help="输出markdown")
    parser.add_argument("--model", default="deepseek-r1:7b", help="ollama模型")

    args = parser.parse_args()

    main(args.input, args.output, args.model)