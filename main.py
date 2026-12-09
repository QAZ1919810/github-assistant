"""
主程序，编排 GitHub 与 Elasticsearch 两个连接器。

本模块提供应用入口，依次完成：
1. 使用 GitHubConnector 克隆 GitHub 仓库
2. 使用 ElasticsearchConnector 解析文档并生成向量
3. 将向量写入 Elasticsearch，供向量检索使用
"""

import sys
from typing import Optional

from connectors import GitHubConnector, ElasticsearchConnector
from connectors.github_connector import GitHubConfig, GitHubConnectorError
from connectors.elasticsearch_connector import ElasticsearchConfig, ElasticsearchConnectorError
from config import load_config, ConfigurationError


class GitHubAssistantPipeline:
    """
    主流水线，编排仓库处理与 Elasticsearch 入库。

    负责协调完整流程：
    1. 从 GitHub 克隆或更新仓库
    2. 解析文档并生成向量
    3. 将向量写入 Elasticsearch
    """
    
    def __init__(self, 
                 github_config: Optional[GitHubConfig] = None,
                 elasticsearch_config: Optional[ElasticsearchConfig] = None,
                 embedding_model: str = "text-embedding-3-large"):
        """
        用各连接器初始化流水线。

        参数：
            github_config: GitHub 操作配置。
            elasticsearch_config: Elasticsearch 操作配置。
            embedding_model: 使用的 OpenAI 向量模型。
        """
        self.github_connector = GitHubConnector(github_config)
        self.elasticsearch_connector = ElasticsearchConnector(elasticsearch_config, embedding_model)
    
    def run(self, 
            force_reclone: bool = False, 
            update_repo: bool = False,
            verbose: bool = True,
            show_progress: bool = True) -> None:
        """
        执行完整流水线。

        参数：
            force_reclone: 强制重新克隆仓库。
            update_repo: 优先更新已有仓库，而非重新克隆。
            verbose: 处理过程中输出详细信息。
            show_progress: 入库过程中显示进度。
        """
        try:
            # 步骤 1：处理仓库
            print("=== GitHub Repository Operations ===")
            if verbose:
                repo_info = self.github_connector.get_repository_info()
                print(f"Repository: {repo_info['owner']}/{repo_info['repo']}")
                print(f"Branch: {repo_info['branch']}")
                print(f"Local path: {repo_info['local_path']}")
                print(f"Exists locally: {repo_info['exists_locally']}")
            
            if update_repo:
                repo_path = self.github_connector.update_repository()
            else:
                repo_path = self.github_connector.clone_repository(force_reclone=force_reclone)
            
            print(f"Repository ready at: {repo_path}")
            
            # 步骤 2：解析文档并写入 Elasticsearch
            print("\n=== Document Processing and Elasticsearch Ingestion ===")
            if verbose:
                es_info = self.elasticsearch_connector.get_store_info()
                print(f"Elasticsearch index: {es_info['index_name']}")
                print(f"Embedding model: {es_info['embedding_model']}")
                print(f"Batch size: {es_info['batch_size']}")
            
            self.elasticsearch_connector.process_and_ingest_documents(
                repo_path=repo_path,
                show_progress=show_progress,
                verbose=verbose
            )
            
            print("\n=== Pipeline Completed Successfully ===")
            
        except (GitHubConnectorError, ElasticsearchConnectorError) as e:
            print(f"Pipeline failed: {e}")
            sys.exit(1)
        except Exception as e:
            print(f"Unexpected error: {e}")
            sys.exit(1)
        finally:
            # 确保 Elasticsearch 连接被关闭
            self.elasticsearch_connector.close()
    
    def get_pipeline_info(self) -> dict:
        """
        获取流水线的配置信息。

        返回：
            dict: 流水线配置信息。
        """
        return {
            'github': self.github_connector.get_repository_info(),
            'elasticsearch': self.elasticsearch_connector.get_store_info()
        }


def main():
    """应用主入口。"""
    try:
        # 从环境加载配置
        config = load_config()
        
        # 用加载到的配置创建流水线
        pipeline = GitHubAssistantPipeline(
            github_config=config.github,
            elasticsearch_config=config.elasticsearch,
            embedding_model=config.embedding_model
        )
        
        # 打印流水线信息
        print("=== GitHub Assistant Pipeline Starting ===")
        pipeline_info = pipeline.get_pipeline_info()
        print(f"GitHub Repository: {pipeline_info['github']['owner']}/{pipeline_info['github']['repo']}")
        print(f"Branch: {pipeline_info['github']['branch']}")
        print(f"Elasticsearch Index: {pipeline_info['elasticsearch']['index_name']}")
        print(f"Embedding Model: {pipeline_info['elasticsearch']['embedding_model']}")
        print()
        
        # 执行流水线
        pipeline.run(
            verbose=config.verbose, 
            show_progress=config.show_progress
        )
        
    except ConfigurationError as e:
        print(f"Configuration error: {e}")
        print("Please check your environment variables and .env file.")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nPipeline interrupted by user.")
        sys.exit(0)
    except Exception as e:
        print(f"Failed to initialize pipeline: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
