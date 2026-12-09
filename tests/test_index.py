"""
index.py 运行模式与向量库工厂测试。

覆盖：三档模式判定、embedding 选择、本地索引状态检测。
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import index as index_module
from index import (
    ES_REQUIRED,
    detect_mode,
    get_embed_model,
    get_vector_store,
    has_local_index,
)


def _env(**values):
    """构造环境变量补丁字典，缺失的 ES 变量显式置空。"""
    env = {key: "" for key in ES_REQUIRED}
    env["OPENAI_API_KEY"] = ""
    env.update(values)
    return env


class TestDetectMode(unittest.TestCase):
    """运行模式判定。"""

    def test_full_mode(self):
        env = _env(
            ELASTIC_CLOUD_ID="cid",
            ELASTIC_USER="u",
            ELASTIC_PASSWORD="p",
            ELASTIC_INDEX="idx",
            OPENAI_API_KEY="sk-test",
        )
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(detect_mode(), "full")

    def test_local_mode(self):
        with patch.dict(os.environ, _env(OPENAI_API_KEY="sk-test"), clear=False):
            self.assertEqual(detect_mode(), "local")

    def test_offline_mode(self):
        with patch.dict(os.environ, _env(), clear=False):
            self.assertEqual(detect_mode(), "offline")

    def test_missing_single_es_var_falls_back(self):
        """ES 变量缺任意一个即不应判为 full。"""
        env = _env(
            ELASTIC_CLOUD_ID="cid",
            ELASTIC_USER="u",
            ELASTIC_PASSWORD="p",
            ELASTIC_INDEX="",
            OPENAI_API_KEY="sk-test",
        )
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(detect_mode(), "local")


class TestEmbedModel(unittest.TestCase):
    """embedding 模型选择。"""

    def test_offline_returns_hashing_embedding(self):
        model = get_embed_model("offline")
        self.assertEqual(type(model).__name__, "HashingEmbedding")
        self.assertEqual(len(model.get_text_embedding("hello")), model.dim)

    def test_offline_embedding_is_deterministic(self):
        model = get_embed_model("offline")
        first = model.get_text_embedding("same text")
        second = model.get_text_embedding("same text")
        self.assertEqual(first, second)

    def test_offline_embedding_differs_by_text(self):
        model = get_embed_model("offline")
        self.assertNotEqual(
            model.get_text_embedding("alpha"),
            model.get_text_embedding("beta"),
        )


class TestVectorStoreFactory(unittest.TestCase):
    """向量库工厂。"""

    def test_offline_returns_simple_vector_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(index_module, "STORAGE_DIR", Path(tmp)):
                store = get_vector_store("offline")

        self.assertEqual(type(store).__name__, "SimpleVectorStore")
        self.assertTrue(store.stores_text)


class TestLocalIndexState(unittest.TestCase):
    """本地索引状态检测。"""

    def test_false_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(index_module, "STORAGE_DIR", Path(tmp)):
                self.assertFalse(has_local_index())

    def test_true_when_docstore_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "docstore.json").write_text("{}", encoding="utf-8")
            with patch.object(index_module, "STORAGE_DIR", Path(tmp)):
                self.assertTrue(has_local_index())


if __name__ == "__main__":
    unittest.main()
