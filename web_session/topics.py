# =============================================================================
# Web 会话内多话题：按 session_id 存 JSON（与飞书 threads 结构类似），Master 仅见当前话题
# 结构：topics["1"] = { "history": [ { ts, message_id, message_type, content, response }, ... ] }
# 兼容：若仅有旧版 .jsonl，首次加载时自动迁移为 .json
# =============================================================================

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from Config.api_key_config import get_simple_client, get_simple_config
from General_functions.utils import extract_json_from_text, get_project_root
from token_consume import token_tracker

logger = logging.getLogger(__name__)

WEB_SESSION_TOPIC_ROUTER_SYSTEM = """你是网页聊天里「同一会话中的多话题」路由器。一个 session 里可以同时存在多个独立话题（子话题），每个话题有一个数字编号：1、2、3…（字符串形式）。

你的任务：只根据「当前用户这句话」和「已有话题摘要」，判断应归入哪一个话题，或是否应**开启新话题**。

---
## 判定原则（按优先级）

1. **延续当前话题**  
   若用户在继续同一主题（追问、补充、纠正、请展开、同一作业/课程/代码的后续），归入**最相关**的已有编号。

2. **指代与省略**  
   「再来一遍」「上面那个」「刚才说的」「结果呢」「继续」「还有吗」等，若无明显换题，默认归入**最近仍在讨论**、语义最接得上的话题。

3. **显式新话题**  
   若用户明显开始全新主题，或明确说「新对话」「换个问题」「不管刚才的」「重新问」等，应 **open_new_topic: true**。

4. **禁止臆造编号**  
   `topic_id` 必须是下方列表中出现的编号之一，**除非** `open_new_topic` 为 true（此时不要填虚构的旧编号）。

---
## 输出格式

只输出一个 JSON 对象，不要 markdown 代码块以外的文字。字段如下：

- `open_new_topic`（boolean）：为 true 表示应新建话题（下一个编号由系统分配）。
- `topic_id`（string）：当 `open_new_topic` 为 false 时，填 `"1"`、`"2"` 等**已有**编号。
- `reason_brief`（string）：10～40 字内中文，简述判断依据。

示例（延续）：
{"open_new_topic":false,"topic_id":"2","reason_brief":"用户追问同一段代码，与话题2一致"}

示例（新话题）：
{"open_new_topic":true,"topic_id":"","reason_brief":"用户改为询问完全不同的选课政策，应新开话题"}
"""


def _utc_ts() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _new_message_id() -> str:
    return f"om_web_{uuid.uuid4().hex}"


def _session_stem(session_id: str) -> str:
    s = (session_id or "").strip()
    if not s:
        s = "__empty_session__"
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _topics_dir() -> str:
    root = get_project_root()
    d = os.path.join(root, "data", "web_session_topics")
    os.makedirs(d, exist_ok=True)
    return d


def _json_path(session_id: str) -> str:
    return os.path.join(_topics_dir(), f"{_session_stem(session_id)}.json")


def _legacy_jsonl_path(session_id: str) -> str:
    return os.path.join(_topics_dir(), f"{_session_stem(session_id)}.jsonl")


def _empty_store(session_id: str) -> Dict[str, Any]:
    return {
        "session_id": (session_id or "").strip() or "__empty_session__",
        "version": 2,
        "next_topic_id": 2,
        "topics": {},
    }


def _normalize_store(data: Any, session_id: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return _empty_store(session_id)
    topics_raw = data.get("topics")
    if not isinstance(topics_raw, dict):
        topics_raw = {}
    topics: Dict[str, Any] = {}
    for k, v in topics_raw.items():
        tid = str(k).strip()
        if not tid.isdigit():
            continue
        if isinstance(v, dict):
            h = v.get("history")
            topics[tid] = {"history": h if isinstance(h, list) else []}
        elif isinstance(v, list):
            topics[tid] = {"history": v}
    nt = data.get("next_topic_id")
    if not isinstance(nt, int) or nt < 1:
        nums = [int(x) for x in topics if x.isdigit()]
        nt = max(nums + [0]) + 1
    return {
        "session_id": data.get("session_id") or (session_id or "").strip() or "__empty_session__",
        "version": 2,
        "next_topic_id": nt,
        "topics": topics,
    }


def _read_legacy_jsonl(session_id: str) -> List[Dict[str, Any]]:
    path = _legacy_jsonl_path(session_id)
    if not os.path.isfile(path):
        return []
    out: List[Dict[str, Any]] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and obj.get("topic_id") is not None:
                    out.append(obj)
    except OSError:
        return []
    return out


def _migrate_jsonl_to_store(session_id: str, records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """旧版逐行 user/assistant 记录 → 飞书式 content+response 条目。"""
    store = _empty_store(session_id)
    topics: Dict[str, List[Dict[str, Any]]] = {}
    pending_user: Dict[str, str] = {}

    def _tid(r: Dict[str, Any]) -> str:
        t = str(r.get("topic_id", "1")).strip()
        return t if t.isdigit() else "1"

    for r in records:
        tid = _tid(r)
        topics.setdefault(tid, [])
        role = r.get("role")
        content = r.get("content")
        if content is None:
            continue
        text = str(content)
        ts = r.get("ts")
        ts_str = _utc_ts()
        if isinstance(ts, (int, float)):
            try:
                ts_str = datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat().replace("+00:00", "Z")
            except (ValueError, OSError):
                pass
        elif isinstance(ts, str) and ts.strip():
            ts_str = ts.strip()

        if role == "user":
            pending_user[tid] = text
        elif role == "assistant":
            u = pending_user.pop(tid, "")
            topics[tid].append(
                {
                    "ts": ts_str,
                    "message_id": _new_message_id(),
                    "message_type": "text",
                    "content": u,
                    "response": text,
                }
            )

    for tid, u in pending_user.items():
        topics.setdefault(tid, []).append(
            {
                "ts": _utc_ts(),
                "message_id": _new_message_id(),
                "message_type": "text",
                "content": u,
                "response": "",
            }
        )

    nums = [int(t) for t in topics if t.isdigit()]
    store["topics"] = {k: {"history": v} for k, v in topics.items()}
    store["next_topic_id"] = max(nums + [0]) + 1
    return _normalize_store(store, session_id)


def load_store(session_id: str) -> Dict[str, Any]:
    path = _json_path(session_id)
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (json.JSONDecodeError, OSError):
            return _normalize_store(None, session_id)
        return _normalize_store(raw, session_id)

    legacy = _read_legacy_jsonl(session_id)
    if legacy:
        store = _migrate_jsonl_to_store(session_id, legacy)
        save_store(session_id, store)
        logger.info("已将旧版 jsonl 迁移为 JSON: %s", path)
        return store

    return _empty_store(session_id)


def save_store(session_id: str, store: Dict[str, Any]) -> None:
    path = _json_path(session_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out = {
        "session_id": store.get("session_id") or (session_id or "").strip() or "__empty_session__",
        "version": 2,
        "next_topic_id": int(store.get("next_topic_id") or 2),
        "topics": store.get("topics") or {},
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def delete_topic_store(session_id: str) -> None:
    """删除该 session 在 data/web_session_topics 下的多话题文件（.json 与旧版 .jsonl）。

    网页侧 sessions.json 只存侧栏列表与消息；话题路由另存此处。清空/删除会话时应同步调用，否则会留下「孤儿」jsonl/json。
    """
    for p in (_json_path(session_id), _legacy_jsonl_path(session_id)):
        try:
            if os.path.isfile(p):
                os.remove(p)
                logger.info("已删除话题存储: %s", p)
        except OSError as e:
            logger.warning("删除话题存储失败 path=%s err=%s", p, e)


def _sanitize_topic_id(tid: str) -> str:
    t = (tid or "").strip()
    return t if t.isdigit() else "1"


def _topic_history_list(store: Dict[str, Any], topic_id: str) -> List[Dict[str, Any]]:
    tid = _sanitize_topic_id(topic_id)
    t = (store.get("topics") or {}).get(tid)
    if not isinstance(t, dict):
        return []
    h = t.get("history")
    return h if isinstance(h, list) else []


def _ensure_topic_bucket(store: Dict[str, Any], topic_id: str) -> List[Dict[str, Any]]:
    tid = _sanitize_topic_id(topic_id)
    topics = store.setdefault("topics", {})
    if tid not in topics:
        topics[tid] = {"history": []}
    bucket = topics[tid]
    if not isinstance(bucket, dict):
        topics[tid] = {"history": []}
        bucket = topics[tid]
    h = bucket.get("history")
    if not isinstance(h, list):
        h = []
        bucket["history"] = h
    return h


def topic_openai_history(session_id: str, topic_id: str) -> List[Dict[str, Any]]:
    """当前话题下、按时间顺序的 OpenAI 风格 history（由每条 content + response 展开）。"""
    tid = _sanitize_topic_id(topic_id)
    store = load_store(session_id)
    hist = _topic_history_list(store, tid)
    out: List[Dict[str, Any]] = []
    for item in hist:
        if not isinstance(item, dict):
            continue
        c = item.get("content")
        if c is None:
            continue
        out.append({"role": "user", "content": str(c)})
        resp = item.get("response")
        if resp is not None and str(resp).strip():
            out.append({"role": "assistant", "content": str(resp)})
    return out


def _allocate_new_topic_id(store: Dict[str, Any]) -> str:
    topics = store.setdefault("topics", {})
    nums = [int(k) for k in topics if str(k).isdigit()]
    new_num = max(nums + [0]) + 1
    tid = str(new_num)
    topics[tid] = {"history": []}
    nt = int(store.get("next_topic_id") or new_num + 1)
    store["next_topic_id"] = max(nt, new_num + 1)
    return tid


def _fallback_topic_id(summaries: List[dict]) -> str:
    if not summaries:
        return "1"
    best = None
    best_ts = ""
    for s in summaries:
        ts = (s.get("updated_at") or "").strip()
        if ts >= best_ts:
            best_ts = ts
            best = s.get("topic_id")
    if best:
        return str(best)
    return str(summaries[-1]["topic_id"])


def build_router_topic_summaries(session_id: str) -> List[dict]:
    store = load_store(session_id)
    topics = store.get("topics") or {}
    out: List[dict] = []
    for tid in sorted(topics.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
        hist = _topic_history_list(store, tid)
        last_user_preview = ""
        last_assistant_preview = ""
        updated_at = ""
        if hist:
            last = hist[-1]
            if isinstance(last, dict):
                updated_at = str(last.get("ts") or "")
                last_user_preview = str(last.get("content") or "")[:200]
                last_assistant_preview = str(last.get("response") or "")[:200]
        msg_count = 0
        for item in hist:
            if isinstance(item, dict) and item.get("content") is not None:
                msg_count += 1
        out.append(
            {
                "topic_id": tid,
                "message_count": msg_count,
                "last_user_preview": last_user_preview or "（尚无用户消息摘要）",
                "last_assistant_preview": last_assistant_preview or "（尚无助手回复）",
                "updated_at": updated_at,
            }
        )
    return out


def _call_router_llm(user_message: str, summaries: List[dict]) -> dict[str, Any]:
    client = get_simple_client()
    cfg = get_simple_config()
    model = (cfg.get("model") or "").strip()
    if not client or not model:
        raise RuntimeError("未配置 simple 模型，无法进行会话话题路由")
    lines = []
    for s in summaries:
        lines.append(
            f"- 编号 **{s['topic_id']}**：用户侧最近摘要「{s['last_user_preview']}」；"
            f"助手侧最近摘要「{s['last_assistant_preview']}」；累计消息条数={s['message_count']}"
        )
    catalog = "\n".join(lines) if lines else "（无已有话题）"
    user_block = f"""## 已有话题列表
{catalog}

## 当前用户消息
{user_message.strip()}

请严格按系统说明输出唯一 JSON。"""
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": WEB_SESSION_TOPIC_ROUTER_SYSTEM},
            {"role": "user", "content": user_block},
        ],
    )
    token_tracker.record("topics._call_router_llm", resp)
    text = (resp.choices[0].message.content or "").strip()
    return extract_json_from_text(text)


def _parse_router_payload(obj: Any, existing_ids: set[str]) -> Tuple[bool, str | None]:
    if not isinstance(obj, dict):
        return False, None
    open_new = bool(obj.get("open_new_topic"))
    tid_raw = obj.get("topic_id")
    tid = str(tid_raw).strip() if tid_raw is not None else ""
    if open_new:
        return True, None
    if tid.isdigit() and tid in existing_ids:
        return False, tid
    return False, None


def resolve_web_session_topic_id(user_message: str, session_id: str) -> Tuple[str, bool]:
    """
    决定本条用户消息归属的话题编号。

    Returns:
        (topic_id, invoked_llm)
    """
    store = load_store(session_id)
    summaries = build_router_topic_summaries(session_id)
    existing_ids = {s["topic_id"] for s in summaries}

    if not summaries:
        logger.info("Web 会话话题路由：尚无话题，使用 topic_id=1")
        return "1", False

    if len(summaries) == 1 and summaries[0].get("message_count", 0) == 0:
        return str(summaries[0]["topic_id"]), False

    try:
        raw = _call_router_llm(user_message, summaries)
        open_new, tid = _parse_router_payload(raw, existing_ids)
    except Exception:
        logger.exception("Web 会话话题路由失败，回退到最近活跃话题")
        return _fallback_topic_id(summaries), True

    if open_new:
        new_id = _allocate_new_topic_id(store)
        save_store(session_id, store)
        logger.info(
            "Web 会话话题路由：新开 topic_id=%s reason=%r",
            new_id,
            (raw or {}).get("reason_brief") if isinstance(raw, dict) else None,
        )
        return new_id, True

    if tid is not None:
        logger.info(
            "Web 会话话题路由：归入 topic_id=%s reason=%r",
            tid,
            (raw or {}).get("reason_brief") if isinstance(raw, dict) else None,
        )
        return tid, True

    fb = _fallback_topic_id(summaries)
    logger.warning("Web 会话话题路由：模型返回无效，回退 topic_id=%s raw=%r", fb, raw)
    return fb, True


def append_user_for_topic(session_id: str, topic_id: str, content: str) -> None:
    """追加一条用户轮次（response 先为空，供 Plan 中断后再补）。"""
    store = load_store(session_id)
    hist = _ensure_topic_bucket(store, topic_id)
    hist.append(
        {
            "ts": _utc_ts(),
            "message_id": _new_message_id(),
            "message_type": "text",
            "content": content,
            "response": "",
        },
    )
    save_store(session_id, store)


def append_assistant_for_topic(session_id: str, topic_id: str, content: str) -> None:
    """写入当前话题最后一条未填 response 的助手回复；若无则追加一条（仅助手）。"""
    store = load_store(session_id)
    hist = _ensure_topic_bucket(store, topic_id)
    if hist:
        last = hist[-1]
        if isinstance(last, dict) and not (str(last.get("response") or "").strip()):
            last["response"] = content
            save_store(session_id, store)
            return
    hist.append(
        {
            "ts": _utc_ts(),
            "message_id": _new_message_id(),
            "message_type": "text",
            "content": "",
            "response": content,
        },
    )
    save_store(session_id, store)
