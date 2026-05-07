# AI 审计

从 Excel 读取审计任务，查询 Dify 知识库，多线程并发调用 Ollama 生成分析结果，输出到 Excel。

## 快速开始

```bash
pip install -r requirements.txt
python main.py

# 内网环境

## 下载所有依赖（含依赖的依赖）
pip download -r requirements.txt -d packages
## 内网电脑安装
pip install --no-index --find-links=packages -r requirements.txt
```

## 配置

编辑 `config.yaml`：

```yaml
ollama:
  model: "qwen3:4b"
  servers:
    - url: "http://localhost:11434"
      concurrency: 2        # 该服务器允许的并发请求数
    - url: "http://192.168.1.100:11434"
      concurrency: 2
  timeout: 300              # 单次请求超时秒数
  # 可选：自定义 system prompt 和模型参数
  # system_prompt: "你是一个审计判断模型..."
  # options:
  #   temperature: 0.2
  #   seed: 42
  #   top_k: 1

dify:
  api_key: "dataset-xxxx"
  base_url: "http://localhost/v1"
  top_k: 8
  score_threshold: 0.0
  retry_attempts: 3         # Dify 查询失败重试次数
  retry_delay: 3.0          # 重试间隔（秒）

data:
  audit_prompts: "./data/audit_prompts.xlsx"
  projects: "./data/projects.xlsx"
  output: "./output/processed_audit.xlsx"

logging:
  level: "INFO"
  file: "./logs/ai_audit.log"
  max_bytes: 10485760       # 10 MB
  backup_count: 5
```

### 多服务器并发

`servers` 列表中可添加任意数量的 Ollama 服务器。每台服务器的 `concurrency` 决定同时发往该服务器的最大请求数，程序的总并发数等于所有服务器 `concurrency` 之和。

### 自定义模型参数

`ollama` 下的 `system_prompt` 和 `options` 均为可选字段，不配置时使用内置默认值（低温度、确定性采样，适合审计判断场景）。`options` 支持所有 [Ollama 模型参数](https://github.com/ollama/ollama/blob/main/docs/modelfile.md#valid-parameters-and-values)。

## 数据文件格式

**`projects.xlsx`** — 项目列表：

| 列名           | 说明             |
|--------------|----------------|
| `name`       | 项目名称           |
| `audit_type` | 审计类型（用于关联审计问题） |
| `kb_id`      | Dify 知识库 ID    |

**`audit_prompts.xlsx`** — 审计问题列表：

| 列名               | 说明       |
|------------------|----------|
| `audit_type`     | 审计类型     |
| `audit_question` | 审计问题描述   |
| `audit_content`  | 识别重点内容   |
| `audit_keywords` | 知识库检索关键词 |

程序将两表按 `audit_type` 内连接，对每一行执行：检索知识库 → 构建提示词 → 调用 Ollama → 解析结果。

## 输出

结果写入 `output/processed_audit.xlsx`，在原有列基础上追加：

| 列名         | 说明          |
|------------|-------------|
| `matched`  | 是否发现问题（布尔值） |
| `thinking` | 模型思考过程      |
| `text`     | 模型完整回复（失败时为 `DIFY_ERROR` 或 `OLLAMA_ERROR`） |

日志同时输出到控制台和 `logs/ai_audit.log`（滚动，最大 10 MB，保留 5 份）。

## 辅助工具

### `analize.py` — 批量生成 Markdown 分析报告

读取处罚案例 Excel，按违规问题分组，调用 Ollama 生成结构化报告。

```bash
python analize.py --input ./data/cases.xlsx --output ./reports
```

参数：

| 参数        | 说明                                        |
|-----------|-------------------------------------------|
| `--input` | 输入 xlsx（必填，需含 `违规问题`、`行为描述`、`处罚结果` 列） |
| `--output` | 输出目录（默认 `output-md`）                     |
| `--model`  | 模型名（默认读取 config.yaml）                    |
| `--config` | 配置文件路径（默认 `config.yaml`）                  |

## 项目结构

```
ai-audit/
├── config.yaml        # 运行时配置
├── config.py          # 配置数据类（typed configuration）
├── main.py            # 主入口：生产-消费流水线
├── dify_client.py     # Dify 知识库 API 客户端
├── ollama_pool.py     # Ollama 服务器资源池（线程安全）
├── data_loader.py     # Excel 数据加载与校验
├── processor.py       # 提示词构建 / OCR 清洗 / 结果解析
├── analize.py         # 辅助工具：批量生成 Markdown 分析报告
├── data/              # 输入数据（gitignored）
├── data-example/      # 示例数据
├── output/            # 输出结果（gitignored）
├── logs/              # 日志（gitignored）
├── packages/          # 离线 wheel 包（gitignored）
└── requirements.txt   # 依赖清单
```
