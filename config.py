"""
GitHub Assistant 应用的配置管理模块。

本模块集中管理配置，负责校验与默认值处理，同时服务 GitHub 与 Elasticsearch 两个连接器。
"""

import os
import tempfile
from typing import Optional
from dataclasses import dataclass, field
from dotenv import load_dotenv

from connectors.github_connector import GitHubConfig
from connectors.elasticsearch_connector import ElasticsearchConfig, ParserConfig


@dataclass
class AppConfig:
    """应用主配置，聚合各组件的配置项。"""
    
    github: GitHubConfig
    elasticsearch: ElasticsearchConfig
    parser: ParserConfig = field(default_factory=ParserConfig)
    embedding_model: str = "text-embedding-3-large"
    verbose: bool = True
    show_progress: bool = True


class ConfigurationError(Exception):
    """配置无效或不完整时抛出。"""
    pass


class ConfigManager:
    """
    从环境变量与默认值管理应用配置。

    职责包括：
    - 从环境变量加载配置
    - 校验必需的配置项
    - 为可选项提供默认值
    - 为各连接器创建配置对象
    """
    
    def __init__(self, env_file: str = '.env'):
        """
        初始化配置管理器。

        参数：
            env_file: 要加载的环境变量文件路径。
        """
        load_dotenv(env_file)
        self._validate_environment()
    
    def _validate_environment(self) -> None:
        """校验必需的环境变量是否已设置。

        GitHub 目标是必需的；Elasticsearch 凭据缺失时不再阻断启动，
        而是降级为本地向量库模式（见 index.detect_mode）。
        """
        required_vars = [
            'GITHUB_OWNER',
            'GITHUB_REPO',
        ]

        missing_vars = [var for var in required_vars if not os.getenv(var)]

        if missing_vars:
            raise ConfigurationError(
                f"Missing required environment variables: {', '.join(missing_vars)}"
            )

        es_vars = ['ELASTIC_CLOUD_ID', 'ELASTIC_USER', 'ELASTIC_PASSWORD', 'ELASTIC_INDEX']
        missing_es = [var for var in es_vars if not os.getenv(var)]
        if missing_es:
            print(
                f"[config] 未配置 Elasticsearch（缺少 {', '.join(missing_es)}），"
                f"将使用本地向量库模式。"
            )
    
    def create_github_config(self) -> GitHubConfig:
        """
        从环境变量创建 GitHubConfig。

        返回：
            GitHubConfig: 配置好的 GitHub 设置。
        """
        return GitHubConfig(
            owner=os.getenv('GITHUB_OWNER'),
            repo=os.getenv('GITHUB_REPO'),
            branch=os.getenv('GITHUB_BRANCH'),
            base_path=os.getenv('BASE_PATH') or tempfile.gettempdir(),
            max_retries=int(os.getenv('GITHUB_MAX_RETRIES', '3')),
            retry_delay=int(os.getenv('GITHUB_RETRY_DELAY', '10'))
        )
    
    def create_elasticsearch_config(self) -> ElasticsearchConfig:
        """
        从环境变量创建 ElasticsearchConfig。

        返回：
            ElasticsearchConfig: 配置好的 Elasticsearch 设置。
        """
        return ElasticsearchConfig(
            cloud_id=os.getenv('ELASTIC_CLOUD_ID'),
            username=os.getenv('ELASTIC_USER'),
            password=os.getenv('ELASTIC_PASSWORD'),
            index_name=os.getenv('ELASTIC_INDEX'),
            batch_size=int(os.getenv('ELASTIC_BATCH_SIZE', '100')),
            request_timeout=int(os.getenv('ELASTIC_REQUEST_TIMEOUT', '120')),
            max_retries=int(os.getenv('ELASTIC_MAX_RETRIES', '5')),
            connection_retries=int(os.getenv('ELASTIC_CONNECTION_RETRIES', '20')),
            connection_retry_delay=int(os.getenv('ELASTIC_CONNECTION_RETRY_DELAY', '15'))
        )
    
    def create_parser_config(self) -> ParserConfig:
        """
        从环境变量创建 ParserConfig。

        返回：
            ParserConfig: 配置好的解析器设置。
        """
        return ParserConfig(
            chunk_size=int(os.getenv('PARSER_CHUNK_SIZE', '750')),
            chunk_overlap=int(os.getenv('PARSER_CHUNK_OVERLAP', '50')),
            max_chars=int(os.getenv('PARSER_MAX_CHARS', '1500'))
        )
    
    def create_app_config(self) -> AppConfig:
        """
        创建完整的应用配置。

        返回：
            AppConfig: 完整的应用配置对象。
        """
        return AppConfig(
            github=self.create_github_config(),
            elasticsearch=self.create_elasticsearch_config(),
            parser=self.create_parser_config(),
            embedding_model=os.getenv('EMBEDDING_MODEL', 'text-embedding-3-large'),
            verbose=os.getenv('VERBOSE', 'true').lower() == 'true',
            show_progress=os.getenv('SHOW_PROGRESS', 'true').lower() == 'true'
        )
    
    def print_config_summary(self, config: AppConfig) -> None:
        """
        打印配置摘要。

        参数：
            config: 要汇总的应用配置。
        """
        print("=== Configuration Summary ===")
        print(f"GitHub Repository: {config.github.owner}/{config.github.repo}")
        print(f"Branch: {config.github.branch}")
        print(f"Base Path: {config.github.base_path}")
        print(f"Max Retries: {config.github.max_retries}")
        print()
        print(f"Elasticsearch Index: {config.elasticsearch.index_name}")
        print(f"Batch Size: {config.elasticsearch.batch_size}")
        print(f"Request Timeout: {config.elasticsearch.request_timeout}s")
        print()
        print(f"Parser Chunk Size: {config.parser.chunk_size}")
        print(f"Parser Chunk Overlap: {config.parser.chunk_overlap}")
        print(f"Parser Max Chars: {config.parser.max_chars}")
        print()
        print(f"Embedding Model: {config.embedding_model}")
        print(f"Verbose Mode: {config.verbose}")
        print(f"Show Progress: {config.show_progress}")
        print("=" * 30)


def load_config(env_file: str = '.env') -> AppConfig:
    """
    加载完整应用配置的便捷函数。

    参数：
        env_file: 环境变量文件路径。

    返回：
        AppConfig: 完整的应用配置对象。

    异常：
        ConfigurationError: 配置无效时抛出。
    """
    config_manager = ConfigManager(env_file)
    return config_manager.create_app_config()
