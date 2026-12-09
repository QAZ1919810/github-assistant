"""
连接器包，用于对接不同的数据来源与存储目标。
"""

from .github_connector import GitHubConnector, GitHubConfig, GitHubConnectorError
from .elasticsearch_connector import (
    ElasticsearchConnector, 
    ElasticsearchConfig, 
    ElasticsearchConnectorError,
    DocumentProcessor,
    ParserConfig
)

__all__ = [
    'GitHubConnector', 
    'GitHubConfig', 
    'GitHubConnectorError',
    'ElasticsearchConnector', 
    'ElasticsearchConfig', 
    'ElasticsearchConnectorError',
    'DocumentProcessor',
    'ParserConfig'
]
