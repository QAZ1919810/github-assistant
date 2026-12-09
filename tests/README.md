# 测试套件

覆盖 GitHub 克隆、文档切分、向量库工厂与端到端 RAG 链路。

## 运行

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

或用 unittest：

```powershell
.venv\Scripts\python.exe -m tests.run_tests
```

## 结构

```
tests/
├── __init__.py                       # 包标记
├── test_utils.py                     # 辅助工具：TempRepo / 配置工厂 / 样例文本
├── test_github_connector.py          # GitHubConnector：配置、URL、路径、过滤、克隆
├── test_elasticsearch_connector.py   # DocumentProcessor + ElasticsearchConnector
├── test_index.py                     # 运行模式判定、embedding 选择、向量库工厂
├── test_integration.py               # offline 模式端到端链路
├── run_tests.py                      # unittest 运行器
└── README.md
```

## 设计原则

1. **零外部依赖**：不连真实 Elasticsearch / OpenAI，网络调用全部 mock
2. **零凭据**：不需要 `OPENAI_API_KEY` 或 `ELASTIC_*` 即可跑全量测试
3. **真实文件系统**：用 `TempRepo` 在临时目录生成真实文件，避免 mock `open` 带来的失真
4. **集成测试走 offline**：用 `HashingEmbedding` 真实完成「解析 → 切分 → 向量化 → 落盘 → 检索」

## 覆盖范围

| 模块 | 覆盖点 |
|---|---|
| `GitHubConnector` | 配置注入与环境变量加载、URL 校验、仓库名提取、路径计算、文件类型过滤、目录跳过、编码回退读取、克隆成功/失败/目录已存在 |
| `DocumentProcessor` | Markdown 解析、多文件聚合、`.venv`/`.git`/`node_modules` 排除、空目录、不支持扩展名 |
| `ElasticsearchConnector` | 配置校验、连接建立、重试后失败、`get_store_info`、无连接时 `close` |
| `index.py` | 三档模式判定（full/local/offline）、embedding 选择、`has_local_index` |
| 端到端 | 索引构建、docstore 持久化、检索召回、`.venv` 内容不泄漏、query 输出 |

## 回归测试（防止历史缺陷复现）

| 用例 | 防护的历史缺陷 |
|---|---|
| `test_clone_repository_signature_not_overridden` | 同名方法 `clone_repository` 被覆盖，导致 `force_reclone` 关键字调用 TypeError |
| `test_default_base_path_is_tempdir` | `base_path` 硬编码 `/tmp`，Windows 下落到盘符根目录 |
| `test_skip_virtualenv_and_git` | 索引时误吞 `.venv` 中的数万文件 |
| `test_stores_text_enabled` | `SimpleVectorStore.stores_text` 未开启导致索引加载失败 |
| `test_load_index_and_retrieve` | 只持久化向量库、未写 docstore，导致检索恒为空 |

## 标记

```powershell
pytest -m unit            # 仅单元测试
pytest -m integration     # 仅集成测试
pytest -k github          # 按关键字筛选
```
