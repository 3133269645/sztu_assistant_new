# =============================================================================
# 知识库检索：多文件索引、查询优化、向量+BM25 混合检索与 RRF 融合
# =============================================================================

import os
from typing import Dict, List, Any, Optional

import numpy as np
import jieba
from rank_bm25 import BM25Okapi
from dotenv import load_dotenv
from openai import OpenAI
from Logs.logs import setup_logging
from Config.config import model_name
from prompt.Query_rewrite_prompt import QUERY_REWRITE_PROMPT
from General_functions.utils import format_history

load_dotenv()
logger = setup_logging()
api_key = os.environ.get("OPENAI_API_KEY_2")
EMBEDDING_MODEL = "text-embedding-3-large"

# 知识库文件路径映射（School / Personal / Other）
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

FILE_MAP = {
    "School": os.path.join(DATA_DIR, "School.txt"),
    "Personal": os.path.join(DATA_DIR, "Personal.txt"),
    "Other": os.path.join(DATA_DIR, "Other.txt"),
}

KNOWLEDGE_INDEXES: Dict[str, Dict[str, Any]] = {}


def optimize_query(query: str, history: List[Dict[str, Any]], client: OpenAI) -> str:
    """
    用大模型对用户查询做改写/扩展，结合近期对话历史，使查询更利于知识库检索。
    """
    recent_history = (history or [])[-4:]
    formatted_history = format_history(recent_history, empty_text="无历史对话")

    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": QUERY_REWRITE_PROMPT.format(history=formatted_history, query=query)},
                {"role": "user", "content": query},
            ],

        )
        optimized_query = response.choices[0].message.content.strip()
        logger.info(f"查询优化: '{query}' -> '{optimized_query}'")
        return optimized_query
    except Exception as e:
        logger.warning(f"查询优化失败，使用原始查询: {e}")
        return query


def custom_splitter(text: str) -> List[str]:
    """按分隔符或段落将文本切分为块，便于建索引与检索。"""
    if "-----" in text:
        chunks = text.split("-----")
    elif "=====" in text:
        chunks = text.split("=====")
    else:
        chunks = text.split("\n\n")
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def load_and_index_file(file_path: str) -> Optional[Dict[str, Any]]:
    """读取单个知识库文件，分块后生成向量索引与 BM25 索引。"""
    if not api_key:
        logger.error("未检测到 API 密钥，无法构建索引")
        return None

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            full_content = f.read()
    except FileNotFoundError:
        logger.error("知识库文件未找到: %s", file_path)
        return None

    content_chunks = custom_splitter(full_content)
    if not content_chunks:
        logger.warning("知识库内容为空或分块失败，索引构建终止: %s", file_path)
        return None

    client = OpenAI(api_key=api_key)
    try:
        logger.info(f"正在为 {os.path.basename(file_path)} 生成 Embedding...")
        response = client.embeddings.create(
            input=content_chunks,
            model=EMBEDDING_MODEL
        )
    except Exception as e:
        logger.error("Embedding API 调用失败: %s", e)
        return None

    embeddings = np.array([item.embedding for item in response.data])
    logger.info(f"正在为 {os.path.basename(file_path)} 构建 BM25 索引...")
    tokenized_corpus = [list(jieba.cut(doc)) for doc in content_chunks]
    bm25 = BM25Okapi(tokenized_corpus)

    return {
        "chunks": content_chunks,
        "embeddings": embeddings,
        "bm25": bm25
    }


def load_and_index_all() -> None:
    """加载并索引所有知识库文件，结果写入全局 KNOWLEDGE_INDEXES。"""
    global KNOWLEDGE_INDEXES

    KNOWLEDGE_INDEXES = {}
    for category, path in FILE_MAP.items():
        logger.info("加载并索引知识库: %s -> %s", category, path)
        index_data = load_and_index_file(path)
        if index_data:
            KNOWLEDGE_INDEXES[category] = index_data
            logger.info("类别 %s 索引完成，片段数: %s", category, len(index_data["chunks"]))
        else:
            logger.warning("类别 %s 无有效索引，路径: %s", category, path)


def search_knowledge_base(
        query_text: str,
        history: List[Dict[str, Any]] = None,
        intent: str = "Other",
        top_k: int = 2
) -> List[Dict]:
    """
    按意图选择对应知识库，先查询优化再做向量+BM25 混合检索，最后用 RRF 融合排序取 top_k。
    """
    if not api_key:
        logger.error("未检测到 API 密钥")
        return []

    index_data = KNOWLEDGE_INDEXES.get(intent)
    if not index_data:
        logger.warning("类别 %s 的索引为空，请先调用 load_and_index_all()", intent)
        return []

    client = OpenAI(api_key=api_key)
    search_query = optimize_query(query_text, history, client)

    try:
        response = client.embeddings.create(
            input=[search_query],
            model=EMBEDDING_MODEL
        )
    except Exception as e:
        logger.error("查询 Embedding API 调用失败: %s", e)
        return []

    query_vector = np.array(response.data[0].embedding)
    chunk_embeddings = index_data["embeddings"]
    chunks = index_data["chunks"]
    vector_scores = np.dot(chunk_embeddings, query_vector)

    tokenized_query = list(jieba.cut(search_query))
    bm25_scores = index_data["bm25"].get_scores(tokenized_query)

    # RRF 融合：RRF_score = 1/(k+rank)，对向量与 BM25 排序结果加权合并
    k = 60
    rrf_scores = {}
    all_indices = list(range(len(chunks)))
    vector_ranked_indices = sorted(all_indices, key=lambda i: vector_scores[i], reverse=True)
    bm25_ranked_indices = sorted(all_indices, key=lambda i: bm25_scores[i], reverse=True)
    for rank, idx in enumerate(vector_ranked_indices):
        rrf_scores[idx] = rrf_scores.get(idx, 0) + 1 / (k + rank + 1)
        
    for rank, idx in enumerate(bm25_ranked_indices):
        rrf_scores[idx] = rrf_scores.get(idx, 0) + 1 / (k + rank + 1)
    final_ranked_indices = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    final_results = []
    for i in range(min(top_k, len(final_ranked_indices))):
        idx = final_ranked_indices[i]
        final_results.append({
            "chunk_index": idx,
            "score": round(rrf_scores[idx], 4), # RRF Score
            "content": chunks[idx],
            "original_vector_score": round(float(vector_scores[idx]), 4),
            "original_bm25_score": round(float(bm25_scores[idx]), 4)
        })
            
    return final_results
