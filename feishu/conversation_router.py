# =============================================================================
# 飞书子会话路由：用「简单任务」模型判定当前用户消息属于哪个 thread_id（1、2、3…）
# =============================================================================

from __future__ import annotations

import logging
from typing import Any

from Config.api_key_config import get_simple_client, get_simple_config
from General_functions.utils import extract_json_from_text
from token_consume import token_tracker

from feishu.chat_manager import (
    allocate_new_thread,
    build_router_thread_summaries,
    ensure_seed_thread_if_vacuum,
)

logger = logging.getLogger(__name__)

FEISHU_THREAD_ROUTER_SYSTEM = """你是飞书聊天里「多话题会话」的路由器。同一飞书聊天里可以同时存在多个独立话题（子会话），每个子会话有一个数字编号：1、2、3…（字符串形式）。

你的任务：根据「当前用户这句话」、「已有子会话摘要」，以及（若下方给出）**上一轮对话所在子会话**的系统编号，判断应归入哪一个子会话，或是否应**开启新子会话**。

---
## 判定原则（按优先级）

1. **延续当前话题**  
   若用户在继续同一主题（追问、补充、纠正、请展开、同一代码/作业/课程名的后续），应归入**最相关**的那个已有编号。

2. **指代与省略**  
   「再来一遍」「上面那个」「刚才说的」「结果呢」「继续」「还有吗」「翻译成英文」等，若无明显换题，默认归入**最近仍在讨论**、且语义上最接得上的一句所在子会话（通常对应 `updated_at` 较新且预览相关的编号）。

2.5 **隐式承接（无独立新主题）**  
   若用户本句**不能单独构成完整新话题**（未出现新的课程/作业/文件/领域等独立对象），而是**承接上一轮的下一步**——包括带「那/就/再」等衔接的**操作型短句**（如「那你帮我点一下开始」「帮我点一下」「再看看」「再试一次」「翻译一下」「好的」「继续」等），**或**几乎不含指代词、但明显是**顺着上一句任务的指令**：  
   - **默认归入**用户消息块中给出的 **「上一轮对话所在子会话」编号**（与系统按各子会话最后活动时间推断的「最近活跃」一致）；  
   - **不要**仅因句子短、像「随口一句」或缺少「这/那/它」等指代词就 **open_new_thread**，也不要误选**语义较远**的旧子会话；  
   - 仅当用户**明显换题**、提出与所有摘要均不搭界的新问题，或**明确**要求新对话时，再新开子会话或选其它编号。

3. **显式新话题**  
   若用户明显开始全新主题（与所有摘要均不相关），或明确说「新对话」「换个问题」「另起一行」「不管刚才的」「重新问」等，应 **open_new_thread: true**。

4. **附件**  
   若用户消息仅表示发送了图片/文件，且无法判断归属：  
   - 若某子会话正在讨论需要上传材料的内容，可归入该会话；  
   - 否则可 **open_new_thread: true** 或归入**消息数最多、最近活跃**的会话（二选一时在 JSON 里用 `thread_id` 标明，并在 `reason_brief` 写一句理由）。

5. **多会话并列**  
   若已有多个子会话摘要，必须对比后选**一个**最匹配的 `thread_id`；不可合并两个编号。  
   当若干子会话在字面上「都有点像」时，**优先**与 **「上一轮对话所在子会话」** 一致，除非当前句明确指向另一话题。

6. **禁止臆造编号**  
   `thread_id` 必须是下方列表中出现的编号之一，**除非** `open_new_thread` 为 true（此时不要填虚构的旧编号）。

---
## 输出格式（极其重要）

只输出一个 JSON 对象，不要 markdown 代码块以外的文字。字段如下：

- `open_new_thread`（boolean）：为 true 表示应新建子会话（下一个可用编号由系统分配，你**不要**猜数字）。
- `thread_id`（string）：当 `open_new_thread` 为 false 时，填 `"1"`、`"2"` 等**已有**编号。
- `reason_brief`（string）：10～40 字内中文，简述判断依据（便于排错）。

示例（延续）：
{"open_new_thread":false,"thread_id":"2","reason_brief":"用户追问同一段代码的输出，与会话2一致"}

示例（隐式承接、归入上一轮子会话）：
{"open_new_thread":false,"thread_id":"2","reason_brief":"短句操作指令，承接上一轮，归入最近活跃会话2"}

示例（新话题）：
{"open_new_thread":true,"thread_id":"","reason_brief":"用户改为询问完全不同的选课政策，应新开话题"}
"""


def _fallback_thread_id(store: dict) -> str:
    """模型失败或配置缺失时：选 meta.updated_at 最新的 thread，否则取最大数字编号。"""
    threads = store.get("threads") or {}
    if not threads:
        ensure_seed_thread_if_vacuum(store)
        return "1"
    meta = store.get("thread_meta") or {}
    best_tid: str | None = None
    best_ts = ""
    for tid in threads:
        ts = (meta.get(tid) or {}).get("updated_at") or ""
        if ts >= best_ts:
            best_ts = ts
            best_tid = tid
    if best_tid:
        return best_tid
    numeric = [int(t) for t in threads if str(t).isdigit()]
    return str(max(numeric)) if numeric else "1"


def _call_router_llm(
    user_message: str, summaries: list[dict], last_active_thread_id: str
) -> dict[str, Any]:
    client = get_simple_client()
    cfg = get_simple_config()
    model = (cfg.get("model") or "").strip()
    if not client or not model:
        raise RuntimeError("未配置 simple 模型，无法进行飞书子会话路由")
    lines = []
    for s in summaries:
        lines.append(
            f"- 编号 **{s['thread_id']}**：用户侧最近摘要「{s['last_user_preview']}」；"
            f"助手侧最近摘要「{s['last_assistant_preview']}」；累计消息条数={s['message_count']}"
        )
    catalog = "\n".join(lines) if lines else "（无已有子会话，不应出现）"
    user_block = f"""## 已有子会话列表
{catalog}

## 当前用户消息
{user_message.strip()}

请严格按系统说明输出唯一 JSON。"""
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": FEISHU_THREAD_ROUTER_SYSTEM},
            {"role": "user", "content": user_block},
        ],
    )
    token_tracker.record("feishu.conversation_router._call_router_llm", resp)
    text = (resp.choices[0].message.content or "").strip()
    return extract_json_from_text(text)


def _parse_router_payload(obj: Any, existing_ids: set[str]) -> tuple[bool, str | None]:
    if not isinstance(obj, dict):
        return False, None
    open_new = bool(obj.get("open_new_thread"))
    tid_raw = obj.get("thread_id")
    tid = str(tid_raw).strip() if tid_raw is not None else ""
    if open_new:
        return True, None
    if tid.isdigit() and tid in existing_ids:
        return False, tid
    return False, None


def resolve_feishu_thread_id(user_message: str, store: dict) -> tuple[str, bool]:
    """
    决定本条飞书消息应写入哪个 thread_id。

    Returns:
        (thread_id, invoked_llm) — invoked_llm 表示是否调用了路由模型。

    副作用：
        可能向 store 中新增 thread（allocate_new_thread）；调用方须在落库前
        `save_messages_store(chat_type, chat_id, store)`（或在随后 append 前保存）。

    注意：本函数不读写磁盘。
    """
    ensure_seed_thread_if_vacuum(store)
    summaries = build_router_thread_summaries(store)
    existing_ids = {s["thread_id"] for s in summaries}

    if len(summaries) == 1 and summaries[0].get("message_count", 0) == 0:
        return str(summaries[0]["thread_id"]), False

    last_active = _fallback_thread_id(store)
    try:
        raw = _call_router_llm(user_message, summaries, last_active)
        open_new, tid = _parse_router_payload(raw, existing_ids)
    except Exception:
        logger.exception("飞书子会话路由模型调用或解析失败，回退到最近活跃 thread")
        return _fallback_thread_id(store), True

    if open_new:
        new_id = allocate_new_thread(store)
        logger.info("飞书子会话路由：新开 thread_id=%s reason=%r", new_id, (raw or {}).get("reason_brief"))
        return new_id, True

    if tid is not None:
        logger.info(
            "飞书子会话路由：归入 thread_id=%s reason=%r",
            tid,
            (raw or {}).get("reason_brief") if isinstance(raw, dict) else None,
        )
        return tid, True

    fb = _fallback_thread_id(store)
    logger.warning("飞书子会话路由：模型返回无效，回退 thread_id=%s raw=%r", fb, raw)
    return fb, True
