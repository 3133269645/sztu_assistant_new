# =============================================================================
# 知识库检索：Chroma 持久化、查询优化、向量+BM25 混合检索、RRF 融合、Re-ranking
# =============================================================================

import os
from typing import Any, Dict, List, Optional

import jieba
import numpy as np
from rank_bm25 import BM25Okapi
from openai import OpenAI

from Config.config import (
    CHROMA_PERSIST_DIR,
    ENABLE_RERANKER,
    RERANK_TOP_N,
    RECALL_TOP_K,
    RERANKER_MODEL,
)
from Config.api_key_config import get_simple_client, get_simple_config
from General_functions.utils import format_history
from Logs.logs import setup_logging
from prompt.Query_rewrite_prompt import QUERY_REWRITE_PROMPT
from rag.knowledge_store import get_items_by_category
from rag.knowledge_chunker import chunk_item

logger = setup_logging()
EMBEDDING_MODEL = "text-embedding-3-large"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")

# 知识库文件路径映射（School / Personal / Other）- 用于兼容旧版 .txt 迁移
FILE_MAP = {
    "School": os.path.join(DATA_DIR, "School.txt"),
    "Personal": os.path.join(DATA_DIR, "Personal.txt"),
    "Other": os.path.join(DATA_DIR, "Other.txt"),
}

# 全局索引：按类别存 chroma_collection / chunks / chunk_ids / bm25
KNOWLEDGE_INDEXES: Dict[str, Dict[str, Any]] = {}

# Chroma 客户端与 collection（延迟初始化）
_chroma_client = None
_chroma_collection = None


def _get_chroma():
    global _chroma_client, _chroma_collection
    if _chroma_client is None:
        try:
            import chromadb
            persist_path = os.path.join(BASE_DIR, CHROMA_PERSIST_DIR)
            os.makedirs(persist_path, exist_ok=True)
            _chroma_client = chromadb.PersistentClient(path=persist_path)
            _chroma_collection = _chroma_client.get_or_create_collection(
                name="knowledge",
                metadata={"hnsw:space": "cosine"},
            )
        except ImportError:
            logger.warning("chromadb 未安装，将回退到仅从 JSONL + 内存索引")
            _chroma_client = False
    return _chroma_client, _chroma_collection


def optimize_query(query: str, history: List[Dict[str, Any]], client: Optional[OpenAI] = None) -> str:
    """
    用大模型对用户查询做改写/扩展，结合近期对话历史，使查询更利于知识库检索。
    """
    if client is None:
        client = get_simple_client()
    cfg = get_simple_config()
    model = (cfg or {}).get("model") or ""
    recent_history = (history or [])[-4:]
    formatted_history = format_history(recent_history, empty_text="无历史对话")
    try:
        if not client or not model:
            return query
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": QUERY_REWRITE_PROMPT.format(history=formatted_history, query=query)},
                {"role": "user", "content": query},
            ],
        )
        optimized_query = response.choices[0].message.content.strip()
        logger.info("查询优化: '%s' -> '%s'", query, optimized_query)
        return optimized_query
    except Exception as e:
        logger.warning("查询优化失败，使用原始查询: %s", e)
        return query


def custom_splitter(text: str) -> List[str]:
    """按分隔符或段落将文本切分为块（兼容旧版 .txt）。"""
    if "-----" in text:
        chunks = text.split("-----")
    elif "=====" in text:
        chunks = text.split("=====")
    else:
        chunks = text.split("\n\n")
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def _embed_chunks(client: OpenAI, chunks: List[str]) -> Optional[List[List[float]]]:
    if not chunks:
        return None
    try:
        response = client.embeddings.create(input=chunks, model=EMBEDDING_MODEL)
        return [item.embedding for item in response.data]
    except Exception as e:
        logger.error("Embedding API 调用失败: %s", e)
        return None


def _add_chunks_to_chroma(
    client: OpenAI,
    category: str,
    chunk_ids: List[str],
    documents: List[str],
    metadatas: List[Dict[str, Any]],
) -> bool:
    client_chroma, coll = _get_chroma()
    if not client_chroma or coll is None:
        return False
    embeddings = _embed_chunks(client, documents)
    if not embeddings:
        return False
    try:
        coll.add(ids=chunk_ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
        return True
    except Exception as e:
        logger.error("Chroma add 失败: %s", e)
        return False


def _load_legacy_txt_chunks(category: str) -> List[Dict[str, Any]]:
    """从旧版 .txt 按分隔符分块，返回与 chunk_item 相同结构的列表。"""
    path = FILE_MAP.get(category)
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        logger.warning("读取旧版知识库文件失败 %s: %s", path, e)
        return []
    raw = custom_splitter(content)
    out = []
    for i, text in enumerate(raw):
        out.append({
            "text": text,
            "metadata": {"item_id": f"legacy_{i}", "category": category, "keywords": "", "chunk_index": i},
        })
    return out


def _build_index_for_category(client: OpenAI, category: str) -> Optional[Dict[str, Any]]:
    """
    为单个类别构建索引：从 Chroma 读取该类别下所有文档，构建 chunks / chunk_ids / bm25。
    若 Chroma 为空则从 JSONL + 可选 legacy .txt 灌数后再读。
    """
    client_chroma, coll = _get_chroma()

    # 1) 若使用 Chroma：先确保有数据（从 JSONL 增量写入 + 可选 legacy 迁移）
    if client_chroma and coll is not None:
        existing = coll.get(where={"category": category}, include=["documents", "metadatas"])
        existing_ids = set(existing["ids"]) if existing and existing["ids"] else set()
        existing_item_ids = set()
        if existing and existing.get("metadatas"):
            for m in existing["metadatas"]:
                if m and m.get("item_id") and not str(m.get("item_id", "")).startswith("legacy"):
                    existing_item_ids.add(m["item_id"])

        # 从 JSONL 取该类别条目，未在 Chroma 的则分块并写入
        items = get_items_by_category(category)
        for item in items:
            iid = item.get("id")
            if not iid or iid in existing_item_ids:
                continue
            q, a, kw = item.get("question", ""), item.get("answer", ""), item.get("keywords", "")
            chunks_with_meta = chunk_item(iid, category, q, a, kw)
            if not chunks_with_meta:
                continue
            ids_add = []
            docs_add = []
            metas_add = []
            for c in chunks_with_meta:
                cid = f"{iid}_{c['metadata']['chunk_index']}"
                ids_add.append(cid)
                docs_add.append(c["text"])
                metas_add.append({**c["metadata"], "category": category})
            if ids_add and _add_chunks_to_chroma(client, category, ids_add, docs_add, metas_add):
                existing_item_ids.add(iid)

        # 若该类别在 Chroma 中仍无文档，尝试从 legacy .txt 迁移一次
        if not existing_ids and not existing_item_ids:
            legacy_chunks = _load_legacy_txt_chunks(category)
            if legacy_chunks:
                ids_add = [f"legacy_{category}_{i}" for i in range(len(legacy_chunks))]
                docs_add = [c["text"] for c in legacy_chunks]
                metas_add = [{**c["metadata"], "category": category} for c in legacy_chunks]
                _add_chunks_to_chroma(client, category, ids_add, docs_add, metas_add)

        # 从 Chroma 读出该类别全部文档，用于构建 chunks / chunk_ids / bm25
        result = coll.get(where={"category": category}, include=["documents", "metadatas"])
        if not result or not result.get("ids"):
            return None
        chunk_ids = result["ids"]
        chunks = result["documents"]
    else:
        # 2) 无 Chroma：从 JSONL 分块 + legacy .txt 合并，仅内存索引（与旧版兼容）
        all_chunks = []
        all_ids = []
        items = get_items_by_category(category)
        for item in items:
            iid = item.get("id", "")
            q, a, kw = item.get("question", ""), item.get("answer", ""), item.get("keywords", "")
            for c in chunk_item(iid, category, q, a, kw):
                all_ids.append(f"{iid}_{c['metadata']['chunk_index']}")
                all_chunks.append(c["text"])
        legacy = _load_legacy_txt_chunks(category)
        for i, c in enumerate(legacy):
            all_ids.append(f"legacy_{category}_{i}")
            all_chunks.append(c["text"])
        if not all_chunks:
            return None
        chunk_ids = all_ids
        chunks = all_chunks

    # 为 Chroma 路径下已有 chunks 生成 embedding 并写入（仅当 Chroma 有数据但来自 legacy 时可能缺 embedding）
    # 此处假定 Chroma 中已有 embeddings；若无 Chroma 则需在内存中算 embedding 供检索用
    if not client_chroma or coll is None:
        # 纯内存模式：需要 embeddings
        emb = _embed_chunks(client, chunks)
        if not emb:
            return None
        embeddings = np.array(emb)
    else:
        embeddings = None  # 检索时用 Chroma.query 的 query_embeddings

    tokenized = [list(jieba.cut(d)) for d in chunks]
    bm25 = BM25Okapi(tokenized)

    return {
        "chunks": chunks,
        "chunk_ids": chunk_ids,
        "embeddings": embeddings,
        "bm25": bm25,
    }


def load_and_index_all() -> None:
    """
    加载并索引所有知识库：优先从 Chroma 持久化加载，按类别构建 chunks + BM25；
    无 Chroma 时从 JSONL + 旧版 .txt 构建内存索引。
    """
    global KNOWLEDGE_INDEXES
    client = get_simple_client()
    if not client:
        logger.error("未配置简单任务 API 密钥，无法构建索引")
        return

    KNOWLEDGE_INDEXES = {}
    for category in ("School", "Personal", "Other"):
        logger.info("加载并索引知识库: %s", category)
        index_data = _build_index_for_category(client, category)
        if index_data:
            KNOWLEDGE_INDEXES[category] = index_data
            logger.info("类别 %s 索引完成，片段数: %s", category, len(index_data["chunks"]))
        else:
            logger.warning("类别 %s 无有效索引", category)


def _rerank(query: str, doc_list: List[str], top_n: int) -> List[int]:
    """对 doc_list 按与 query 的相关性重排，返回 top_n 的索引列表。"""
    if not doc_list or top_n <= 0:
        return []
    try:
        from FlagEmbedding import FlagReranker
        if not hasattr(_rerank, "_model"):
            _rerank._model = FlagReranker(RERANKER_MODEL, use_fp16=False)
        model = _rerank._model
        pairs = [[query, d] for d in doc_list]
        scores = model.compute_score(pairs)
        if isinstance(scores, float):
            scores = [scores]
        indexed = list(enumerate(scores))
        indexed.sort(key=lambda x: x[1], reverse=True)
        return [idx for idx, _ in indexed[:top_n]]
    except Exception as e:
        logger.warning("Re-ranking 失败，使用原顺序: %s", e)
        return list(range(min(top_n, len(doc_list))))


def search_knowledge_base(
    query_text: str,
    history: Optional[List[Dict[str, Any]]] = None,
    intent: str = "Other",
    top_k: int = 5,
) -> List[Dict]:
    """
    按意图选择知识库，查询改写后做向量+BM25 混合检索、RRF 融合，
    再对召回结果做 Re-ranking，最终返回 top_k 条。
    """
    client = get_simple_client()
    if not client:
        logger.error("未配置简单任务 API 密钥")
        return []

    index_data = KNOWLEDGE_INDEXES.get(intent)
    if not index_data:
        logger.warning("类别 %s 的索引为空，请先调用 load_and_index_all()", intent)
        return []

    search_query = optimize_query(query_text, history or [], client)

    chunks = index_data["chunks"]
    chunk_ids = index_data["chunk_ids"]
    bm25 = index_data["bm25"]
    n = len(chunks)
    chunk_id_to_index = {cid: i for i, cid in enumerate(chunk_ids)}

    # 向量检索：Chroma 或内存
    client_chroma, coll = _get_chroma()
    if client_chroma and coll is not None and index_data.get("embeddings") is None:
        q_emb = _embed_chunks(client, [search_query])
        if not q_emb:
            return []
        res = coll.query(
            query_embeddings=q_emb,
            n_results=min(RECALL_TOP_K, n),
            where={"category": intent},
            include=["documents", "distances"],
        )
        # Chroma 返回为余弦距离：越小越相似，转为相似度 1 - distance
        vec_ids = res["ids"][0] if res["ids"] else []
        vec_distances = res["distances"][0] if res.get("distances") else []
        vector_ranked_indices = [chunk_id_to_index[cid] for cid in vec_ids if cid in chunk_id_to_index]
        # 对未在 vector 结果中的索引赋予最差秩
        rank_vec = {idx: RECALL_TOP_K + 100 for idx in range(n)}
        for r, idx in enumerate(vector_ranked_indices):
            rank_vec[idx] = r
    else:
        # 内存 embedding
        emb = index_data.get("embeddings")
        if emb is None:
            return []
        q_emb = _embed_chunks(client, [search_query])
        if not q_emb:
            return []
        scores = np.dot(emb, np.array(q_emb[0]))
        vector_ranked_indices = np.argsort(scores)[::-1].tolist()[:RECALL_TOP_K]
        rank_vec = {i: RECALL_TOP_K + 100 for i in range(n)}
        for r, idx in enumerate(vector_ranked_indices):
            rank_vec[idx] = r

    tokenized_query = list(jieba.cut(search_query))
    bm25_scores = bm25.get_scores(tokenized_query)
    bm25_ranked_indices = sorted(range(n), key=lambda i: bm25_scores[i], reverse=True)
    rank_bm25 = {idx: r for r, idx in enumerate(bm25_ranked_indices)}

    k_rrf = 60
    rrf_scores = {}
    for i in range(n):
        rrf_scores[i] = 1.0 / (k_rrf + rank_vec.get(i, RECALL_TOP_K + 100)) + 1.0 / (k_rrf + rank_bm25.get(i, n))
    final_ranked_indices = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    recall_indices = final_ranked_indices[:RECALL_TOP_K]

    # 精排（Re-ranking）
    if ENABLE_RERANKER and recall_indices:
        doc_list = [chunks[i] for i in recall_indices]
        rerank_order = _rerank(search_query, doc_list, RERANK_TOP_N)
        final_indices = [recall_indices[j] for j in rerank_order]
    else:
        final_indices = recall_indices[:top_k]

    # 若未启用 reranker 或 rerank 未生效，直接按 RRF 取 top_k
    if not final_indices:
        final_indices = final_ranked_indices[:top_k]

    results = []
    for idx in final_indices[:top_k]:
        results.append({
            "chunk_index": idx,
            "score": round(rrf_scores.get(idx, 0), 4),
            "content": chunks[idx],
            "chunk_id": chunk_ids[idx] if idx < len(chunk_ids) else None,
        })
    return results


def add_item_to_index(category: str, item_id: str, question: str, answer: str, keywords: str) -> bool:
    """
    将单条知识写入索引（Chroma 或内存）。写入 JSONL 由调用方完成；
    此处仅负责分块并加入当前进程的索引，并可选写入 Chroma。
    """
    client = get_simple_client()
    if not client:
        return False
    chunks_with_meta = chunk_item(item_id, category, question, answer, keywords)
    if not chunks_with_meta:
        return False

    client_chroma, coll = _get_chroma()
    ids_add = [f"{item_id}_{c['metadata']['chunk_index']}" for c in chunks_with_meta]
    docs_add = [c["text"] for c in chunks_with_meta]
    metas_add = [{**c["metadata"], "category": category} for c in chunks_with_meta]

    if client_chroma and coll is not None:
        if not _add_chunks_to_chroma(client, category, ids_add, docs_add, metas_add):
            return False

    # 更新内存索引
    index_data = KNOWLEDGE_INDEXES.get(category)
    if index_data is not None:
        index_data["chunks"].extend(docs_add)
        index_data["chunk_ids"].extend(ids_add)
        if index_data.get("embeddings") is not None:
            new_emb = _embed_chunks(client, docs_add)
            if new_emb:
                index_data["embeddings"] = np.vstack([index_data["embeddings"], np.array(new_emb)])
        # 重建 BM25（增量添加需重算）
        tokenized = [list(jieba.cut(d)) for d in index_data["chunks"]]
        index_data["bm25"] = BM25Okapi(tokenized)
        logger.info("已更新内存索引 %s，新增 %s 块", category, len(docs_add))
    return True
