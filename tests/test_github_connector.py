"""
GitHubConnector 测试。

覆盖：配置加载、URL 校验、路径计算、文件过滤与读取、克隆流程。
所有网络操作均通过 mock 隔离，不产生真实 clone。
"""

import inspect
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import git

from connectors.github_connector import GitHubConfig, GitHubConnector, GitHubConnectorError
from tests.test_utils import TempRepo, make_github_config


class TestGitHubConnectorConfig(unittest.TestCase):
    """配置加载相关测试。"""

    def test_init_with_explicit_config(self):
        config = make_github_config(owner="acme", repo="demo")
        connector = GitHubConnector(config)

        self.assertEqual(connector.config.owner, "acme")
        self.assertEqual(connector.config.repo, "demo")

    def test_init_from_environment(self):
        env = {"GITHUB_OWNER": "env-owner", "GITHUB_REPO": "env-repo", "GITHUB_BRANCH": "dev"}
        with patch.dict(os.environ, env, clear=False):
            connector = GitHubConnector()

        self.assertEqual(connector.config.owner, "env-owner")
        self.assertEqual(connector.config.repo, "env-repo")
        self.assertEqual(connector.config.branch, "dev")

    def test_init_missing_env_raises(self):
        with patch.dict(os.environ, {"GITHUB_OWNER": "", "GITHUB_REPO": ""}, clear=False):
            with self.assertRaises(GitHubConnectorError):
                GitHubConnector()

    def test_default_base_path_is_tempdir(self):
        """回归测试：base_path 不应硬编码为 /tmp（Windows 下会落到盘符根）。"""
        config = GitHubConfig(owner="o", repo="r")
        self.assertEqual(config.base_path, tempfile.gettempdir())
        self.assertNotEqual(config.base_path, "/tmp")

    def test_base_path_from_env(self):
        with patch.dict(
            os.environ,
            {
                "GITHUB_OWNER": "o",
                "GITHUB_REPO": "r",
                "GITHUB_BRANCH": "main",
                "BASE_PATH": "/custom/base",
            },
            clear=False,
        ):
            connector = GitHubConnector()
        self.assertEqual(connector.config.base_path, "/custom/base")


class TestGitHubConnectorPaths(unittest.TestCase):
    """URL 与路径计算测试。"""

    def setUp(self):
        self.connector = GitHubConnector(make_github_config(owner="acme", repo="demo"))

    def test_get_clone_url(self):
        self.assertEqual(self.connector.get_clone_url(), "https://github.com/acme/demo.git")

    def test_get_local_repo_path_uses_os_join(self):
        expected = os.path.join(tempfile.gettempdir(), "acme", "demo")
        self.assertEqual(self.connector.get_local_repo_path(), expected)

    def test_get_repository_info(self):
        info = self.connector.get_repository_info()
        self.assertEqual(info["owner"], "acme")
        self.assertEqual(info["repo"], "demo")
        self.assertIn("clone_url", info)
        self.assertIn("exists_locally", info)


class TestGitHubUrlValidation(unittest.TestCase):
    """URL 校验与仓库名提取。"""

    def setUp(self):
        self.connector = GitHubConnector(make_github_config())

    def test_valid_urls(self):
        for url in [
            "https://github.com/user/repo",
            "https://github.com/user/repo.git",
            "git@github.com:user/repo.git",
        ]:
            with self.subTest(url=url):
                self.assertTrue(self.connector.validate_github_url(url))

    def test_invalid_urls(self):
        for url in [
            "https://gitlab.com/user/repo",
            "not-a-url",
            "",
            None,
        ]:
            with self.subTest(url=url):
                self.assertFalse(self.connector.validate_github_url(url))

    def test_get_repository_name_from_url(self):
        cases = [
            ("https://github.com/user/my-repo", "my-repo"),
            ("https://github.com/user/my-repo.git", "my-repo"),
            ("git@github.com:user/my-repo.git", "my-repo"),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(self.connector.get_repository_name_from_url(url), expected)


class TestGitHubFileFiltering(unittest.TestCase):
    """文件类型与目录过滤。"""

    def setUp(self):
        self.connector = GitHubConnector(make_github_config())

    def test_supported_extensions(self):
        extensions = self.connector.get_supported_file_extensions()
        self.assertIsInstance(extensions, list)
        for ext in (".py", ".js", ".md", ".json"):
            self.assertIn(ext, extensions)

    def test_is_file_supported(self):
        for path in ("test.py", "module/__init__.py", "script.js", "app.jsx", "README.md"):
            with self.subTest(path=path):
                self.assertTrue(self.connector.is_file_supported(path))

    def test_is_file_not_supported(self):
        for path in ("image.png", "document.pdf", "binary.exe"):
            with self.subTest(path=path):
                self.assertFalse(self.connector.is_file_supported(path))

    def test_should_skip_directory(self):
        for name in (".git", ".vscode", "__pycache__", "node_modules", ".venv"):
            with self.subTest(name=name):
                self.assertTrue(self.connector.should_skip_directory(name))

    def test_should_not_skip_regular_directory(self):
        for name in ("src", "lib", "docs"):
            with self.subTest(name=name):
                self.assertFalse(self.connector.should_skip_directory(name))


class TestGitHubFileReading(unittest.TestCase):
    """文件读取测试。"""

    def setUp(self):
        self.connector = GitHubConnector(make_github_config())
        self.repo = TempRepo()

    def tearDown(self):
        self.repo.cleanup()

    def test_read_file_content_success(self):
        path = self.repo.write("main.py", "print('Hello World')")
        self.assertEqual(self.connector.read_file_content(path), "print('Hello World')")

    def test_read_file_content_not_found(self):
        missing = os.path.join(self.repo.root, "nope.py")
        self.assertIsNone(self.connector.read_file_content(missing))

    def test_read_file_content_encoding_fallback(self):
        """非 UTF-8 文件应通过回退编码读取，而不是直接失败。"""
        path = os.path.join(self.repo.root, "gbk.txt")
        with open(path, "wb") as f:
            f.write("中文内容".encode("gbk"))

        content = self.connector.read_file_content(path)
        self.assertIsNotNone(content)

    def test_read_file_content_all_encodings_fail(self):
        with patch("builtins.open", side_effect=UnicodeDecodeError("utf-8", b"", 0, 1, "bad")):
            self.assertIsNone(self.connector.read_file_content("broken.py"))


class TestGitHubExtractFiles(unittest.TestCase):
    """代码文件提取测试（真实临时目录）。"""

    def setUp(self):
        self.connector = GitHubConnector(make_github_config())
        self.repo = TempRepo()

    def tearDown(self):
        self.repo.cleanup()

    def test_extract_code_files(self):
        self.repo.write("main.py", "print('main')")
        self.repo.write("README.md", "# Readme")
        self.repo.write("image.png", "not really a png")

        files = self.connector.extract_code_files(str(self.repo.root))
        paths = {os.path.basename(f["file_path"]) for f in files}

        self.assertEqual(paths, {"main.py", "README.md"})
        for item in files:
            self.assertIn("file_path", item)
            self.assertIn("content", item)

    def test_extract_code_files_skips_directories(self):
        self.repo.write("main.py", "print('main')")
        self.repo.write(".git/config.py", "should be skipped")
        self.repo.write("__pycache__/cached.py", "should be skipped")
        self.repo.write("node_modules/dep/index.js", "should be skipped")

        files = self.connector.extract_code_files(str(self.repo.root))
        paths = [f["file_path"] for f in files]

        self.assertEqual(len(paths), 1)
        self.assertIn("main.py", paths[0])

    def test_extract_empty_directory(self):
        self.assertEqual(self.connector.extract_code_files(str(self.repo.root)), [])


class TestGitHubCloneFlow(unittest.TestCase):
    """克隆与仓库处理流程（全部 mock）。"""

    def setUp(self):
        self.connector = GitHubConnector(make_github_config())
        self.repo = TempRepo()
        self.local_path = os.path.join(str(self.repo.root), "cloned")

    def tearDown(self):
        self.repo.cleanup()

    def test_clone_repository_signature_not_overridden(self):
        """回归测试：clone_repository 必须保留 force_reclone 参数。

        历史缺陷：同名方法被后定义覆盖，导致 force_reclone 关键字调用直接 TypeError。
        """
        sig = inspect.signature(GitHubConnector.clone_repository)
        self.assertIn("force_reclone", sig.parameters)

    def test_clone_repository_to_path_success(self):
        with patch("git.Repo.clone_from") as mock_clone:
            mock_clone.return_value = MagicMock()
            result = self.connector.clone_repository_to_path(
                "https://github.com/test/repo.git", self.local_path
            )

        self.assertTrue(result)
        mock_clone.assert_called_once_with(
            "https://github.com/test/repo.git", self.local_path
        )

    def test_clone_repository_to_path_failure(self):
        with patch("git.Repo.clone_from", side_effect=git.exc.GitCommandError("clone", "boom")):
            result = self.connector.clone_repository_to_path(
                "https://github.com/test/repo.git", self.local_path
            )
        self.assertFalse(result)

    def test_clone_repository_to_path_existing_directory(self):
        os.makedirs(self.local_path, exist_ok=True)
        with patch("git.Repo.clone_from") as mock_clone:
            result = self.connector.clone_repository_to_path(
                "https://github.com/test/repo.git", self.local_path
            )
        self.assertFalse(result)
        mock_clone.assert_not_called()

    def test_process_repository_success(self):
        with patch.object(GitHubConnector, "clone_repository_to_path", return_value=True):
            with patch.object(
                GitHubConnector,
                "extract_code_files",
                return_value=[{"file_path": "/repo/main.py", "content": "print(1)"}],
            ):
                result = self.connector.process_repository(
                    "https://github.com/test/repo.git", self.local_path
                )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["file_path"], "/repo/main.py")

    def test_process_repository_invalid_url(self):
        self.assertEqual(
            self.connector.process_repository("https://gitlab.com/a/b", self.local_path),
            [],
        )

    def test_process_repository_clone_failure(self):
        with patch.object(GitHubConnector, "clone_repository_to_path", return_value=False):
            result = self.connector.process_repository(
                "https://github.com/test/repo.git", self.local_path
            )
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
