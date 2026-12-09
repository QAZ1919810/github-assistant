"""
索引构建入口与向量库工厂。

按 .env 自动判定运行模式（三档降级）：

    full     有 Elastic Cloud 凭据 + OpenAI Key  -> Elasticsearch 向量库 + OpenAI embedding
    local    只有 OpenAI Key                     -> 本地向量库 + OpenAI embedding
    offline  无任何凭据                          -> 本地向量库 + 确定性伪向量（仅验证链路）

用法：
    python index.py                      # clone 目标仓库并构建索引
    python index.py --reclone            # 强制重新 clone
    python index.py --repo-path <path>   # 直接索引本地目录，跳过 clone

作为模块使用：
    from index import get_vector_store, detect_mode
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv(".env")

PROJECT_ROOT = Path(__file__).resolve().parent
STORAGE_DIR = Path(os.getenv("STORAGE_DIR") or (PROJECT_ROOT / ".storage"))
LOCAL_STORE_FILE = STORAGE_DIR / "vector_store.json"

ES_REQUIRED = ("ELASTIC_CLOUD_ID", "ELASTIC_USER", "ELASTIC_PASSWORD", "ELASTIC_INDEX")


# --------------------------------------------------------------------------- 模式

def detect_mode() -> str:
    """根据环境变量判定运行模式。"""
    has_es = all(os.getenv(k) for k in ES_REQUIRED)
    has_openai = bool(os.getenv("OPENAI_API_KEY"))
    if has_es and has_openai:
        return "full"
    if has_openai:
        return "local"
    return "offline"


# --------------------------------------------------------------------------- 向量模型

def _build_hashing_embedding():
    """构造确定性伪向量模型，仅用于无凭据时跑通链路，不具备语义检索能力。"""
    from llama_index.core.embeddings import BaseEmbedding

    class HashingEmbedding(BaseEmbedding):
        dim: int = 384

        def _vec(self, text: str) -> List[float]:
            seed = hashlib.sha256(text.encode("utf-8")).digest()
            values: List[float] = []
            while len(values) < self.dim:
                for byte in seed:
                    values.append(byte / 127.5 - 1.0)
                seed = hashlib.sha256(seed).digest()
            return values[: self.dim]

        def _get_text_embedding(self, text: str) -> List[float]:
            return self._vec(text)

        def _get_query_embedding(self, query: str) -> List[float]:
            return self._vec(query)

        async def _aget_text_embedding(self, text: str) -> List[float]:
            return self._vec(text)

        async def _aget_query_embedding(self, query: str) -> List[float]:
            return self._vec(query)

    return HashingEmbedding()


def get_embed_model(mode: Optional[str] = None):
    """按模式返回并注册全局 embedding 模型。"""
    from llama_index.core import Settings

    mode = mode or detect_mode()
    if mode == "offline":
        model = _build_hashing_embedding()
    else:
        from llama_index.embeddings.openai import OpenAIEmbedding

        model = OpenAIEmbedding(
            model=os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
        )
    Settings.embed_model = model
    return model


# --------------------------------------------------------------------------- 向量库

def _build_es_store():
    """连接 Elastic Cloud，返回 Elasticsearch 向量库。"""
    from connectors.elasticsearch_connector import (
        ElasticsearchConfig,
        ElasticsearchConnector,
    )

    config = ElasticsearchConfig(
        cloud_id=os.getenv("ELASTIC_CLOUD_ID"),
        username=os.getenv("ELASTIC_USER"),
        password=os.getenv("ELASTIC_PASSWORD"),
        index_name=os.getenv("ELASTIC_INDEX"),
        # 教学场景下缩短重试，避免长时间卡住
        connection_retries=int(os.getenv("ELASTIC_CONNECTION_RETRIES", "3")),
        connection_retry_delay=int(os.getenv("ELASTIC_CONNECTION_RETRY_DELAY", "5")),
    )
    return ElasticsearchConnector(config).connect()


def _build_local_store():
    """返回本地向量库实例。

    注意两点（llama-index 0.14 行为）：
    1. SimpleVectorStore 的 stores_text 是只读 property，构造参数传了也会被忽略，必须构造后赋值
    2. VectorStoreIndex 要求 stores_text=True，否则抛
       "Cannot initialize from a vector store that does not store text"
    """
    from llama_index.core.vector_stores import SimpleVectorStore

    if LOCAL_STORE_FILE.exists():
        store = SimpleVectorStore.from_persist_path(str(LOCAL_STORE_FILE))
    else:
        store = SimpleVectorStore()

    store.stores_text = True
    return store


def get_vector_store(mode: Optional[str] = None):
    """按模式返回向量库实例。"""
    mode = mode or detect_mode()
    if mode == "full":
        return _build_es_store()
    return _build_local_store()


def has_local_index() -> bool:
    """本地索引是否已构建。"""
    return (STORAGE_DIR / "docstore.json").exists()


def load_index(mode: Optional[str] = None):
    """加载已构建的索引，返回 VectorStoreIndex。"""
    from llama_index.core import StorageContext, VectorStoreIndex, load_index_from_storage

    mode = mode or detect_mode()
    get_embed_model(mode)

    if mode == "full":
        return VectorStoreIndex.from_vector_store(_build_es_store())

    # persist 后 SimpleVectorStore 的 stores_text 会丢失，需显式恢复，
    # 否则 VectorStoreIndex 拒绝加载（Cannot initialize from a vector store that does not store text）
    storage_context = StorageContext.from_defaults(persist_dir=str(STORAGE_DIR))
    storage_context.vector_store.stores_text = True
    return load_index_from_storage(storage_context)


# --------------------------------------------------------------------------- 构建索引

def build_index(repo_path: str, mode: Optional[str] = None) -> int:
    """解析目录并写入向量库，返回写入的节点数量。"""
    from llama_index.core import StorageContext, VectorStoreIndex

    from connectors.elasticsearch_connector import DocumentProcessor

    mode = mode or detect_mode()
    print(f"[index] 运行模式: {mode}")
    print(f"[index] 索引目标: {repo_path}")

    get_embed_model(mode)
    vector_store = get_vector_store(mode)

    nodes = DocumentProcessor().parse_documents(repo_path, verbose=False)
    if not nodes:
        print("[index] 未找到可索引的文档（支持 .md 等格式），请检查目标目录。")
        return 0

    print(f"[index] 解析出 {len(nodes)} 个节点，开始生成向量并写入 ...")
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    # store_nodes_override=True 必须开启：
    # 当 vector_store.stores_text=True 时，VectorStoreIndex 默认不把节点写入 docstore，
    # 检索阶段拿到 node_id 后无法回取文本，结果恒为空。
    VectorStoreIndex(
        nodes,
        storage_context=storage_context,
        store_nodes_override=True,
        show_progress=True,
    )

    if mode == "full":
        print(f"[index] 已写入 Elasticsearch 索引 '{os.getenv('ELASTIC_INDEX')}'。")
    else:
        # 必须同时持久化 docstore，否则检索只能拿到节点 ID 而取不到文本
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        storage_context.persist(persist_dir=str(STORAGE_DIR))
        print(f"[index] 本地索引已保存: {STORAGE_DIR}")

    return len(nodes)


# --------------------------------------------------------------------------- 命令行入口

def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="构建 GitHub 仓库的向量索引")
    parser.add_argument("--repo-path", help="直接索引本地目录，跳过 clone 步骤")
    parser.add_argument("--reclone", action="store_true", help="强制重新 clone 目标仓库")
    args = parser.parse_args(argv)

    if args.repo_path:
        repo_path = args.repo_path
    else:
        from config import load_config
        from connectors import GitHubConnector

        config = load_config()
        connector = GitHubConnector(config.github)
        repo_path = connector.clone_repository(force_reclone=args.reclone)

    build_index(repo_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
