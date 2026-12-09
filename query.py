"""
交互式问答入口。

按 .env 自动选择运行模式（与 index.py 保持一致）：
    full / local -> OpenAI LLM
    offline      -> MockLLM（仅验证链路，回答不具备实际意义）

用法：
    python query.py                    # 交互式提问
    python query.py "你的问题"          # 单次提问
"""

from __future__ import annotations

import os
import sys
from typing import Optional

import httpx
from llama_index.core import QueryBundle

from index import detect_mode, get_embed_model, has_local_index, load_index


def build_llm(mode: str):
    """按模式返回 LLM 实例。"""
    if mode == "offline":
        from llama_index.core.llms.mock import MockLLM

        return MockLLM(max_tokens=256)

    from llama_index.llms.openai import OpenAI

    return OpenAI(model=os.getenv("LLM_MODEL", "gpt-4o"))


def _offline_answer(index, question: str, top_k: int = 3) -> str:
    """离线模式：不走 LLM，直接展示检索结果，用于验证链路是否打通。"""
    retriever = index.as_retriever(similarity_top_k=top_k)
    nodes = retriever.retrieve(question)

    if not nodes:
        return "未检索到相关内容。请确认索引已构建（python run.py index）。"

    lines = [
        f"[离线模式] 检索到 {len(nodes)} 个相关片段（未调用 LLM，故无生成式回答）：",
        "",
    ]
    for i, item in enumerate(nodes, 1):
        snippet = " ".join(item.node.get_content().split())[:180]
        lines.append(f"{i}. 相似度 {item.score:.4f} — {snippet}...")
    return "\n".join(lines)


def run_query_sync(question: Optional[str] = None) -> Optional[str]:
    """执行一次问答，返回回答文本。"""
    mode = detect_mode()
    print(f"[query] 运行模式: {mode}")

    if mode != "full" and not has_local_index():
        print("[query] 本地索引不存在，请先运行: python run.py index")
        return None

    embed_model = get_embed_model(mode)
    index = load_index(mode)

    if question is None:
        question = input("Please enter your query: ")

    # 离线模式没有可用 LLM，直接返回检索结果
    if mode == "offline":
        try:
            return _offline_answer(index, question)
        except Exception as e:
            print(f"An error occurred while running the query: {e}")
            return None

    llm = build_llm(mode)

    try:
        query_engine = index.as_query_engine(
            llm=llm,
            similarity_top_k=3,
            streaming=False,
            response_mode="tree_summarize",
        )

        bundle = QueryBundle(
            query_str=question,
            embedding=embed_model.get_query_embedding(question),
        )

        result = query_engine.query(bundle)
        return result.response
    except Exception as e:
        print(f"An error occurred while running the query: {e}")
        return None
    finally:
        if hasattr(llm, "client") and isinstance(llm.client, httpx.Client):
            llm.client.close()
        if hasattr(embed_model, "client") and isinstance(embed_model.client, httpx.Client):
            embed_model.client.close()
        store = getattr(index, "vector_store", None)
        if store is not None and hasattr(store, "close"):
            store.close()
            print("Elasticsearch connection closed.")


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    question = " ".join(argv) if argv else None

    try:
        result = run_query_sync(question)
        if result is not None:
            print(result)
        return 0 if result is not None else 1
    except KeyboardInterrupt:
        print("\n已取消。")
        return 130
    except Exception as e:
        print(f"An error occurred: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
