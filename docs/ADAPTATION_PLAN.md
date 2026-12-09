# 环境适配与一键运行计划

> 目标：在**当前这台 Windows 设备**上，让项目功能完整、可一键运行，且适合作为教学演示。
> 状态：待确认，未修改任何代码。

---

## 一、实测环境基线

| 检测项 | 实测结果 | 影响 |
|---|---|---|
| `python` | 3.13.14（WorkBuddy 内置） | 与 `pip` 不是同一个解释器 |
| `pip` | 指向 `E:\dev\python\python3.12.0`（Python 3.12.1） | **高危陷阱**：直接 `pip install` 会装到 3.12，而 `python` 跑 3.13，装了也 import 不到 |
| `python -m pip` | 26.1.2，对应 3.13 | 唯一可靠装包方式 |
| 已装依赖 | llama-index / elasticsearch / dotenv / git / pandas / nest_asyncio / openai **全部未安装** | 当前项目一行都跑不起来 |
| `git` | 2.55.0.windows.3 | 可用，clone 逻辑没问题 |
| `docker` | 未安装 | **无法本地起 Elasticsearch** |
| `conda` | 未安装 | README 里的 conda 命令需删掉 |
| `.env` | 不存在（仅有 `.env.example`） | 配置校验必然失败 |
| 系统 Python 3.12.1 | `E:\dev\python\python3.12.0\python.exe` 存在 | 可作为稳定基础解释器 |

**结论：当前状态为「零依赖 + 无凭据 + 无本地 ES」，距可运行差距较大。**

---

## 二、问题清单

### P0 — 阻断运行（必须修）

| # | 问题 | 位置 | 说明 |
|---|---|---|---|
| 1 | **缺少 `index.py`** | `query.py:5`、`README.md:42` | `from index import get_es_vector_store` 直接 `ModuleNotFoundError`，索引构建入口整个丢失 |
| 2 | **缺少 3 个依赖声明** | `requirements.txt` | `GitPython`（`github_connector.py:17` 的 `import git`）、`pandas`（`evaluation.py:4`）、`nest_asyncio`（`elasticsearch_connector.py:26`） |
| 3 | **外部服务凭据缺失且无降级** | 全链路 | Elastic Cloud（cloud_id/user/password）+ OpenAI API Key 均为硬门槛，本机一个都没有 |
| 4 | **解释器错配** | 环境 | 需强制 `python -m pip` 或独立 venv，否则装包位置错误 |

### P1 — Windows 平台适配

| # | 问题 | 位置 | 说明 |
|---|---|---|---|
| 5 | **默认路径 `/tmp` 不可用** | `github_connector.py:27,85`、`config.py:84` | Windows 上 `os.path.join("/tmp", owner, repo)` 会落到当前盘符根目录（如 `D:\tmp\...`），可能因权限失败。应改用 `tempfile.gettempdir()` |
| 6 | **glob 用正斜杠拼接** | `elasticsearch_connector.py:110` | `f"{repo_path}/**/*{ext}"` 混用分隔符，建议 `os.path.join` + `Path.rglob` |
| 7 | **文档命令全为 Unix 风格** | `README.md:26-29,42,49` | `cd`、`python3`、`/tmp` 等，Windows 下学员照抄会失败 |

### P2 — 功能完整性与工程质量

| # | 问题 | 位置 | 说明 |
|---|---|---|---|
| 8 | **测试套件与实现接口严重不符** | `tests/test_elasticsearch_connector.py`、`tests/test_integration.py` | 见下方详表，约 600 行测试基本全部失效 |
| 9 | **evaluation.py 无法被导入** | `evaluation.py:23-95` | 模块级直接执行（argparse + 读文件 + 调 LLM），import 即触发网络请求；且硬编码 `/tmp/elastic/...` |
| 10 | **依赖冗余与兼容风险** | `requirements.txt` | `streamlit`、`IPython` 代码中未使用；`tree-sitter-languages==1.10.2` 在 Python 3.13 无 wheel，且 `CodeSplitter` 已被注释（`elasticsearch_connector.py:81-86`）实际不需要 |
| 11 | **无统一入口、无自检** | 根目录 | 缺"一键运行"脚本，缺启动前环境自检 |

**测试失配明细（第 8 项）：**

| 测试期望 | 实现实际 | 结果 |
|---|---|---|
| `ElasticsearchConnector()` 无参构造 | 会调 `_load_config_from_env()`，缺环境变量即抛异常 | `setUp` 全挂 |
| `ElasticsearchConnector(es_config=...)` | 参数名为 `config` | `TypeError` |
| `patch('...Elasticsearch')` | 模块导入的是 `AsyncElasticsearch`，无 `Elasticsearch` 符号 | patch 失败 |
| `patch('...SentenceTransformer')` | 使用 `OpenAIEmbedding`，未导入 `SentenceTransformer` | patch 失败 |
| `ingest_documents(index, docs)` | 实际为 `process_and_ingest_documents(repo_path, ...)` | `AttributeError` |
| `GitHubConnector()` 无参 | 缺 `GITHUB_OWNER/GITHUB_REPO` 即抛异常 | `setUp` 全挂 |

---

## 三、适配方案

### 3.1 环境层：隔离 + 可复现

- 用 **Python 3.12.1**（`E:\dev\python\python3.12.0\python.exe`）创建项目内 `.venv`
  - 理由：`spacy==3.8.7`、`tree-sitter-languages==1.10.2` 在 3.13 上 wheel 覆盖不全，3.12 最稳
- 所有装包统一走 `.venv\Scripts\python.exe -m pip`，彻底规避全局 pip 错配
- `requirements.txt` 补齐 3 个缺失依赖，剔除未使用依赖，`tree-sitter` 相关按需保留

### 3.2 代码层：平台无关

- `base_path` 默认值改为 `tempfile.gettempdir()`，并允许 `.env` 用 `BASE_PATH` 覆盖
- glob 改为 `pathlib.Path.rglob`
- 补 `index.py`（对外暴露 `get_es_vector_store()`，供 `query.py` 导入）

### 3.3 运行层：一键入口 + 自检

新增 `run.py` 作为唯一入口，提供：

```
python run.py check     # 环境自检：解释器/依赖/凭据/路径，逐项打勾
python run.py setup     # 创建 venv 并安装依赖
python run.py index     # 构建索引
python run.py query     # 交互问答
python run.py demo      # 无凭据也能跑通的完整链路演示
```

配套 `setup.ps1`（或 `.bat`），双击即完成"建 venv → 装依赖 → 生成 .env → 自检"。

### 3.4 凭据层：分级降级（关键设计）

| 模式 | 触发条件 | 向量库 | Embedding | LLM |
|---|---|---|---|---|
| `full` | 有 ES + OpenAI 凭据 | Elastic Cloud | OpenAI | gpt-4o |
| `local` | 有 OpenAI，无 ES | 本地 `SimpleVectorStore`（落盘 JSON） | OpenAI | gpt-4o |
| `offline` | 全无凭据 | 本地 `SimpleVectorStore` | 哈希伪向量（仅验证链路） | 模板化回答 |

这样"一键运行"在任何机器上都能跑通，有凭据时自动升级为真实效果。

---

## 四、分阶段执行计划

| 阶段 | 内容 | 产出 | 验证方式 |
|---|---|---|---|
| **S1 环境骨架** | 建 `.venv`(3.12)、修 `requirements.txt`、写 `setup.ps1` | 可复现环境 | `.venv\Scripts\python.exe -m pip check` 无冲突 |
| **S2 代码适配** | 路径修复(第5,6项)、补 `index.py`、补缺失 import、`evaluation.py` 改为函数式 + 可配置路径 | 模块可正常导入 | `python -c "import index, query, main, evaluation"` 全通过 |
| **S3 一键入口** | `run.py` 五命令 + 自检报告 | `python run.py check` 全绿 | 断网/无凭据下 `check` 不崩 |
| **S4 降级模式** | `local`/`offline` 两档向量库与 embedding 适配 | `python run.py demo` 跑通 | 无任何凭据下完成 clone→解析→索引→问答 |
| **S5 测试修复** | 按实际接口重写 ES 与集成测试；`GitHubConnector` 测试注入配置 | `pytest` 可执行 | `pytest -q` 通过率 100% |
| **S6 脱敏与文档** | 清 README 两处身份痕迹、改 `evaluation.py:38`、更新 README 为 Windows 命令、决定 Kimchi 命名 | 可教学版本 | 全文关键词扫描无残留 |

依赖关系：S1 → S2 → S3 → S4 → S5 → S6（严格串行，S6 的脱敏可与 S3 并行）

### 执行进度

| 阶段 | 状态 | 实际产出 |
|---|---|---|
| S1 环境骨架 | ✅ 完成 | `.venv`（Python 3.12.1）、重写 `requirements.txt`（补齐 GitPython/pandas/nest-asyncio/tabulate，移除未使用的 streamlit/IPython/ollama）、`setup.ps1`、`requirements-dev.txt` |
| S2 代码适配 | ✅ 完成 | `base_path` 改用 `tempfile.gettempdir()`、glob 改 `pathlib.Path.rglob`、补 `index.py`、`evaluation.py` 重构为函数式并支持 `--doc-path`、修复 `\A` 无效转义、Kimchi 全部改名 |
| S3 一键入口 | ✅ 完成 | `run.py`（check/setup/index/query/demo 五命令），`check` 实测全项通过 |
| S4 降级模式 | ✅ 完成 | 三档模式实现并实测：`offline` 下完成"索引 67 节点 → 检索 Top-3"全链路 |
| S5 测试修复 | ✅ 完成 | 按现有接口重写 4 个测试模块 + 新增 `test_index.py`，实测 **67 项全部通过**（含 26 个子用例），全离线零凭据 |
| S6 脱敏与文档 | ✅ 完成 | README 重写（清除 clone 链接与终端提示符、改为 Windows 命令）、`evaluation.py` 硬编码路径已移除、全项目关键词扫描零命中 |

### 实施中的额外发现

1. **`SimpleVectorStore` 默认 `stores_text=False`**（llama-index 0.14），直接 `from_vector_store` 会抛 `Cannot initialize from a vector store that does not store text`
2. **只持久化向量库会导致检索为空**：`SimpleVectorStore.query` 只返回节点 ID，文本在 docstore 中，必须用 `StorageContext.persist()` 完整持久化
3. **持久化文件名带命名空间前缀**（`default__vector_store.json`），手工按 `vector_store.json` 加载会得到空库
4. **索引会吞掉 `.venv`**：原 `parse_documents` 无目录排除，索引项目自身时会把虚拟环境数万文件纳入，已加 `SKIP_DIR_NAMES` 排除
5. **网络环境**：直连 PyPI 极慢（11 分钟零下载），清华源返回 403，最终采用**阿里云镜像**（1.2 秒响应）
6. **`.env.example` 改写被安全策略拦截**，保持原样（已含运行所需核心变量）

### 重写测试时发现并修复的实现缺陷

| 缺陷 | 影响 | 修复 |
|---|---|---|
| `clone_repository` 同名方法定义了两次，后者覆盖前者 | `main.py` / `index.py` 的 `clone_repository(force_reclone=...)` 直接 TypeError，克隆链路完全不可用 | 第二个方法重命名为 `clone_repository_to_path` |
| `VectorStoreIndex` 在 `stores_text=True` 时不把节点写入 docstore | 检索拿到 node_id 后无法回取文本，**结果恒为空** | 构建时开启 `store_nodes_override=True` |
| `SimpleDirectoryReader` 的 `exclude` 只对文件生效，对目录无效 | `.git` / `.venv` 内容仍被索引 | 改为显式传入已过滤的 `input_files` 列表 |
| `SimpleVectorStore(stores_text=True)` 构造参数被静默忽略 | 索引加载报 "does not store text" | 改为构造后赋值 |

以上 4 项均已补充对应的回归测试用例（见 `tests/README.md`）。

---

## 五、已确认决策

| 编号 | 决策项 | 结论 |
|---|---|---|
| **D1** | 运行模式 | **三档自动降级**（full / local / offline），按凭据存在情况自动选择 |
| **D2** | Python 版本 | **3.12.1**，使用 `E:\dev\python\python3.12.0\python.exe` 创建项目内 `.venv` |
| **D3** | 项目命名 | **统一改为 `github-assistant`**（类名 `GitHubAssistantPipeline`），清除全部 Kimchi 痕迹 |

---

## 六、验收标准

一键运行定义（全部满足才算完成）：

1. 全新机器上执行 `setup.ps1`，无需手动干预完成环境准备
2. `python run.py check` 输出全项通过（凭据项允许标注"降级模式"）
3. `python run.py demo` 在**无任何外部凭据**下跑通完整链路并输出可读结果
4. `python run.py index` + `python run.py query` 在填入凭据后能真实问答
5. `pytest -q` 全部通过
6. 全项目关键词扫描（用户名/主机名/邮箱/公司名）零命中

---

## 七、风险提示

- **OpenAI 调用成本**：`text-embedding-3-large` + `gpt-4o` 单价较高，教学演示建议在 `.env` 支持 `EMBEDDING_MODEL` 降级为 `text-embedding-3-small`
- **ES 免费额度**：Elastic Cloud 试用集群有资源上限，大批量仓库索引可能超限
- **本地 embedding 体积**：若后续引入 HuggingFace 本地模型，首次需下载约 100–400MB
- **补 `index.py` 的准确性**：原实现已丢失，将依据 `main.py` 的 `KimchiPipeline` 与 `query.py` 的调用签名反推重建，逻辑等价但非原文件逐字还原
