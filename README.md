# GitHub Assistant

基于 RAG（检索增强生成）的 GitHub 仓库问答工具。克隆目标仓库、按文件类型切分、生成向量并存入向量库，之后即可用自然语言提问代码库的任何细节。

## 核心组件

| 组件 | 作用 |
|---|---|
| **LlamaIndex** | RAG 编排框架，负责加载、切分、索引与检索 |
| **Elasticsearch** | 向量数据库，存储 embedding 并支持相似度检索 |
| **OpenAI** | 提供 embedding 模型与对话模型 |

## 架构

![GitHub RAG](./images/github-rag.png)

流程说明：

1. 将目标 GitHub 仓库克隆到本地临时目录
2. 用 `SimpleDirectoryReader` 加载仓库中的文档
3. 按文件类型切分：`MarkdownNodeParser` / `SentenceSplitter`（代码文件可启用 `CodeSplitter`）
4. 调用 embedding 模型生成向量
5. 写入向量库（Elasticsearch 或本地）
6. 提问时检索 Top-K 相关片段，交由 LLM 生成回答

## 环境要求

- Python 3.10+（**推荐 3.12**，依赖 wheel 覆盖最全）
- Git
- Windows / macOS / Linux

## 快速开始

### 1. 一键准备环境

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

脚本会自动完成：定位 Python 3.12 → 创建 `.venv` → 安装依赖（阿里云镜像）→ 生成 `.env` → 运行自检。

macOS / Linux 手动执行：

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
cp .env.example .env
```

### 2. 自检

```powershell
.venv\Scripts\python.exe run.py check
```

逐项检查解释器、依赖、配置与运行模式。

### 3. 零配置跑通全链路

```powershell
.venv\Scripts\python.exe run.py demo
```

无需任何凭据，索引本项目自身并完成一次检索问答，用于确认环境无误。

### 4. 接入真实仓库

编辑 `.env`：

```ini
GITHUB_OWNER=your-org
GITHUB_REPO=your-repo
GITHUB_BRANCH=main
OPENAI_API_KEY=sk-...
```

然后：

```powershell
.venv\Scripts\python.exe run.py index          # 克隆仓库并构建索引
.venv\Scripts\python.exe run.py query          # 交互式提问
.venv\Scripts\python.exe run.py query "这个仓库的入口函数在哪里？"   # 单次提问
```

## 运行模式

程序根据 `.env` 中的凭据自动选择模式，无需手动切换：

| 模式 | 触发条件 | 向量库 | Embedding | 问答 |
|---|---|---|---|---|
| `full` | Elasticsearch + OpenAI 均配置 | Elastic Cloud | OpenAI | gpt-4o |
| `local` | 仅配置 OpenAI | 本地 `.storage/` | OpenAI | gpt-4o |
| `offline` | 均未配置 | 本地 `.storage/` | 确定性伪向量 | 直接返回检索片段 |

`offline` 模式用于验证链路是否打通，其相似度为伪向量结果，不具备语义检索能力。

## 目录结构

```
.
├── run.py                        # 统一入口：check / setup / index / query / demo
├── index.py                      # 向量库工厂 + 索引构建
├── query.py                      # 问答入口
├── evaluation.py                 # RAG 效果评估
├── config.py                     # 配置加载与校验
├── connectors/
│   ├── github_connector.py       # 仓库克隆、文件遍历
│   └── elasticsearch_connector.py# 文档切分、ES 写入
├── tests/                        # 测试套件
├── docs/                         # 设计与适配文档
├── setup.ps1                     # Windows 一键环境准备
└── requirements.txt
```

## 效果评估

对指定目录的文档自动生成问题，并评估回答的**相关性**与**忠实度**：

```powershell
.venv\Scripts\python.exe evaluation.py --doc-path ./docs --num_documents 5 --num_questions 3
```

参数说明：

- `--doc-path`：待评估文档目录（也可用环境变量 `EVAL_DOC_PATH`）
- `--num_documents` / `--skip_documents`：取前 N 个文档 / 跳过前 N 个
- `--num_questions` / `--skip_questions`：取前 N 个问题 / 跳过前 N 个
- `--process_last_questions`：改为取最后 N 个问题

输出为表格，逐题列出 Query、Response、Source、Relevancy、Faithfulness 及其评分。

## 测试

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

全部用例在离线模式下运行，不需要任何外部凭据或网络连接。覆盖范围与设计原则见 `tests/README.md`。

## 说明

- **数据质量**：输出质量取决于输入文档质量，仓库文档越规整效果越好
- **切分粒度**：`PARSER_CHUNK_SIZE` / `PARSER_CHUNK_OVERLAP` 可按需调整
- **成本控制**：可将 `EMBEDDING_MODEL` 换成 `text-embedding-3-small` 降低成本
