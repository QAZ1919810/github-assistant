"""
测试辅助工具。

提供临时仓库构造器与配置对象工厂，供各测试模块复用。
注意：类名刻意不以 Test 开头，避免被 pytest 误收集。
"""

import shutil
import tempfile
from pathlib import Path

from connectors.elasticsearch_connector import ElasticsearchConfig
from connectors.github_connector import GitHubConfig


class TempRepo:
    """在临时目录中生成一个用于测试的迷你仓库。"""

    def __init__(self, prefix: str = "gh_assistant_test_"):
        self.root = Path(tempfile.mkdtemp(prefix=prefix))

    def write(self, rel_path: str, content: str) -> str:
        """写入文件并返回绝对路径。"""
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return str(path)

    def mkdir(self, rel_path: str) -> str:
        path = self.root / rel_path
        path.mkdir(parents=True, exist_ok=True)
        return str(path)

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def make_github_config(**overrides) -> GitHubConfig:
    """构造用于测试的 GitHubConfig，默认值不依赖环境变量。"""
    defaults = dict(
        owner="test",
        repo="repo",
        branch="main",
        base_path=tempfile.gettempdir(),
        max_retries=1,
        retry_delay=0,
    )
    defaults.update(overrides)
    return GitHubConfig(**defaults)


def make_es_config(**overrides) -> ElasticsearchConfig:
    """构造用于测试的 ElasticsearchConfig。"""
    defaults = dict(
        cloud_id="test-cloud-id",
        username="elastic",
        password="changeme",
        index_name="test-index",
    )
    defaults.update(overrides)
    return ElasticsearchConfig(**defaults)


SAMPLE_MARKDOWN = """# Sample Project

This is a sample repository used by the test suite.

## Usage

Run `python main.py` to start the application.
"""

SAMPLE_MARKDOWN_2 = """# Architecture

The pipeline clones a repository, splits documents and stores embeddings.

- GitHubConnector handles cloning
- DocumentProcessor handles splitting
"""
