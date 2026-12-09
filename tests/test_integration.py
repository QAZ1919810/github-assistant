"""
端到端集成测试（offline 模式）。

不依赖任何外部凭据或网络，真实走完「解析 → 切分 → 向量化 → 落盘 → 检索」链路。
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import index as index_module
from index import ES_REQUIRED, build_index, has_local_index, load_index
from query import run_query_sync
from tests.test_utils import SAMPLE_MARKDOWN, SAMPLE_MARKDOWN_2, TempRepo


def _offline_env():
    env = {key: "" for key in ES_REQUIRED}
    env["OPENAI_API_KEY"] = ""
    return env


class TestOfflinePipeline(unittest.TestCase):
    """离线模式完整链路。"""

    def setUp(self):
        self.repo = TempRepo()
        self.repo.write("README.md", SAMPLE_MARKDOWN)
        self.repo.write("docs/arch.md", SAMPLE_MARKDOWN_2)

        self.storage = tempfile.mkdtemp(prefix="gh_assistant_storage_")
        self._patches = [
            patch.object(index_module, "STORAGE_DIR", Path(self.storage)),
            patch.dict(os.environ, _offline_env(), clear=False),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        self.repo.cleanup()
        shutil.rmtree(self.storage, ignore_errors=True)

    def test_build_index_returns_node_count(self):
        count = build_index(str(self.repo.root), "offline")
        self.assertGreater(count, 0)

    def test_build_index_persists_docstore(self):
        build_index(str(self.repo.root), "offline")
        self.assertTrue(has_local_index())
        self.assertTrue((Path(self.storage) / "docstore.json").exists())

    def test_load_index_and_retrieve(self):
        build_index(str(self.repo.root), "offline")
        vector_index = load_index("offline")

        nodes = vector_index.as_retriever(similarity_top_k=3).retrieve(
            "What does this project do?"
        )

        self.assertGreater(len(nodes), 0)
        self.assertIsNotNone(nodes[0].node.get_content())

    def test_retrieved_content_comes_from_indexed_files(self):
        build_index(str(self.repo.root), "offline")
        vector_index = load_index("offline")

        nodes = vector_index.as_retriever(similarity_top_k=5).retrieve("architecture")
        contents = " ".join(n.node.get_content() for n in nodes)

        self.assertIn("Architecture", contents)

    def test_empty_directory_indexes_zero(self):
        empty = TempRepo()
        try:
            self.assertEqual(build_index(str(empty.root), "offline"), 0)
        finally:
            empty.cleanup()

    def test_virtualenv_content_not_indexed(self):
        self.repo.write(".venv/lib/pkg/README.md", "TOKEN_FROM_VENV_SHOULD_NOT_APPEAR")
        build_index(str(self.repo.root), "offline")

        vector_index = load_index("offline")
        nodes = vector_index.as_retriever(similarity_top_k=10).retrieve("TOKEN")
        contents = " ".join(n.node.get_content() for n in nodes)

        self.assertNotIn("TOKEN_FROM_VENV_SHOULD_NOT_APPEAR", contents)

    def test_query_returns_retrieved_snippets(self):
        build_index(str(self.repo.root), "offline")
        answer = run_query_sync("这个项目是做什么的？")

        self.assertIsNotNone(answer)
        self.assertIn("离线模式", answer)
        self.assertIn("检索到", answer)

    def test_query_without_index_returns_none(self):
        self.assertIsNone(run_query_sync("any question"))


class TestLocalStoreTextFlag(unittest.TestCase):
    """回归测试：本地向量库必须开启 stores_text。"""

    def test_stores_text_enabled(self):
        from index import get_vector_store

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(index_module, "STORAGE_DIR", Path(tmp)):
                store = get_vector_store("offline")
        self.assertTrue(store.stores_text)


if __name__ == "__main__":
    unittest.main()
