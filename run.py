"""
统一入口。

命令：
    python run.py check    环境自检：解释器 / 依赖 / 凭据 / 运行模式
    python run.py setup    调用 setup.ps1 完成环境准备
    python run.py index    构建索引
    python run.py query    交互式问答
    python run.py demo     无凭据也可跑通的完整链路演示
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 依赖名 -> 导入名，用于自检
REQUIRED_IMPORTS = [
    ("llama_index.core", "llama-index"),
    ("llama_index.vector_stores.elasticsearch", "llama-index-vector-stores-elasticsearch"),
    ("llama_index.embeddings.openai", "llama-index-embeddings-openai"),
    ("llama_index.llms.openai", "llama-index-llms-openai"),
    ("elasticsearch", "elasticsearch"),
    ("dotenv", "python-dotenv"),
    ("git", "GitPython"),
    ("pandas", "pandas"),
    ("nest_asyncio", "nest-asyncio"),
    ("tabulate", "tabulate"),
]

MODE_DESC = {
    "full": "Elasticsearch 向量库 + OpenAI（完整模式）",
    "local": "本地向量库 + OpenAI（降级模式）",
    "offline": "本地向量库 + 伪向量（离线演示模式）",
}


def _ok(msg: str) -> None:
    print(f"  [OK]   {msg}")


def _warn(msg: str) -> None:
    print(f"  [WARN] {msg}")


def _fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


# --------------------------------------------------------------------------- 自检

def cmd_check() -> int:
    from index import ES_REQUIRED, STORAGE_DIR, detect_mode, has_local_index

    failed = 0
    print("=== 环境自检 ===")
    print()

    # 1. 解释器
    print("[1] Python 解释器")
    version = sys.version_info
    print(f"      版本: {sys.version.split()[0]}")
    print(f"      路径: {sys.executable}")
    if version < (3, 10):
        _fail("需要 Python 3.10 及以上")
        failed += 1
    else:
        _ok("版本符合要求")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    if in_venv:
        _ok("运行于虚拟环境内")
    else:
        _warn("未运行于虚拟环境，建议使用 .venv\\Scripts\\python.exe")
    print()

    # 2. 依赖
    print("[2] 依赖包")
    for module, package in REQUIRED_IMPORTS:
        try:
            __import__(module)
            _ok(package)
        except Exception as e:
            _fail(f"{package} ({type(e).__name__})")
            failed += 1
    print()

    # 3. 配置文件
    print("[3] 配置文件")
    env_file = ROOT / ".env"
    if env_file.exists():
        _ok(".env 存在")
    else:
        _warn(".env 不存在（可从 .env.example 复制）")
    print()

    # 4. 运行模式
    print("[4] 运行模式")
    mode = detect_mode()
    _ok(f"{mode} — {MODE_DESC[mode]}")
    missing_es = [k for k in ES_REQUIRED if not os.getenv(k)]
    if mode != "full":
        _warn(f"未启用 Elasticsearch，缺少: {', '.join(missing_es)}")
    if mode == "offline":
        _warn("未配置 OPENAI_API_KEY，问答将使用 MockLLM")
    print()

    # 5. 本地索引
    print("[5] 本地索引")
    if has_local_index():
        _ok(f"已存在: {STORAGE_DIR}")
    else:
        _warn("尚未构建，运行 python run.py index 或 demo")
    print()

    print("=== 自检完成 ===")
    if failed:
        print(f"存在 {failed} 项失败，请先修复。")
        return 1
    print("全部关键项通过。")
    return 0


# --------------------------------------------------------------------------- 环境准备

def cmd_setup() -> int:
    script = ROOT / "setup.ps1"
    if not script.exists():
        _fail("未找到 setup.ps1")
        return 1
    return subprocess.run(
        ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        cwd=str(ROOT),
    ).returncode


# --------------------------------------------------------------------------- 构建索引

def cmd_index(extra: list) -> int:
    import index

    return index.main(extra)


# --------------------------------------------------------------------------- 问答

def cmd_query(extra: list) -> int:
    import query

    return query.main(extra)


# --------------------------------------------------------------------------- 演示

def cmd_demo() -> int:
    from index import PROJECT_ROOT, build_index, detect_mode
    from query import run_query_sync

    mode = detect_mode()
    print("=== 演示模式 ===")
    print(f"运行模式: {mode} — {MODE_DESC[mode]}")
    print("演示内容: 索引本项目自身，然后提出一个问题")
    print()

    count = build_index(str(PROJECT_ROOT), mode)
    if count == 0:
        _fail("未索引到任何文档，演示中止")
        return 1

    print()
    print("=== 开始问答 ===")
    answer = run_query_sync("这个项目的主要功能是什么？")
    if answer is None:
        _fail("问答失败")
        return 1

    print()
    print("=== 回答 ===")
    print(answer)
    print()
    if mode == "offline":
        print("提示: 当前为离线模式，上面展示的是检索到的片段，未调用 LLM 生成回答。")
        print("      配置 OPENAI_API_KEY 后重新运行可得到真实回答。")
    return 0


# --------------------------------------------------------------------------- 入口

def main(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0

    command, extra = argv[0], argv[1:]

    handlers = {
        "check": lambda: cmd_check(),
        "setup": lambda: cmd_setup(),
        "index": lambda: cmd_index(extra),
        "query": lambda: cmd_query(extra),
        "demo": lambda: cmd_demo(),
    }

    handler = handlers.get(command)
    if handler is None:
        _fail(f"未知命令: {command}")
        print(__doc__)
        return 1

    return handler()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
