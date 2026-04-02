# =============================================================================
# 按「对话会话」持久化 Token 轮次快照（网页 / 飞书共用同一 session_id 体系）
# =============================================================================
#
# 目录结构（均在 token_consume 下）::
#
#   data/chat_runs/<sha256_prefix>.json   每个会话一个文件，内含 runs 数组（新→旧）
#   data/run_index.json                   run_id → chat_session_id，便于按 run_id 查详情
#
# 删除会话时删除对应 JSON，并清理 run_index 中相关条目。
# =============================================================================

from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Any, Dict, List, Optional

from Logs.logs import setup_logging

logger = setup_logging("token_consume.session_store")

_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(_DIR, "data", "chat_runs")
INDEX_PATH = os.path.join(_DIR, "data", "run_index.json")

MAX_RUNS_PER_SESSION = 200

_lock = threading.Lock()


def _ensure_dirs() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def _session_key(chat_session_id: str) -> str:
    return hashlib.sha256(chat_session_id.encode("utf-8")).hexdigest()[:28]


def _session_path(chat_session_id: str) -> str:
    return os.path.join(DATA_DIR, f"{_session_key(chat_session_id)}.json")


def _load_index() -> Dict[str, str]:
    if not os.path.isfile(INDEX_PATH):
        return {}
    try:
        with open(INDEX_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning("读取 run_index 失败，将视为空: %s", e)
        return {}


def _save_index(idx: Dict[str, str]) -> None:
    _ensure_dirs()
    tmp = INDEX_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)
    os.replace(tmp, INDEX_PATH)


def _load_payload(chat_session_id: str) -> Dict[str, Any]:
    path = _session_path(chat_session_id)
    if not os.path.isfile(path):
        return {"chat_session_id": chat_session_id, "runs": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"chat_session_id": chat_session_id, "runs": []}
        runs = data.get("runs")
        if not isinstance(runs, list):
            runs = []
        return {"chat_session_id": data.get("chat_session_id") or chat_session_id, "runs": runs}
    except Exception as e:
        logger.warning("读取会话 token 文件失败 %s: %s", path, e)
        return {"chat_session_id": chat_session_id, "runs": []}


def _save_payload(chat_session_id: str, runs: List[Dict[str, Any]]) -> None:
    _ensure_dirs()
    path = _session_path(chat_session_id)
    payload = {"chat_session_id": chat_session_id, "runs": runs}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def append_run(chat_session_id: str, entry: Dict[str, Any]) -> None:
    """
    将一轮对话的 token 快照挂到指定会话下（新记录在前），并写入磁盘。
    """
    cid = (chat_session_id or "").strip()
    if not cid:
        return
    rid = (entry.get("run_id") or "").strip()
    if not rid:
        return

    with _lock:
        idx = _load_index()
        data = _load_payload(cid)
        runs: List[Dict[str, Any]] = list(data.get("runs") or [])
        runs.insert(0, entry)
        dropped: List[Dict[str, Any]] = []
        if len(runs) > MAX_RUNS_PER_SESSION:
            dropped = runs[MAX_RUNS_PER_SESSION:]
            runs = runs[:MAX_RUNS_PER_SESSION]
        for old in dropped:
            oid = (old.get("run_id") or "").strip()
            if oid and oid in idx:
                del idx[oid]
        idx[rid] = cid
        _save_payload(cid, runs)
        _save_index(idx)


def get_session_token_stats(chat_session_id: str) -> Dict[str, int]:
    """
    侧栏用：汇总某对话会话已持久化的各轮 total_tokens 与轮次数（网页 / 飞书 session_id 相同规则）。
    """
    cid = (chat_session_id or "").strip()
    if not cid:
        return {"total_tokens": 0, "run_count": 0}
    with _lock:
        data = _load_payload(cid)
    runs = data.get("runs") or []
    total = 0
    for e in runs:
        if not isinstance(e, dict):
            continue
        t = e.get("totals") or {}
        try:
            total += int(t.get("total_tokens") or 0)
        except (TypeError, ValueError):
            pass
    return {"total_tokens": total, "run_count": len(runs)}


def get_summaries_for_session(chat_session_id: str, limit: int = 50) -> List[Dict[str, Any]]:
    """列表用：不含 steps，含 steps_count。"""
    cid = (chat_session_id or "").strip()
    if not cid:
        return []
    with _lock:
        data = _load_payload(cid)
    runs = data.get("runs") or []
    out: List[Dict[str, Any]] = []
    n = max(1, min(limit, MAX_RUNS_PER_SESSION))
    for e in runs[:n]:
        if not isinstance(e, dict):
            continue
        row = {k: v for k, v in e.items() if k != "steps"}
        row["steps_count"] = len(e.get("steps") or [])
        out.append(row)
    return out


def get_run_detail(run_id: str) -> Optional[Dict[str, Any]]:
    """按 run_id 取完整一条（含 steps）。"""
    rid = (run_id or "").strip()
    if not rid:
        return None
    with _lock:
        idx = _load_index()
        cid = idx.get(rid)
        if not cid:
            # 兼容：索引缺失时扫描会话文件
            cid = _find_session_id_for_run_scan(rid)
            if cid:
                idx[rid] = cid
                _save_index(idx)
        if not cid:
            return None
        data = _load_payload(cid)
        for e in data.get("runs") or []:
            if isinstance(e, dict) and e.get("run_id") == rid:
                return dict(e)
    return None


def _find_session_id_for_run_scan(run_id: str) -> Optional[str]:
    if not os.path.isdir(DATA_DIR):
        return None
    for name in os.listdir(DATA_DIR):
        if not name.endswith(".json"):
            continue
        path = os.path.join(DATA_DIR, name)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            runs = data.get("runs") if isinstance(data, dict) else None
            if not isinstance(runs, list):
                continue
            for e in runs:
                if isinstance(e, dict) and e.get("run_id") == run_id:
                    cid = data.get("chat_session_id")
                    return str(cid) if cid else None
        except OSError:
            continue
    return None


def delete_chat_session(chat_session_id: str) -> None:
    """删除某会话的全部 token 轮次文件与索引条目。"""
    cid = (chat_session_id or "").strip()
    if not cid:
        return
    with _lock:
        path = _session_path(cid)
        run_ids: List[str] = []
        if os.path.isfile(path):
            try:
                data = _load_payload(cid)
                for e in data.get("runs") or []:
                    if isinstance(e, dict) and e.get("run_id"):
                        run_ids.append(str(e["run_id"]))
            except Exception:
                pass
            try:
                os.remove(path)
            except OSError as e:
                logger.warning("删除 token 会话文件失败 %s: %s", path, e)
        idx = _load_index()
        for r in run_ids:
            idx.pop(r, None)
        # 兜底：删掉所有仍指向该 cid 的索引项
        to_del = [k for k, v in idx.items() if v == cid]
        for k in to_del:
            del idx[k]
        _save_index(idx)


def clear_all() -> None:
    """清空全部会话 token 文件与索引（对应「清空全部历史」）。"""
    with _lock:
        if os.path.isdir(DATA_DIR):
            for name in os.listdir(DATA_DIR):
                if not name.endswith(".json"):
                    continue
                p = os.path.join(DATA_DIR, name)
                try:
                    os.remove(p)
                except OSError:
                    pass
        if os.path.isfile(INDEX_PATH):
            try:
                os.remove(INDEX_PATH)
            except OSError:
                pass
