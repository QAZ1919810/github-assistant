"""
ElasticsearchConnector 与 DocumentProcessor 测试。

覆盖：配置加载、连接建立与重试、文档解析与目录排除。
外部服务全部通过 mock 隔离，不产生真实网络请求。
"""

import os
import unittest
from unittest.mock import MagicMock, patch

import elastic_transport

from connectors.elasticsearch_connector import (
    DocumentProcessor,
    ElasticsearchConfig,
    ElasticsearchConnector,
    ElasticsearchConnectorError,
    ParserConfig,
)
from tests.test_utils import SAMPLE_MARKDOWN, SAMPLE_MARKDOWN_2, TempRepo, make_es_config


class TestElasticsearchConfig(unittest.TestCase):
    """配置对象与加载逻辑。"""

    def test_defaults(self):
        config = make_es_config()
        self.assertEqual(config.batch_size, 100)
        self.assertEqual(config.request_timeout, 120)
        self.assertEqual(config.connection_retries, 20)

    def test_load_from_env_success(self):
        env = {
            "ELASTIC_CLOUD_ID": "cloud-id",
            "ELASTIC_USER": "user",
            "ELASTIC_PASSWORD": "pass",
            "ELASTIC_INDEX": "idx",
        }
        connector = ElasticsearchConnector.__new__(ElasticsearchConnector)
        with patch.dict(os.environ, env, clear=False):
            config = connector._load_config_from_env()

        self.assertEqual(config.cloud_id, "cloud-id")
        self.assertEqual(config.index_name, "idx")

    def test_load_from_env_missing_raises(self):
        connector = ElasticsearchConnector.__new__(ElasticsearchConnector)
        env = {
            "ELASTIC_CLOUD_ID": "",
            "ELASTIC_USER": "",
            "ELASTIC_PASSWORD": "",
            "ELASTIC_INDEX": "",
        }
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ElasticsearchConnectorError):
                connector._load_config_from_env()

    def test_parser_config_defaults(self):
        config = ParserConfig()
        self.assertEqual(config.chunk_size, 750)
        self.assertEqual(config.chunk_overlap, 50)


class TestElasticsearchConnectorInit(unittest.TestCase):
    """连接器初始化与元信息。"""

    def test_init_with_config(self):
        config = make_es_config(index_name="my-index")
        connector = ElasticsearchConnector(config)

        self.assertEqual(connector.config.index_name, "my-index")
        self.assertEqual(connector.embedding_model, "text-embedding-3-large")
        self.assertIsNone(connector.vector_store)

    def test_init_custom_embedding_model(self):
        connector = ElasticsearchConnector(make_es_config(), embedding_model="text-embedding-3-small")
        self.assertEqual(connector.embedding_model, "text-embedding-3-small")

    def test_get_store_info(self):
        connector = ElasticsearchConnector(make_es_config(index_name="idx"))
        info = connector.get_store_info()

        self.assertEqual(info["index_name"], "idx")
        self.assertEqual(info["embedding_model"], "text-embedding-3-large")
        self.assertFalse(info["connected"])

    def test_close_without_store(self):
        """未建立连接时 close 不应抛异常。"""
        connector = ElasticsearchConnector(make_es_config())
        connector.close()


class TestElasticsearchConnect(unittest.TestCase):
    """连接建立与重试。"""

    @patch("connectors.elasticsearch_connector.ElasticsearchStore")
    @patch("connectors.elasticsearch_connector.AsyncElasticsearch")
    def test_connect_success(self, mock_es, mock_store):
        mock_store.return_value = MagicMock()
        connector = ElasticsearchConnector(make_es_config())

        store = connector.connect()

        self.assertIsNotNone(store)
        self.assertIsNotNone(connector.vector_store)
        mock_es.assert_called_once()
        mock_store.assert_called_once()

    @patch("connectors.elasticsearch_connector.ElasticsearchStore")
    @patch("connectors.elasticsearch_connector.AsyncElasticsearch")
    def test_connect_retries_then_fails(self, mock_es, mock_store):
        mock_store.side_effect = elastic_transport.ConnectionTimeout("timeout")
        config = make_es_config(connection_retries=2, connection_retry_delay=0)
        connector = ElasticsearchConnector(config)

        with self.assertRaises(ElasticsearchConnectorError):
            connector.connect()

        self.assertEqual(mock_store.call_count, 2)


class TestDocumentProcessor(unittest.TestCase):
    """文档解析与目录排除。"""

    def setUp(self):
        self.processor = DocumentProcessor()
        self.repo = TempRepo()

    def tearDown(self):
        self.repo.cleanup()

    def test_parse_markdown(self):
        self.repo.write("README.md", SAMPLE_MARKDOWN)
        nodes = self.processor.parse_documents(str(self.repo.root), verbose=False)

        self.assertGreater(len(nodes), 0)
        self.assertTrue(any("Sample Project" in n.get_content() for n in nodes))

    def test_parse_multiple_files(self):
        self.repo.write("README.md", SAMPLE_MARKDOWN)
        self.repo.write("docs/arch.md", SAMPLE_MARKDOWN_2)
        nodes = self.processor.parse_documents(str(self.repo.root), verbose=False)

        contents = " ".join(n.get_content() for n in nodes)
        self.assertIn("Sample Project", contents)
        self.assertIn("Architecture", contents)

    def test_skip_virtualenv_and_git(self):
        """回归测试：索引时不应吞掉 .venv / .git / node_modules 中的文件。"""
        self.repo.write("README.md", SAMPLE_MARKDOWN)
        self.repo.write(".venv/lib/pkg/README.md", "should be excluded")
        self.repo.write(".git/COMMIT_EDITMSG.md", "should be excluded")
        self.repo.write("node_modules/dep/README.md", "should be excluded")

        nodes = self.processor.parse_documents(str(self.repo.root), verbose=False)
        contents = " ".join(n.get_content() for n in nodes)

        self.assertIn("Sample Project", contents)
        self.assertNotIn("should be excluded", contents)

    def test_collect_excluded_dirs(self):
        self.repo.mkdir(".venv")
        self.repo.mkdir("node_modules")
        self.repo.mkdir("src")

        excluded = self.processor._collect_excluded_dirs(str(self.repo.root))
        names = {os.path.basename(p) for p in excluded}

        self.assertIn(".venv", names)
        self.assertIn("node_modules", names)
        self.assertNotIn("src", names)

    def test_parse_empty_directory(self):
        self.assertEqual(self.processor.parse_documents(str(self.repo.root), verbose=False), [])

    def test_parse_ignores_unsupported_extensions(self):
        self.repo.write("script.py", "print('hi')")
        self.repo.write("data.bin", "binary-ish")
        nodes = self.processor.parse_documents(str(self.repo.root), verbose=False)
        self.assertEqual(nodes, [])


class TestIngestFlow(unittest.TestCase):
    """入库流程（mock 掉真实连接与向量写入）。"""

    def setUp(self):
        self.repo = TempRepo()
        self.connector = ElasticsearchConnector(make_es_config())

    def tearDown(self):
        self.repo.cleanup()

    def test_ingest_without_documents_returns_early(self):
        with patch.object(DocumentProcessor, "parse_documents", return_value=[]):
            with patch.object(ElasticsearchConnector, "connect") as mock_connect:
                self.connector.process_and_ingest_documents(str(self.repo.root), verbose=False)

        mock_connect.assert_called_once()

    def test_ingest_raises_on_pipeline_error(self):
        fake_node = MagicMock()
        with patch.object(DocumentProcessor, "parse_documents", return_value=[fake_node]):
            with patch.object(ElasticsearchConnector, "connect", return_value=MagicMock()):
                with patch(
                    "connectors.elasticsearch_connector.IngestionPipeline"
                ) as mock_pipeline:
                    mock_pipeline.return_value.run.side_effect = RuntimeError("boom")
                    with self.assertRaises(ElasticsearchConnectorError):
                        self.connector.process_and_ingest_documents(
                            str(self.repo.root), verbose=False
                        )


if __name__ == "__main__":
    unittest.main()
