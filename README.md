# auto-dify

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
  timeout: 300

dify:
  api_key: "dataset-xxxx"
  base_url: "http://localhost/v1"
  top_k: 8
  score_threshold: 0.0

data:
  audit_prompts: "./data/audit_prompts.xlsx"
  projects: "./data/projects.xlsx"
  output: "./output/processed_audit.xlsx"

logging:
  level: "INFO"
  file: "./logs/auto_dify.log"
```

### 多服务器并发

`servers` 列表中可添加任意数量的 Ollama 服务器。每台服务器的 `concurrency` 决定同时发往该服务器的最大请求数，程序的总并发数等于所有服务器
`concurrency` 之和。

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
| `text`     | 模型完整回复      |

日志同时输出到控制台和 `logs/auto_dify.log`（滚动，最大 10 MB，保留 5 份）。

## 项目结构

```
auto-dify/
├── config.yaml        # 配置文件
├── main.py            # 入口
├── dify_client.py     # Dify 知识库客户端
├── ollama_pool.py     # Ollama 服务器资源池
├── data_loader.py     # Excel 数据加载
├── processor.py       # 提示词构建与结果解析
├── data/              # 输入数据
└── output/            # 输出结果
```
