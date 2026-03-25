# =============================================================================
# 对话信息管理（按飞书 chat_id + 子会话 thread_id 分桶，JSON 单文件）
#
# 目录：chat_data/{group|private}/{messages|files}/{sha256(chat_id)}.json
#
# v2 结构：
#   chat_id, version, next_thread_id,
#   threads: { "1": { "history": [...] }, ... },
#   thread_meta: { "1": { "last_user_preview", "updated_at" }, ... }
#
# 消息项：ts, message_id, message_type, content, 可选 extra / response / response_attachments
# 文件项：ts, path, message_id, file_key, resource_type, 可选 origin / reply_to_message_id
# =============================================================================

import hashlib
import json
import logging
import os
from datetime import datetime

logger = logging.getLogger(__name__)

_FEISHU_DIR = os.path.dirname(os.path.abspath(__file__))

DOWNLOADS_DIR = os.path.join(_FEISHU_DIR, "downloads")
CHAT_DATA_DIR = os.path.join(_FEISHU_DIR, "chat_data")


def _chat_id_to_file_stem(chat_id: str) -> str:
    s = (chat_id or "").strip()
    if not s:
        s = "__feishu_empty_chat_id__"
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _session_dir(chat_type: str, kind: str) -> str:
    return os.path.join(CHAT_DATA_DIR, chat_type, kind)


def _session_file_path(chat_type: str, kind: str, chat_id: str) -> str:
    return os.path.join(_session_dir(chat_type, kind), f"{_chat_id_to_file_stem(chat_id)}.json")


def _sanitize_thread_id(thread_id: str) -> str:
    t = (thread_id or "").strip()
    return t if t.isdigit() else "1"


def _empty_store(chat_id: str) -> dict:
    return {
        "chat_id": chat_id,
        "version": 2,
        "threads": {},
        "thread_meta": {},
        "next_thread_id": 1,
    }


def _normalize_store(data: dict | None, chat_id: str) -> dict:
    """仅接受含非空 threads 的 v2 文件；否则返回空库（不读取顶层 history 等旧字段）。"""
    if not isinstance(data, dict):
        return _empty_store(chat_id)
    raw_threads = data.get("threads")
    if not isinstance(raw_threads, dict) or not raw_threads:
        return _empty_store(chat_id)
    threads: dict[str, dict] = {}
    for k, v in raw_threads.items():
        tid = str(k).strip()
        if not tid.isdigit():
            continue
        if isinstance(v, dict):
            h = v.get("history")
            threads[tid] = {"history": h if isinstance(h, list) else []}
        elif isinstance(v, list):
            threads[tid] = {"history": v}
    if not threads:
        return _empty_store(chat_id)
    meta = data.get("thread_meta")
    if not isinstance(meta, dict):
        meta = {}
    clean_meta: dict[str, dict] = {}
    for k, v in meta.items():
        ks = str(k).strip()
        if ks.isdigit() and isinstance(v, dict):
            clean_meta[ks] = v
    nt = data.get("next_thread_id")
    if not isinstance(nt, int) or nt < 1:
        nums = [int(x) for x in threads if x.isdigit()]
        nt = max(nums + [0]) + 1
    return {
        "chat_id": chat_id,
        "version": 2,
        "threads": threads,
        "thread_meta": clean_meta,
        "next_thread_id": nt,
    }


def _load_store(chat_type: str, kind: str, chat_id: str) -> dict:
    path = _session_file_path(chat_type, kind, chat_id)
    if not os.path.isfile(path):
        return _normalize_store(None, chat_id)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (json.JSONDecodeError, OSError):
        return _normalize_store(None, chat_id)
    if not isinstance(raw, dict):
        return _normalize_store(None, chat_id)
    return _normalize_store(raw, chat_id)


def _save_store(chat_type: str, kind: str, chat_id: str, store: dict) -> None:
    path = _session_file_path(chat_type, kind, chat_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = {
        "chat_id": chat_id,
        "version": 2,
        "next_thread_id": int(store.get("next_thread_id") or 1),
        "threads": store.get("threads") or {},
        "thread_meta": store.get("thread_meta") or {},
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)


def load_messages_store(chat_type: str, chat_id: str) -> dict:
    """加载并规范化消息库（含多 thread）；调用方可修改后 save_messages_store。"""
    return _load_store(chat_type, "messages", chat_id)


def save_messages_store(chat_type: str, chat_id: str, store: dict) -> None:
    _save_store(chat_type, "messages", chat_id, store)


def load_files_store(chat_type: str, chat_id: str) -> dict:
    return _load_store(chat_type, "files", chat_id)


def save_files_store(chat_type: str, chat_id: str, store: dict) -> None:
    _save_store(chat_type, "files", chat_id, store)


def ensure_seed_thread_if_vacuum(store: dict) -> None:
    """无任何 thread 时创建空线程 \"1\"，并把 next_thread_id 置为至少 2。"""
    threads = store.setdefault("threads", {})
    if threads:
        return
    threads["1"] = {"history": []}
    store["next_thread_id"] = max(int(store.get("next_thread_id") or 1), 2)
    store.setdefault("thread_meta", {}).setdefault("1", {})


def _thread_history_list(store: dict, thread_id: str) -> list:
    tid = _sanitize_thread_id(thread_id)
    t = (store.get("threads") or {}).get(tid)
    if not isinstance(t, dict):
        return []
    h = t.get("history")
    return h if isinstance(h, list) else []


def thread_history_is_empty(store: dict, thread_id: str) -> bool:
    return len(_thread_history_list(store, thread_id)) == 0


def allocate_new_thread(store: dict) -> str:
    """新建子会话，返回字符串 id，并递增 next_thread_id。"""
    nid = int(store.get("next_thread_id") or 1)
    sid = str(nid)
    threads = store.setdefault("threads", {})
    threads[sid] = {"history": []}
    store.setdefault("thread_meta", {}).setdefault(sid, {})
    store["next_thread_id"] = nid + 1
    return sid


def update_thread_meta_preview(store: dict, thread_id: str, user_text: str) -> None:
    tid = _sanitize_thread_id(thread_id)
    preview = (user_text or "").strip()
    if len(preview) > 400:
        preview = preview[:400] + "…"
    meta = store.setdefault("thread_meta", {})
    slot = meta.setdefault(tid, {})
    slot["last_user_preview"] = preview
    slot["updated_at"] = datetime.utcnow().isoformat() + "Z"


def build_router_thread_summaries(store: dict) -> list[dict]:
    """供模型路由：每个已有 thread 的摘要列表。"""
    threads = store.get("threads") or {}
    out: list[dict] = []
    for tid in sorted(threads.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
        hist = _thread_history_list(store, tid)
        meta = (store.get("thread_meta") or {}).get(tid) or {}
        preview = (meta.get("last_user_preview") or "").strip()
        if not preview and hist:
            last = hist[-1]
            preview = (last.get("content") or "")[:200]
        last_assistant = ""
        for r in reversed(hist):
            if (r.get("response") or "").strip():
                last_assistant = (r.get("response") or "").strip()[:200]
                break
        out.append(
            {
                "thread_id": tid,
                "message_count": len(hist),
                "last_user_preview": preview or "（尚无用户消息摘要）",
                "last_assistant_preview": last_assistant or "（尚无助手回复）",
            }
        )
    return out


def get_downloads_dir() -> str:
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    return DOWNLOADS_DIR


def append_downloaded_file(
    path: str,
    message_id: str,
    file_key: str,
    resource_type: str,
    chat_type: str,
    session_key: str,
    thread_id: str,
) -> None:
    tid = _sanitize_thread_id(thread_id)
    item = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "origin": "user",
        "path": path,
        "file_key": file_key,
        "resource_type": resource_type,
        "message_id": message_id,
    }
    store = load_files_store(chat_type, session_key)
    threads = store.setdefault("threads", {})
    if tid not in threads:
        threads[tid] = {"history": []}
    threads[tid]["history"].append(item)
    save_files_store(chat_type, session_key, store)


def append_assistant_sent_file(
    path: str,
    file_key: str,
    chat_type: str,
    session_key: str,
    thread_id: str,
    reply_to_message_id: str,
    resource_type: str = "assistant_file",
) -> None:
    if not path or not file_key or not session_key or not reply_to_message_id:
        return
    tid = _sanitize_thread_id(thread_id)
    item = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "origin": "assistant",
        "path": path,
        "file_key": file_key,
        "resource_type": resource_type,
        "reply_to_message_id": reply_to_message_id,
    }
    store = load_files_store(chat_type, session_key)
    threads = store.setdefault("threads", {})
    if tid not in threads:
        threads[tid] = {"history": []}
    threads[tid]["history"].append(item)
    save_files_store(chat_type, session_key, store)


def add_response_attachments_to_message(
    chat_type: str,
    chat_id: str,
    thread_id: str,
    trigger_message_id: str,
    attachments: list,
) -> None:
    if not trigger_message_id or not attachments:
        return
    tid = _sanitize_thread_id(thread_id)
    store = load_messages_store(chat_type, chat_id)
    threads = store.get("threads") or {}
    if tid not in threads:
        return
    hist = threads[tid].get("history")
    if not isinstance(hist, list):
        return
    for i in range(len(hist) - 1, -1, -1):
        if (hist[i].get("message_id") or "") == trigger_message_id:
            att = hist[i].setdefault("response_attachments", [])
            if isinstance(att, list):
                att.extend(attachments)
            break
    else:
        return
    save_messages_store(chat_type, chat_id, store)


def get_recent_files(chat_type: str, session_key: str, thread_id: str, n: int = 3) -> list[dict]:
    if not session_key or n <= 0:
        return []
    tid = _sanitize_thread_id(thread_id)
    store = load_files_store(chat_type, session_key)
    hist = _thread_history_list(store, tid)
    return hist[-n:]


def get_recent_history(chat_type: str, session_key: str, thread_id: str, n: int = 5) -> list[dict]:
    if not session_key or n <= 0:
        return []
    tid = _sanitize_thread_id(thread_id)
    store = load_messages_store(chat_type, session_key)
    records = _thread_history_list(store, tid)[-n:]
    history = []
    for r in records:
        content = r.get("content") or ""
        history.append({"role": "user", "content": content})
        if r.get("response"):
            history.append({"role": "assistant", "content": r["response"]})
    return history


def append_group_message(
    chat_id: str,
    thread_id: str,
    message_id: str,
    message_type: str,
    content: str,
    extra: dict | None = None,
    response: str | None = None,
) -> None:
    tid = _sanitize_thread_id(thread_id)
    item = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "message_id": message_id,
        "message_type": message_type,
        "content": content,
    }
    if extra:
        item["extra"] = extra
    if response is not None:
        item["response"] = response
    store = load_messages_store("group", chat_id)
    threads = store.setdefault("threads", {})
    if tid not in threads:
        threads[tid] = {"history": []}
    threads[tid]["history"].append(item)
    update_thread_meta_preview(store, tid, content)
    save_messages_store("group", chat_id, store)


def append_private_message(
    chat_id: str,
    thread_id: str,
    message_id: str,
    message_type: str,
    content: str,
    extra: dict | None = None,
    response: str | None = None,
) -> None:
    tid = _sanitize_thread_id(thread_id)
    item = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "message_id": message_id,
        "message_type": message_type,
        "content": content,
    }
    if extra:
        item["extra"] = extra
    if response is not None:
        item["response"] = response
    store = load_messages_store("private", chat_id)
    threads = store.setdefault("threads", {})
    if tid not in threads:
        threads[tid] = {"history": []}
    threads[tid]["history"].append(item)
    update_thread_meta_preview(store, tid, content)
    save_messages_store("private", chat_id, store)


def parse_feishu_web_session_id(session_id: str) -> tuple[str, str] | None:
    """解析网页侧栏 session id：feishu_{chat_id}_{thread_id}（chat_id 可含下划线，从右侧拆 thread）。"""
    s = (session_id or "").strip()
    prefix = "feishu_"
    if not s.startswith(prefix):
        return None
    rest = s[len(prefix) :]
    if "_" not in rest:
        return None
    chat_id, thread_id = rest.rsplit("_", 1)
    if not chat_id or not thread_id:
        return None
    return chat_id, thread_id


def delete_feishu_thread_from_disk(chat_id: str, thread_id: str) -> None:
    """从 chat_data 下 private/group 的 messages、files 库中移除指定 thread；若该 chat 已无 thread 则删除 json 文件。"""
    tid = _sanitize_thread_id(thread_id)
    for chat_type in ("private", "group"):
        for kind, load_fn, save_fn in (
            ("messages", load_messages_store, save_messages_store),
            ("files", load_files_store, save_files_store),
        ):
            path = _session_file_path(chat_type, kind, chat_id)
            if not os.path.isfile(path):
                continue
            store = load_fn(chat_type, chat_id)
            threads = store.get("threads") or {}
            if tid not in threads:
                continue
            del threads[tid]
            meta = store.setdefault("thread_meta", {})
            if tid in meta:
                del meta[tid]
            if not threads:
                try:
                    os.remove(path)
                    logger.info("已删除飞书 chat_data 空库: %s", path)
                except OSError as e:
                    logger.warning("删除飞书 chat_data 失败 path=%s err=%s", path, e)
            else:
                save_fn(chat_type, chat_id, store)


def delete_feishu_thread_for_web_session_id(session_id: str) -> None:
    """网页清空/删除 feishu_* 会话时调用，与 sessions.json 侧栏条目对齐。"""
    p = parse_feishu_web_session_id(session_id)
    if not p:
        return
    delete_feishu_thread_from_disk(p[0], p[1])
