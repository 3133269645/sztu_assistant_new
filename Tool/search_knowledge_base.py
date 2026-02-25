import os
import re
from typing import Dict, List, Tuple, Any, Optional

import numpy as np
import jieba
from rank_bm25 import BM25Okapi
from dotenv import load_dotenv
from openai import OpenAI
from Logs.logs import setup_logging
from Config.config import model_name


load_dotenv()
# 单例 logger，避免多模块重复打印
logger = setup_logging()
# --- 全局配置 ---
api_key = os.environ.get("OPENAI_API_KEY_2")
EMBEDDING_MODEL = "text-embedding-3-large"  # 升级为高质量向量模型


from prompt.Query_rewrite_prompt import QUERY_REWRITE_PROMPT

# --- 0. 查询优化函数 ---
def optimize_query(query: str, history: List[Dict[str, Any]], client: OpenAI) -> str:
    """
    使用 LLM 优化用户的原始查询，使其更适合知识库检索（Query Rewriting/Expansion）。
    结合历史对话补全上下文。
    """
    
    # 格式化历史记录
    formatted_history = ""
    if history:
        # 取最近几轮对话即可，避免上下文过长
        recent_history = history[-4:] 
        for h in recent_history:
            role_name = "用户" if h.get('role') == 'user' else "助手"
            formatted_history += f"{role_name}: {h.get('content', '')}\n"
    else:
        formatted_history = "无历史对话"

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



# 支持多知识库，按意图分类
# 使用绝对路径确保在任何目录下运行都能找到文件
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

FILE_MAP = {
    "School": os.path.join(DATA_DIR, "School.txt"),
    "Personal": os.path.join(DATA_DIR, "Personal.txt"),
    "Other": os.path.join(DATA_DIR, "Other.txt"),
}

# 全局变量：存储不同类别的索引
# 改为字典结构: {"chunks": [...], "embeddings": np.ndarray, "bm25": BM25Okapi}
KNOWLEDGE_INDEXES: Dict[str, Dict[str, Any]] = {}


def custom_splitter(text: str) -> List[str]:
    """
    自定义分块策略：
    
    """
    if "-----" in text:
        chunks = text.split("-----")
    elif "=====" in text:
        chunks = text.split("=====")
    else:
        # 回退策略：按段落切分
        chunks = text.split("\n\n")
    
    # 清理空白块并去除首尾空白
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def load_and_index_file(file_path: str) -> Optional[Dict[str, Any]]:
    """
    读取单个文件并生成混合索引 (Vector + BM25)。
    """
    if not api_key:
        logger.error("未检测到 API 密钥，无法构建索引")
        return None

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            full_content = f.read()
    except FileNotFoundError:
        logger.error("知识库文件未找到: %s", file_path)
        return None

    # 使用新的自定义切分函数
    content_chunks = custom_splitter(full_content)
    
    if not content_chunks:
        logger.warning("知识库内容为空或分块失败，索引构建终止: %s", file_path)
        return None

    client = OpenAI(api_key=api_key)
    # logger.info(f"api:{api_key}")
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

    # 构建 BM25 索引
    logger.info(f"正在为 {os.path.basename(file_path)} 构建 BM25 索引...")
    # 使用 jieba 精确模式分词
    tokenized_corpus = [list(jieba.cut(doc)) for doc in content_chunks]
    bm25 = BM25Okapi(tokenized_corpus)

    return {
        "chunks": content_chunks,
        "embeddings": embeddings,
        "bm25": bm25
    }


def load_and_index_all() -> None:
    """
    读取并索引所有类别的文件，结果存入全局 KNOWLEDGE_INDEXES。
    """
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


# --- 2. 检索函数 (高效查询) ---
def search_knowledge_base(
        query_text: str,
        history: List[Dict[str, Any]] = None,
        intent: str = "Other",
        top_k: int = 2
) -> List[Dict]:
    """
    根据意图选择对应类别的知识库进行检索。
    采用混合检索 (Vector + BM25) + RRF (Reciprocal Rank Fusion) 算法。
    """
    if not api_key:
        logger.error("未检测到 API 密钥")
        return []

    index_data = KNOWLEDGE_INDEXES.get(intent)
    if not index_data:
        logger.warning("类别 %s 的索引为空，请先调用 load_and_index_all()", intent)
        return []

    # 1. Vector Search (Dense Retrieval)
    client = OpenAI(api_key=api_key)

    # --- 查询优化 ---
    # 使用优化后的查询进行检索，可以显著提高准确率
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

    # Cosine Similarity
    # 注意：如果向量未归一化，应使用 cosine_similarity。OpenAI embedding 通常已归一化。
    vector_scores = np.dot(chunk_embeddings, query_vector)

    # 2. Keyword Search (Sparse Retrieval - BM25)
    # 同样使用优化后的查询进行分词
    tokenized_query = list(jieba.cut(search_query))
    bm25_scores = index_data["bm25"].get_scores(tokenized_query)

    # 3. RRF Fusion (Reciprocal Rank Fusion)
    # RRF_score = 1 / (k + rank)
    k = 60
    rrf_scores = {}
    
    # 获取所有片段索引
    all_indices = list(range(len(chunks)))
    
    # 按 Vector 分数排序
    vector_ranked_indices = sorted(all_indices, key=lambda i: vector_scores[i], reverse=True)
    # 按 BM25 分数排序
    bm25_ranked_indices = sorted(all_indices, key=lambda i: bm25_scores[i], reverse=True)
    
    # 计算 RRF 分数
    for rank, idx in enumerate(vector_ranked_indices):
        rrf_scores[idx] = rrf_scores.get(idx, 0) + 1 / (k + rank + 1)
        
    for rank, idx in enumerate(bm25_ranked_indices):
        rrf_scores[idx] = rrf_scores.get(idx, 0) + 1 / (k + rank + 1)
    
    # 按 RRF 分数最终排序
    final_ranked_indices = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    
    final_results = []
    # 返回 Top K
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
