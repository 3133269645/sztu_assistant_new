# =============================================================================
# 知识库检索：Chroma 持久化；用户原问句做向量召回，再对候选 BM25 重排
# =============================================================================

import os
import shutil
import threading
from typing import Any, Dict, List, Optional

import jieba
import numpy as np
from rank_bm25 import BM25Okapi
from openai import OpenAI

import Config.config as config_module
from Config.api_key_config import get_simple_client
from Logs.logs import setup_logging
from rag.knowledge_store import get_items_by_category
from rag.knowledge_chunker import chunk_item
from token_consume import token_tracker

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
# None：未初始化；False：本进程已放弃 Chroma（未安装或持久化不可恢复）
_chroma_client = None
_chroma_collection = None
_chroma_rebuilt_once = False


def _get_chroma():
    """
    延迟初始化 Chroma。若持久化目录损坏（常见：半成品 chroma.sqlite、版本升级后 schema 不一致），
    会清空 data/chroma 后重试一次；仍失败则本进程禁用 Chroma，走纯内存索引路径。
    """
    global _chroma_client, _chroma_collection, _chroma_rebuilt_once
    if _chroma_client is False:
        return None, None
    if _chroma_client is not None:
        return _chroma_client, _chroma_collection

    try:
        import chromadb
    except ImportError:
        logger.warning("chromadb 未安装，将回退到仅从 JSONL + 内存索引")
        _chroma_client = False
        return None, None

    persist_path = os.path.join(BASE_DIR, getattr(config_module, "CHROMA_PERSIST_DIR", "data/chroma"))
    os.makedirs(persist_path, exist_ok=True)

    def _open_and_validate():
        c = chromadb.PersistentClient(path=persist_path)
        col = c.get_or_create_collection(
            name="knowledge",
            metadata={"hnsw:space": "cosine"},
        )
        # 触发元数据库访问；损坏时在此抛错而非等到首次 get/query
        col.count()
        return c, col

    try:
        _chroma_client, _chroma_collection = _open_and_validate()
    except Exception as e:
        if not _chroma_rebuilt_once:
            _chroma_rebuilt_once = True
            logger.warning(
                "Chroma 持久化异常（如 no such table: collections / 库损坏），将清空 %s 后重建: %s",
                persist_path,
                e,
            )
            try:
                shutil.rmtree(persist_path, ignore_errors=True)
                os.makedirs(persist_path, exist_ok=True)
                _chroma_client, _chroma_collection = _open_and_validate()
                logger.info("Chroma 已重建空库；知识条目将在下次 load_and_index_all 或写入时重新灌入")
            except Exception as e2:
                logger.error("Chroma 重建失败，本进程不再使用持久化向量库: %s", e2)
                _chroma_client = False
                _chroma_collection = None
        else:
            logger.error("Chroma 再次初始化失败: %s", e)
            _chroma_client = False
            _chroma_collection = None

    if _chroma_client is False:
        return None, None
    return _chroma_client, _chroma_collection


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
        token_tracker.record("rag.search_knowledge_base._embed_chunks", response, call_type="embedding")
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
    chunks: Optional[List[str]] = None
    chunk_ids: Optional[List[str]] = None
    indexed_via_chroma = False

    # 1) 若使用 Chroma：先确保有数据（从 JSONL 增量写入 + 可选 legacy 迁移）
    if client_chroma and coll is not None:
        try:
            existing = coll.get(where={"category": category}, include=["documents", "metadatas"])
            existing_ids = set(existing["ids"]) if existing and existing["ids"] else set()
            existing_item_ids = set()
            if existing and existing.get("metadatas"):
                for m in existing["metadatas"]:
                    if m and m.get("item_id") and not str(m.get("item_id", "")).startswith("legacy"):
                        existing_item_ids.add(m["item_id"])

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

            if not existing_ids and not existing_item_ids:
                legacy_chunks = _load_legacy_txt_chunks(category)
                if legacy_chunks:
                    ids_add = [f"legacy_{category}_{i}" for i in range(len(legacy_chunks))]
                    docs_add = [c["text"] for c in legacy_chunks]
                    metas_add = [{**c["metadata"], "category": category} for c in legacy_chunks]
                    _add_chunks_to_chroma(client, category, ids_add, docs_add, metas_add)

            result = coll.get(where={"category": category}, include=["documents", "metadatas"])
            if result and result.get("ids"):
                chunk_ids = result["ids"]
                chunks = result["documents"]
                indexed_via_chroma = True
        except Exception as e:
            logger.warning("Chroma 构建类别 %s 索引失败，回退内存路径: %s", category, e)

    if not indexed_via_chroma:
        # 2) 无 Chroma 或 Chroma 异常：从 JSONL 分块 + legacy .txt 合并，仅内存索引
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

    # Chroma 路径：检索时用 coll.query；纯内存路径：需要 embeddings 矩阵
    if indexed_via_chroma:
        embeddings = None
    else:
        emb = _embed_chunks(client, chunks)
        if not emb:
            return None
        embeddings = np.array(emb)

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


_kb_index_lock = threading.Lock()
_kb_index_ready = False


def ensure_knowledge_index_loaded() -> None:
    """首次检索或写入前构建索引；避免进程启动时全量 load 阻塞 UI。"""
    global _kb_index_ready
    if _kb_index_ready:
        return
    with _kb_index_lock:
        if _kb_index_ready:
            return
        load_and_index_all()
        _kb_index_ready = True


def search_knowledge_base(
    query_text: str,
    history: Optional[List[Dict[str, Any]]] = None,
    intent: str = "Other",
    top_k: int = 5,
) -> List[Dict]:
    """
    按意图选择知识库；用用户原问句做向量召回 RECALL_TOP_K 条候选，再 BM25 重排；
    仅保留 BM25 分数 ≥ KNOWLEDGE_MIN_SCORE 的片段，再取至多 top_k 条注入对话。
    """
    try:
        client = get_simple_client()
        if not client:
            logger.error("未配置简单任务 API 密钥")
            return []

        ensure_knowledge_index_loaded()

        rk = max(1, min(200, int(getattr(config_module, "RECALL_TOP_K", 12))))

        index_data = KNOWLEDGE_INDEXES.get(intent)
        if not index_data:
            logger.warning("类别 %s 的索引为空，请先调用 load_and_index_all()", intent)
            return []

        search_query = (query_text or "").strip() or (query_text or "")

        chunks = index_data["chunks"]
        chunk_ids = index_data["chunk_ids"]
        bm25 = index_data["bm25"]
        n = len(chunks)
        chunk_id_to_index = {cid: i for i, cid in enumerate(chunk_ids)}
        vector_ranked_indices: List[int] = []

        # 向量检索：Chroma 或内存矩阵
        client_chroma, coll = _get_chroma()
        if client_chroma and coll is not None and index_data.get("embeddings") is None:
            q_emb = _embed_chunks(client, [search_query])
            if not q_emb:
                return []
            try:
                res = coll.query(
                    query_embeddings=q_emb,
                    n_results=min(rk, n),
                    where={"category": intent},
                    include=["documents", "distances"],
                )
                vec_ids = res["ids"][0] if res["ids"] else []
                vector_ranked_indices = [chunk_id_to_index[cid] for cid in vec_ids if cid in chunk_id_to_index]
            except Exception as e:
                logger.warning("Chroma query 失败: %s", e)
                vector_ranked_indices = []
        else:
            emb = index_data.get("embeddings")
            if emb is None:
                return []
            q_emb = _embed_chunks(client, [search_query])
            if not q_emb:
                return []
            scores = np.dot(emb, np.array(q_emb[0]))
            vector_ranked_indices = np.argsort(scores)[::-1].tolist()[:rk]

        # 两阶段：向量先召回 rk 条候选，BM25 仅对候选打分并重排（O(|Q|·|候选|)，非全库）
        seen_c: set[int] = set()
        candidates: List[int] = []
        for idx in vector_ranked_indices:
            if idx not in seen_c and 0 <= idx < n:
                seen_c.add(idx)
                candidates.append(idx)

        if not candidates:
            logger.info("知识库检索：无向量候选，跳过 BM25 重排")
            return []

        tokenized_query = list(jieba.cut(search_query))
        bm25_on_cand = bm25.get_batch_scores(tokenized_query, candidates)
        ranked_pairs = sorted(
            zip(candidates, bm25_on_cand),
            key=lambda x: x[1],
            reverse=True,
        )

        min_score = float(getattr(config_module, "KNOWLEDGE_MIN_SCORE", 0.5))
        ranked_pairs = [(idx, sc) for idx, sc in ranked_pairs if float(sc) >= min_score]

        results = []
        for idx, sc in ranked_pairs[:top_k]:
            results.append({
                "chunk_index": idx,
                "score": round(float(sc), 4),
                "content": chunks[idx],
                "chunk_id": chunk_ids[idx] if idx < len(chunk_ids) else None,
            })
        logger.info(
            "知识库检索：向量候选 %s 条，BM25 重排后过阈值(%s)返回 %s 条",
            len(candidates),
            min_score,
            len(results),
        )
        return results
    except Exception as e:
        logger.exception("search_knowledge_base 异常，返回空列表: %s", e)
        return []


def add_item_to_index(category: str, item_id: str, question: str, answer: str, keywords: str) -> bool:
    """
    将单条知识写入索引（Chroma 或内存）。写入 JSONL 由调用方完成；
    此处仅负责分块并加入当前进程的索引，并可选写入 Chroma。
    """
    client = get_simple_client()
    if not client:
        return False
    ensure_knowledge_index_loaded()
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
