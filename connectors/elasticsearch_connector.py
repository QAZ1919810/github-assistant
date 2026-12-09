"""
Elasticsearch 连接器 —— 负责文档解析、向量生成与 ES 操作。

本模块提供以下能力：
- 使用多种解析器切分文档（Markdown、代码、JSON 等）
- 通过 OpenAI 生成向量
- 将文档写入 Elasticsearch，支持向量检索
"""

import os
import time
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any
from dataclasses import dataclass

from llama_index.core.node_parser import (
    CodeSplitter, MarkdownNodeParser, JSONNodeParser, 
    SentenceSplitter, TokenTextSplitter
)
from llama_index.core import Document, Settings, SimpleDirectoryReader
from llama_index.vector_stores.elasticsearch import ElasticsearchStore
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.core.ingestion import IngestionPipeline
from elasticsearch import AsyncElasticsearch
import elastic_transport
import nest_asyncio
from dotenv import load_dotenv


@dataclass
class ElasticsearchConfig:
    """Elasticsearch 操作的配置。"""
    
    cloud_id: str
    username: str
    password: str
    index_name: str
    batch_size: int = 100
    request_timeout: int = 120
    max_retries: int = 5
    connection_retries: int = 20
    connection_retry_delay: int = 15


@dataclass
class ParserConfig:
    """文档解析器的配置。"""
    
    chunk_size: int = 750
    chunk_overlap: int = 50
    max_chars: int = 1500


class ElasticsearchConnectorError(Exception):
    """Elasticsearch 连接器操作异常。"""
    pass


class DocumentProcessor:
    """负责文档解析与处理。"""

    # 索引时需跳过的目录，避免把虚拟环境、依赖缓存等一并纳入
    SKIP_DIR_NAMES = {
        ".venv", "venv", "env", ".git", "node_modules", "__pycache__",
        ".pytest_cache", ".mypy_cache", ".storage", "dist", "build", "target",
    }
    
    def __init__(self, parser_config: Optional[ParserConfig] = None):
        """
        初始化文档处理器。

        参数：
            parser_config: 解析器配置，为 None 时使用默认值。
        """
        self.config = parser_config or ParserConfig()
        self.parsers_and_extensions = self._setup_parsers()
    
    def _setup_parsers(self) -> List[Tuple[Any, List[str]]]:
        """配置各解析器及其对应的文件扩展名。"""
        return [
            (SentenceSplitter(
                chunk_size=self.config.chunk_size, 
                chunk_overlap=self.config.chunk_overlap
            ), [".md"]),
            (MarkdownNodeParser(), [".md"]),
            # 按需启用以下解析器：
            # (CodeSplitter(language='python', max_chars=self.config.max_chars), [".py", ".ipynb"]),
            # (CodeSplitter(language='typescript', max_chars=self.config.max_chars), [".ts"]),
            # (CodeSplitter(language='go', max_chars=self.config.max_chars), [".go"]),
            # (CodeSplitter(language='javascript', max_chars=self.config.max_chars), [".js"]),
            # (CodeSplitter(language='bash', max_chars=self.config.max_chars), [".bash", ".sh"]),
            # (CodeSplitter(language='yaml', max_chars=self.config.max_chars), [".yaml", ".yml"]),
            # (JSONNodeParser(), [".json"]),
        ]
    
    def _collect_excluded_dirs(self, root: str) -> List[str]:
        """收集需要跳过的子目录绝对路径。"""
        excluded: List[str] = []
        for dirpath, dirnames, _ in os.walk(root):
            for name in list(dirnames):
                if name in self.SKIP_DIR_NAMES:
                    excluded.append(os.path.normcase(os.path.join(dirpath, name)))
                    dirnames.remove(name)
        return excluded

    def parse_documents(self, repo_path: str, verbose: bool = True) -> List[Any]:
        """
        解析指定仓库路径下的文档。

        参数：
            repo_path: 包含文档的仓库路径。
            verbose: 是否打印详细的处理信息。

        返回：
            解析后的节点列表。
        """
        nodes = []
        file_summary = []
        excluded_dirs = self._collect_excluded_dirs(repo_path)

        if verbose:
            self._print_parser_configurations()
        
        for parser, extensions in self.parsers_and_extensions:
            matching_files = []
            for ext in extensions:
                # 使用 pathlib 递归匹配，避免 Windows 下正/反斜杠混用导致匹配失败
                for path in Path(repo_path).rglob(f"*{ext}"):
                    if any(
                        os.path.normcase(str(path)).startswith(d) for d in excluded_dirs
                    ):
                        continue
                    matching_files.append(str(path))
            
            if len(matching_files) > 0:
                file_summary.append(
                    f"Found {len(matching_files)} {', '.join(extensions)} files in the repository."
                )
                
                # 显式传入已过滤的文件列表：SimpleDirectoryReader 的 exclude 仅对文件生效，
                # 对目录无效，若让其自行递归会重新纳入 .venv/.git 等目录
                loader = SimpleDirectoryReader(input_files=matching_files)
                docs = loader.load_data()
                parsed_nodes = parser.get_nodes_from_documents(docs)
                
                if verbose:
                    parser_name = type(parser).__name__
                    self._print_individual_chunk_sizes(
                        parsed_nodes, f"{parser_name} ({', '.join(extensions)})"
                    )
                    self._print_chunk_size_summary(
                        parsed_nodes, f"{parser_name} ({', '.join(extensions)})", parser
                    )
                    self._print_docs_and_nodes(docs, parsed_nodes)
                
                nodes.extend(parsed_nodes)
            else:
                file_summary.append(f"No {', '.join(extensions)} files found in the repository.")
        
        if verbose:
            self._collect_and_print_file_summary(file_summary)
            if nodes:
                self._print_chunk_size_summary(nodes, "All Parsers Combined")
        
        return nodes
    
    def _print_docs_and_nodes(self, docs: List[Document], nodes: List[Any]) -> None:
        """打印文档与节点的信息。"""
        print("\n=== Documents ===\n")
        for doc in docs:
            print(f"Document ID: {doc.doc_id}")
            print(f"Document file name: {doc.metadata.get('file_name', 'N/A')}")
            print(f"Document Content:\n{doc.text}\n\n---\n")

        print("\n=== Nodes ===\n")
        for node in nodes:
            print(f"Node ID: {node.id_}")
            print(f"Node metadata: {node.metadata}")
            print(f"Node Content Length: {len(node.text)} characters")
            print(f"Node Content:\n{node.text}\n\n---\n")
    
    def _print_chunk_size_summary(self, nodes: List[Any], parser_type: str, parser: Any = None) -> None:
        """打印指定解析器产出节点的分块大小统计。"""
        if not nodes:
            print(f"No nodes created by {parser_type}")
            return
        
        chunk_sizes = [len(node.text) for node in nodes]
        print(f"\n=== Chunk Size Summary for {parser_type} ===")
        print(f"Total nodes: {len(nodes)}")
        print(f"Average chunk size: {sum(chunk_sizes) / len(chunk_sizes):.2f} characters")
        print(f"Min chunk size: {min(chunk_sizes)} characters")
        print(f"Max chunk size: {max(chunk_sizes)} characters")
        
        if parser:
            max_chars = getattr(parser, 'max_chars', None)
            chunk_overlap = getattr(parser, 'chunk_overlap', None)
            
            if max_chars:
                print(f"Parser max_chars setting: {max_chars}")
            if chunk_overlap:
                print(f"Parser chunk_overlap: {chunk_overlap}")
            
            if max_chars:
                max_chunk_size = max(chunk_sizes)
                avg_chunk_size = sum(chunk_sizes) / len(chunk_sizes)
                
                print(f"Context Window Analysis:")
                print(f"  - Max chunk utilization: {max_chunk_size}/{max_chars} ({(max_chunk_size/max_chars)*100:.1f}%)")
                print(f"  - Avg chunk utilization: {avg_chunk_size:.0f}/{max_chars} ({(avg_chunk_size/max_chars)*100:.1f}%)")

                if max_chunk_size > max_chars:
                    print(f"  ⚠️  WARNING: Some chunks exceed max_chars limit!")
                elif max_chunk_size < max_chars * 0.5:
                    print(f"  ℹ️  INFO: Chunks are using less than 50% of available context window")
            else:
                print(f"Parser type: {type(parser).__name__} (no explicit max_chars limit)")
        
        print(f"Chunk sizes: {chunk_sizes}")
        print("---\n")
    
    def _collect_and_print_file_summary(self, file_summary: List[str]) -> None:
        """打印文件统计信息。"""
        print("\n=== File Summary ===\n")
        for summary in file_summary:
            print(summary)
    
    def _print_parser_configurations(self) -> None:
        """打印所有解析器的配置详情。"""
        print("\n=== Parser Configurations ===")
        for parser, extensions in self.parsers_and_extensions:
            parser_name = type(parser).__name__
            print(f"\n{parser_name} for {', '.join(extensions)}:")
            
            for attr in ['max_chars', 'chunk_overlap', 'language', 'chunk_size', 'chunk_overlap_ratio', 'max_chunk_size']:
                if hasattr(parser, attr):
                    print(f"  - {attr}: {getattr(parser, attr)}")
        print("=" * 40 + "\n")
    
    def _print_individual_chunk_sizes(self, nodes: List[Any], parser_name: str = "") -> None:
        """打印每个节点的分块大小。"""
        print(f"\n=== Individual Chunk Sizes for {parser_name} ===")
        for i, node in enumerate(nodes, 1):
            file_name = node.metadata.get('file_name', 'Unknown')
            chunk_size = len(node.text)
            print(f"Node {i}: {chunk_size:,} chars from '{file_name}'")
        print()


class ElasticsearchConnector:
    """
    处理 Elasticsearch 操作，包括文档入库与向量存储。

    主要职责：
    - 连接 Elasticsearch 集群
    - 创建与管理向量库
    - 执行入库流水线
    - 管理向量模型
    """
    
    def __init__(self, config: Optional[ElasticsearchConfig] = None, embedding_model: str = "text-embedding-3-large"):
        """
        初始化 Elasticsearch 连接器。

        参数：
            config: ElasticsearchConfig 对象，为 None 时从环境变量加载。
            embedding_model: 使用的 OpenAI 向量模型。
        """
        nest_asyncio.apply()
        load_dotenv('.env')
        
        self.config = config or self._load_config_from_env()
        self.embedding_model = embedding_model
        
        # 注册全局向量模型
        Settings.embed_model = OpenAIEmbedding(model=self.embedding_model)
        
        self.vector_store = None
        self.document_processor = DocumentProcessor()
    
    def _load_config_from_env(self) -> ElasticsearchConfig:
        """从环境变量加载配置。"""
        cloud_id = os.getenv("ELASTIC_CLOUD_ID")
        username = os.getenv("ELASTIC_USER")
        password = os.getenv("ELASTIC_PASSWORD")
        index_name = os.getenv("ELASTIC_INDEX")
        
        if not all([cloud_id, username, password, index_name]):
            raise ElasticsearchConnectorError(
                "Required Elasticsearch environment variables are missing: "
                "ELASTIC_CLOUD_ID, ELASTIC_USER, ELASTIC_PASSWORD, ELASTIC_INDEX"
            )
        
        return ElasticsearchConfig(
            cloud_id=cloud_id,
            username=username,
            password=password,
            index_name=index_name
        )
    
    def connect(self) -> ElasticsearchStore:
        """
        建立 Elasticsearch 连接并创建向量库。

        返回：
            ElasticsearchStore: 配置好的向量库。

        异常：
            ElasticsearchConnectorError: 重试后仍连接失败时抛出。
        """
        print("Initializing Elasticsearch store...")
        
        es_client = AsyncElasticsearch(
            cloud_id=self.config.cloud_id,
            basic_auth=(self.config.username, self.config.password),
            request_timeout=self.config.request_timeout,
            retry_on_timeout=True,
            max_retries=self.config.max_retries,
        )
        
        for attempt in range(self.config.connection_retries):
            try:
                self.vector_store = ElasticsearchStore(
                    index_name=self.config.index_name,
                    es_client=es_client,
                    batch_size=self.config.batch_size
                )
                print("Elasticsearch store initialized successfully.")
                return self.vector_store
                
            except elastic_transport.ConnectionTimeout:
                print(f"Connection attempt {attempt + 1}/{self.config.connection_retries} timed out. Retrying...")
                time.sleep(self.config.connection_retry_delay)
        
        raise ElasticsearchConnectorError(
            f"Failed to initialize Elasticsearch store after {self.config.connection_retries} attempts"
        )
    
    def process_and_ingest_documents(self, repo_path: str, show_progress: bool = True, verbose: bool = True) -> None:
        """
        处理仓库中的文档并写入 Elasticsearch。

        参数：
            repo_path: 包含文档的仓库路径。
            show_progress: 是否显示入库进度。
            verbose: 是否打印详细的处理信息。

        异常：
            ElasticsearchConnectorError: 入库失败时抛出。
        """
        if not self.vector_store:
            self.connect()
        
        # 解析文档
        print(f"Processing documents from: {repo_path}")
        nodes = self.document_processor.parse_documents(repo_path, verbose=verbose)
        
        if not nodes:
            print("No documents found to process.")
            return
        
        print(f"Found {len(nodes)} nodes to ingest into Elasticsearch.")
        
        try:
            # 创建并执行入库流水线
            pipeline = IngestionPipeline(vector_store=self.vector_store)
            pipeline.run(documents=nodes, show_progress=show_progress)
            print(f"Successfully ingested {len(nodes)} nodes into Elasticsearch index '{self.config.index_name}'.")
            
        except Exception as e:
            raise ElasticsearchConnectorError(f"Failed to ingest documents: {str(e)}")
    
    def close(self) -> None:
        """关闭 Elasticsearch 连接。"""
        if hasattr(self.vector_store, "close"):
            self.vector_store.close()
        print("Elasticsearch connection closed.")
    
    def get_store_info(self) -> Dict[str, Any]:
        """
        获取 Elasticsearch 配置信息。

        返回：
            dict: 向量库的配置信息。
        """
        return {
            'index_name': self.config.index_name,
            'batch_size': self.config.batch_size,
            'embedding_model': self.embedding_model,
            'connected': self.vector_store is not None
        }
