"""
RAG 效果评估模块。

对指定目录下的文档生成问题，并用 LLM 评估回答的相关性（relevancy）与忠实度（faithfulness）。

用法：
    python evaluation.py --doc-path ./docs --num_documents 5 --num_questions 3

也可以先设置环境变量 EVAL_DOC_PATH 再运行：
    python evaluation.py
"""

import argparse
import logging
import os
import sys
import textwrap
import traceback

from dotenv import load_dotenv
from httpx import ReadTimeout
from llama_index.core import Response, SimpleDirectoryReader, VectorStoreIndex
from llama_index.core.evaluation import (
    DatasetGenerator,
    EvaluationResult,
    FaithfulnessEvaluator,
    RelevancyEvaluator,
)
from llama_index.llms.openai import OpenAI
from tabulate import tabulate

logging.basicConfig(stream=sys.stdout, level=logging.INFO)
logging.getLogger().addHandler(logging.StreamHandler(stream=sys.stdout))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Process documents and questions for evaluation."
    )
    parser.add_argument(
        "--doc-path",
        default=None,
        help="待评估文档目录（也可用环境变量 EVAL_DOC_PATH 指定）",
    )
    parser.add_argument(
        "--num_documents", type=int, default=None,
        help="Number of documents to process (default: all)",
    )
    parser.add_argument(
        "--skip_documents", type=int, default=0,
        help="Number of documents to skip at the beginning (default: 0)",
    )
    parser.add_argument(
        "--num_questions", type=int, default=None,
        help="Number of questions to process (default: all)",
    )
    parser.add_argument(
        "--skip_questions", type=int, default=0,
        help="Number of questions to skip at the beginning (default: 0)",
    )
    parser.add_argument(
        "--process_last_questions", action="store_true",
        help="Process last N questions instead of first N",
    )
    return parser.parse_args(argv)


def display_eval_df(
    query: str,
    response: Response,
    eval_result_relevancy: EvaluationResult,
    eval_result_faith: EvaluationResult,
) -> None:
    """把单次评估结果以表格形式打印。"""
    relevancy_feedback = getattr(eval_result_relevancy, "feedback", "")
    relevancy_passing = getattr(eval_result_relevancy, "passing", False)
    relevancy_passing_str = "Pass" if relevancy_passing else "Fail"
    relevancy_score = 1.0 if relevancy_passing else 0.0

    faithfulness_feedback = getattr(eval_result_faith, "feedback", "")
    faithfulness_passing_bool = getattr(eval_result_faith, "passing", False)
    faithfulness_passing = "Pass" if faithfulness_passing_bool else "Fail"

    def wrap_text(text, width=50):
        if text is None:
            return ""
        text = str(text).replace("\r", "")
        wrapped_lines = []
        for line in text.split("\n"):
            wrapped_lines.extend(textwrap.wrap(line, width=width))
            wrapped_lines.append("")
        return "\n".join(wrapped_lines)

    if response.source_nodes:
        source_content = wrap_text(response.source_nodes[0].node.get_content())
    else:
        source_content = ""

    eval_data = {
        "Query": wrap_text(query),
        "Response": wrap_text(str(response)),
        "Source": source_content,
        "Relevancy Response": relevancy_passing_str,
        "Relevancy Feedback": wrap_text(relevancy_feedback),
        "Relevancy Score": wrap_text(str(relevancy_score)),
        "Faith Response": faithfulness_passing,
        "Faith Feedback": wrap_text(faithfulness_feedback),
    }

    print("\nEvaluation Result:")
    print(
        tabulate(
            [eval_data], headers="keys", tablefmt="grid",
            showindex=False, stralign="left",
        )
    )


def run_evaluation(args) -> int:
    doc_path = args.doc_path or os.getenv("EVAL_DOC_PATH")
    if not doc_path:
        print("错误：未指定待评估目录。请使用 --doc-path 或设置 EVAL_DOC_PATH。")
        return 1
    if not os.path.isdir(doc_path):
        print(f"错误：目录不存在 -> {doc_path}")
        return 1

    load_dotenv(".env")

    print(f"Loading documents from: {doc_path}")
    reader = SimpleDirectoryReader(doc_path)
    documents = reader.load_data()

    if not documents:
        print("错误：目录中没有可读取的文档。")
        return 1

    for idx, doc in enumerate(documents[:3], start=1):
        preview = doc.text[:200].replace("\n", " ")
        print(f"Document {idx}: {preview}...")

    if args.skip_documents > 0:
        documents = documents[args.skip_documents:]
    if args.num_documents is not None:
        documents = documents[: args.num_documents]

    print(f"Number of documents loaded: {len(documents)}")

    llm = OpenAI(model=os.getenv("LLM_MODEL", "gpt-4o"), request_timeout=120)
    data_generator = DatasetGenerator.from_documents(documents, llm=llm)

    try:
        eval_questions = data_generator.generate_questions_from_nodes()
        if isinstance(eval_questions, str):
            eval_questions_list = eval_questions.strip().split("\n")
        else:
            eval_questions_list = list(eval_questions)
        eval_questions_list = [q for q in eval_questions_list if q.strip()]

        if args.skip_questions > 0:
            eval_questions_list = eval_questions_list[args.skip_questions:]
        if args.num_questions is not None:
            if args.process_last_questions:
                eval_questions_list = eval_questions_list[-args.num_questions:]
            else:
                eval_questions_list = eval_questions_list[: args.num_questions]

        print("\nAll available questions generated:")
        for idx, q in enumerate(eval_questions):
            print(f"{idx}. {q}")

        print("\nGenerated questions:")
        for idx, q in enumerate(eval_questions_list, start=1):
            print(f"{idx}. {q}")
    except ReadTimeout:
        print("问题生成超时，请检查网络或增大超时时间。")
        traceback.print_exc()
        return 1
    except Exception as e:
        print(f"生成问题时出错: {e}")
        traceback.print_exc()
        return 1

    print(f"\nTotal number of questions generated: {len(eval_questions_list)}")

    evaluator_relevancy = RelevancyEvaluator(llm=llm)
    evaluator_faith = FaithfulnessEvaluator(llm=llm)

    vector_index = VectorStoreIndex.from_documents(documents)
    query_engine = vector_index.as_query_engine(llm=llm)

    total_questions = len(eval_questions_list)
    for idx, question in enumerate(eval_questions_list, start=1):
        try:
            response_vector = query_engine.query(question)
            eval_result_relevancy = evaluator_relevancy.evaluate_response(
                query=question, response=response_vector
            )
            eval_result_faith = evaluator_faith.evaluate_response(
                response=response_vector
            )

            print(f"\nProcessing Question {idx} of {total_questions}:")
            display_eval_df(
                question, response_vector, eval_result_relevancy, eval_result_faith
            )
        except ReadTimeout:
            print(f"处理第 {idx} 个问题时请求超时。")
            traceback.print_exc()
            continue
        except Exception as e:
            print(f"处理第 {idx} 个问题时出错: {e}")
            traceback.print_exc()
            continue

    return 0


def main(argv=None) -> int:
    return run_evaluation(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
