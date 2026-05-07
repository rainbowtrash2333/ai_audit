import logging
import re

logger = logging.getLogger(__name__)


def clean_content(text: str) -> str:
    """清洗 OCR 文本：去中文间空格、压缩空格、修正换行错位。"""
    if not text:
        return text

    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[，。！？；：])", "", text)
    text = re.sub(r"(?<=[，。！？；：])\s+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.strip() for line in text.splitlines())
    return text


def build_prompt(knowledge: list[str], audit_question: str, audit_content: str) -> str:
    """构建审计分析提示词。"""
    knowledge_text = "\n".join(knowledge)
    knowledge_text = clean_content(knowledge_text)

    return f"""你是一名审计分析助手。任务是根据提供的材料判断是否存在"{audit_question}"特征。

# 强化注意事项（请严格遵守）：
1. 仅在存在明确证据时判断"是"；若证据不充分可输出"否"；不要基于猜测或弱关联判断；
2. 忽略文本中的所有 OCR 错误，包括：
   - 中文分词空格（如"实 地 开 展"）
   - 错别字、同音字、近似字
   - 数字错误或格式错位
   - 标点、换行、排版异常
3. 输出简洁、客观，只提供结论，不展开推理或评论；
4. 严格遵守输出格式，禁止添加额外内容；
5. 如果文本中信息不足，必须输出"可能存在"，不要凭印象或常识补充。

# 识别重点：
{audit_content}

# 审计材料：
`【】`中的内容为**文件标题**
{knowledge_text}

# 输出格式（必须严格按照此格式输出）：
【是否发现问题】是/否
【问题摘要】如存在或可能存在，简要说明
【依据片段】摘录原文关键句（1-2条）
【判断说明】简要说明理由
【内容摘要】**文件标题**+完整核心内容
"""


def parse_matched(text: str) -> bool:
    """从模型输出中解析是否发现问题。

    Returns:
        True: 输出为'是'或'可能存在'
        False: 输出为'否'或解析失败
    """
    match = re.search(r"【是否发现问题】\s*(是|否|可能存在)", text)
    if match:
        return match.group(1) in ("是", "可能存在")

    logger.warning("Could not parse 【是否发现问题】 from response, defaulting to False")
    return False
