"""
GitHub 连接器 —— 负责仓库克隆与本地管理。

本模块提供带重试机制的仓库克隆能力，并统一处理各类错误。
"""

import os
import subprocess
import tempfile
import time
import re
from typing import Optional, List, Dict
from dataclasses import dataclass, field
from dotenv import load_dotenv
from urllib.parse import urlparse
from pathlib import Path
import git


@dataclass
class GitHubConfig:
    """GitHub 仓库操作的配置。"""
    
    owner: str
    repo: str
    branch: Optional[str] = None
    # 跨平台临时目录：Linux 下为 /tmp，Windows 下为 %TEMP%
    base_path: str = field(default_factory=tempfile.gettempdir)
    max_retries: int = 3
    retry_delay: int = 10


class GitHubConnectorError(Exception):
    """GitHub 连接器操作异常。"""
    pass


class GitHubConnector:
    """
    处理 GitHub 仓库操作，包含带重试的克隆逻辑。

    主要职责：
    - 从 GitHub 克隆仓库
    - 管理本地仓库路径
    - 失败操作的重试处理
    - 从环境变量读取配置
    """
    
    def __init__(self, config: Optional[GitHubConfig] = None):
        """
        初始化 GitHub 连接器。

        参数：
            config: GitHubConfig 对象。为 None 时从环境变量加载。
        """
        load_dotenv('.env')
        
        if config:
            self.config = config
        else:
            self.config = self._load_config_from_env()
        
        self.supported_extensions = {
            # 编程语言
            '.py', '.js', '.jsx', '.ts', '.tsx', '.java', '.cpp', '.c', 
            '.h', '.hpp', '.go', '.rs', '.php', '.rb', '.swift', '.kt',
            '.scala', '.cs', '.vb', '.pl', '.r', '.m', '.sh', '.sql',
            # Web 技术
            '.html', '.css', '.scss', '.sass', '.less', '.vue', '.svelte',
            # 文档与配置
            '.md', '.rst', '.txt', '.json', '.xml', '.yaml', '.yml',
            '.toml', '.ini', '.cfg', '.conf'
        }
        
        self.skip_directories = {
            '.git', '.svn', '.hg', '__pycache__', '.pytest_cache',
            'node_modules', '.vscode', '.idea', '.venv', 'venv',
            '.env', 'dist', 'build', 'target', 'bin', 'obj'
        }
    
    def _load_config_from_env(self) -> GitHubConfig:
        """从环境变量加载配置。"""
        owner = os.getenv('GITHUB_OWNER')
        repo = os.getenv('GITHUB_REPO')
        branch = os.getenv('GITHUB_BRANCH')
        base_path = os.getenv('BASE_PATH') or tempfile.gettempdir()
        
        if not owner or not repo:
            raise GitHubConnectorError(
                "GITHUB_OWNER and GITHUB_REPO environment variables must be set."
            )
        
        return GitHubConfig(
            owner=owner,
            repo=repo,
            branch=branch,
            base_path=base_path
        )
    
    def get_local_repo_path(self) -> str:
        """获取仓库克隆到本地的路径。"""
        return os.path.join(self.config.base_path, self.config.owner, self.config.repo)
    
    def get_clone_url(self) -> str:
        """获取仓库的克隆地址。"""
        return f"https://github.com/{self.config.owner}/{self.config.repo}.git"
    
    def clone_repository(self, force_reclone: bool = False) -> str:
        """
        将 GitHub 仓库克隆到本地路径。

        参数：
            force_reclone: 为 True 时删除已有目录并重新克隆。

        返回：
            str: 克隆后的仓库路径。

        异常：
            GitHubConnectorError: 所有重试均失败时抛出。
        """
        if not self.config.branch:
            raise GitHubConnectorError(
                "Branch is not provided and GITHUB_BRANCH environment variable is not set."
            )
        
        local_repo_path = self.get_local_repo_path()
        clone_url = self.get_clone_url()
        
        # 仓库已存在则直接复用
        if os.path.exists(local_repo_path) and not force_reclone:
            print(f"Repository already exists at {local_repo_path}. Skipping clone.")
            return local_repo_path
        
        # force_reclone 为 True 时先清除旧目录
        if force_reclone and os.path.exists(local_repo_path):
            import shutil
            shutil.rmtree(local_repo_path)
            print(f"Removed existing repository at {local_repo_path}")
        
        # 带重试的克隆
        return self._clone_with_retry(clone_url, local_repo_path)
    
    def _clone_with_retry(self, clone_url: str, local_repo_path: str) -> str:
        """
        带重试机制的仓库克隆。

        参数：
            clone_url: 克隆来源地址。
            local_repo_path: 本地目标路径。

        返回：
            str: 克隆后的仓库路径。

        异常：
            GitHubConnectorError: 所有重试均失败时抛出。
        """
        for attempt in range(self.config.max_retries):
            try:
                os.makedirs(local_repo_path, exist_ok=True)
                print(f"Attempting to clone repository... Attempt {attempt + 1}")
                
                subprocess.run([
                    "git", "clone", "-b", self.config.branch, 
                    clone_url, local_repo_path
                ], check=True, capture_output=True, text=True)
                
                print(f"Repository cloned successfully into {local_repo_path}")
                return local_repo_path
                
            except subprocess.CalledProcessError as e:
                print(f"Attempt {attempt + 1} failed: {e.stderr}")
                
                if attempt < self.config.max_retries - 1:
                    print(f"Retrying in {self.config.retry_delay} seconds...")
                    time.sleep(self.config.retry_delay)
                    continue
                else:
                    raise GitHubConnectorError(
                        f"Failed to clone repository after {self.config.max_retries} attempts: {e.stderr}"
                    )
    
    def update_repository(self) -> str:
        """
        更新已有仓库；不存在则执行克隆。

        返回：
            str: 仓库路径。
        """
        local_repo_path = self.get_local_repo_path()
        
        if os.path.exists(local_repo_path):
            try:
                # 尝试拉取最新代码
                subprocess.run([
                    "git", "-C", local_repo_path, "pull", "origin", self.config.branch
                ], check=True, capture_output=True, text=True)
                
                print(f"Repository updated at {local_repo_path}")
                return local_repo_path
                
            except subprocess.CalledProcessError as e:
                print(f"Failed to update repository: {e.stderr}")
                print("Attempting fresh clone...")
                return self.clone_repository(force_reclone=True)
        else:
            return self.clone_repository()
    
    def get_repository_info(self) -> dict:
        """
        获取仓库配置信息。

        返回：
            dict: 仓库信息。
        """
        return {
            'owner': self.config.owner,
            'repo': self.config.repo,
            'branch': self.config.branch,
            'clone_url': self.get_clone_url(),
            'local_path': self.get_local_repo_path(),
            'exists_locally': os.path.exists(self.get_local_repo_path())
        }
    
    def get_supported_file_extensions(self) -> List[str]:
        """获取支持处理的文件扩展名列表。"""
        return list(self.supported_extensions)
    
    def is_file_supported(self, file_path: str) -> bool:
        """判断文件类型是否支持处理。"""
        file_extension = Path(file_path).suffix.lower()
        return file_extension in self.supported_extensions
    
    def should_skip_directory(self, directory_name: str) -> bool:
        """判断处理过程中是否应跳过该目录。"""
        return directory_name in self.skip_directories
    
    def validate_github_url(self, url: str) -> bool:
        """校验是否为合法的 GitHub 仓库地址。"""
        if not url:
            return False
            
        # 同时支持 HTTPS 与 SSH 两种格式
        github_patterns = [
            r'^https://github\.com/[\w\-\.]+/[\w\-\.]+(?:\.git)?/?$',
            r'^git@github\.com:[\w\-\.]+/[\w\-\.]+\.git$'
        ]
        
        return any(re.match(pattern, url) for pattern in github_patterns)
    
    def get_repository_name_from_url(self, url: str) -> str:
        """从 GitHub 地址中提取仓库名。"""
        if url.startswith('git@'):
            # SSH 格式：git@github.com:user/repo.git
            repo_part = url.split(':')[1]
        else:
            # HTTPS 格式：https://github.com/user/repo 或 https://github.com/user/repo.git
            parsed = urlparse(url)
            repo_part = parsed.path.lstrip('/')
        
        # 去掉可能存在的 .git 后缀
        if repo_part.endswith('.git'):
            repo_part = repo_part[:-4]
        
        # 只保留最后一段作为仓库名
        return repo_part.split('/')[-1]
    
    def clone_repository_to_path(self, repo_url: str, local_path: str) -> bool:
        """
        将指定 GitHub 仓库克隆到指定本地路径。

        注意：与 clone_repository(force_reclone) 区分，本方法用于指定任意 URL 与目标路径。

        参数：
            repo_url: GitHub 仓库地址
            local_path: 本地目标路径

        返回：
            bool: 克隆成功返回 True，否则返回 False
        """
        try:
            if os.path.exists(local_path):
                print(f"Directory {local_path} already exists")
                return False
            
            print(f"Cloning repository {repo_url} to {local_path}")
            git.Repo.clone_from(repo_url, local_path)
            return True
            
        except git.exc.GitCommandError as e:
            print(f"Error cloning repository: {e}")
            return False
        except Exception as e:
            print(f"Unexpected error during cloning: {e}")
            return False
    
    def read_file_content(self, file_path: str) -> Optional[str]:
        """
        读取文件内容，并做编码兼容处理。

        参数：
            file_path: 待读取的文件路径

        返回：
            str: 文件内容；读取失败返回 None
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        except UnicodeDecodeError:
            # 依次尝试其他常见编码
            encodings = ['latin-1', 'cp1252', 'iso-8859-1']
            for encoding in encodings:
                try:
                    with open(file_path, 'r', encoding=encoding) as f:
                        return f.read()
                except UnicodeDecodeError:
                    continue
            print(f"Could not decode file {file_path}")
            return None
        except (FileNotFoundError, PermissionError, OSError) as e:
            print(f"Error reading file {file_path}: {e}")
            return None
    
    def extract_code_files(self, repo_path: str) -> List[Dict[str, str]]:
        """
        从仓库中提取所有支持处理的代码文件。

        参数：
            repo_path: 已克隆仓库的路径

        返回：
            包含文件路径与内容的字典列表
        """
        code_files = []
        
        for root, dirs, files in os.walk(repo_path):
            # 就地修改 dirs 以跳过指定目录
            dirs[:] = [d for d in dirs if not self.should_skip_directory(d)]
            
            for file in files:
                file_path = os.path.join(root, file)
                
                if self.is_file_supported(file_path):
                    content = self.read_file_content(file_path)
                    if content is not None:
                        code_files.append({
                            'file_path': file_path,
                            'content': content
                        })
        
        return code_files
    
    def process_repository(self, repo_url: str, local_path: str) -> List[Dict[str, str]]:
        """
        处理一个 GitHub 仓库：克隆并提取代码文件。

        参数：
            repo_url: GitHub 仓库地址
            local_path: 本地目标路径

        返回：
            包含文件信息的字典列表
        """
        print(f"Processing repository: {repo_url}")
        
        # 校验地址
        if not self.validate_github_url(repo_url):
            print(f"Invalid GitHub URL: {repo_url}")
            return []
        
        # 克隆仓库
        if not self.clone_repository_to_path(repo_url, local_path):
            print("Failed to clone repository")
            return []
        
        # 提取代码文件
        code_files = self.extract_code_files(local_path)
        print(f"Extracted {len(code_files)} code files from repository")
        
        return code_files
