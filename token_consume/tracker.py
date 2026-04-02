# =============================================================================
# TokenTracker：线程安全的全局 Token 消耗追踪器
# =============================================================================
#
# 记录每次模型 API 调用的 prompt_tokens / completion_tokens / total_tokens，
# 支持按 session_id 分组统计，并在每次调用后立即写入日志。
# =============================================================================

from __future__ import annotations

import contextvars
import threading
import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from Logs.logs import setup_logging

from . import session_token_store

logger = setup_logging("token_consume")

_current_session: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "token_consume_session", default=None
)

# 每个对话会话最多保留的轮次数（与 session_token_store 一致）
MAX_WEB_RUN_HISTORY = 200


def format_agent_label(caller: str) -> str:
    """
    将 token 记录里的 caller 转成可读「角色/模块」说明，便于前端展示。
    """
    c = (caller or "").strip()
    if not c:
        return "unknown"
    if c.startswith("Run."):
        rest = c[4:]
        return f"主 Agent · {rest}"
    if c.startswith("skill."):
        segs = c.split(".")
        return f"Skill · {segs[1]}" if len(segs) > 1 else f"Skill · {c}"
    head = c.split(".")[0]
    sub_map = {
        "campus_info": "校园信息",
        "student_service": "学生服务",
        "doc_assistant": "文档助手",
        "diagram_agent": "图表",
        "skill_constructor": "Skill 构建",
    }
    if head in sub_map:
        return f"子 Agent · {sub_map[head]}"
    if head == "Tool":
        return f"工具 · {c}"
    if head == "rag":
        return f"知识库 · {c}"
    if head == "feishu":
        return f"飞书 · {c}"
    if head == "topics":
        return f"话题/路由 · {c}"
    return c


# ── 单条记录 ─────────────────────────────────────────────────────────────

@dataclass
class TokenRecord:
    caller: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    call_type: str = "chat"
    session_id: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)


# ── 追踪器 ───────────────────────────────────────────────────────────────

class TokenTracker:
    """
    线程安全的全局 Token 消耗追踪器（单例）。

    典型用法::

        from token_consume import token_tracker

        resp = client.chat.completions.create(...)
        token_tracker.record("call_openai_simple", resp, session_id="abc")
    """

    _instance: Optional["TokenTracker"] = None
    _init_lock = threading.Lock()

    def __new__(cls) -> "TokenTracker":
        with cls._init_lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._records: List[TokenRecord] = []
                inst._session_records: Dict[str, List[TokenRecord]] = defaultdict(list)
                inst._session_started_at: Dict[str, datetime] = {}
                inst._lock = threading.Lock()
                cls._instance = inst
            return cls._instance

    # ── 会话上下文 ──────────────────────────────────────────────────────

    def start_session(self, session_id: Optional[str] = None) -> str:
        """
        开启一个 Token 追踪会话，后续同线程/协程内的 ``record()`` 调用
        会自动关联到该 session。返回 session_id。
        """
        sid = session_id or uuid.uuid4().hex[:12]
        _current_session.set(sid)
        with self._lock:
            self._session_started_at[sid] = datetime.now()
        logger.info("[Token] ▶ 开启会话追踪: %s", sid)
        return sid

    def end_session(self, *, print_summary: bool = True) -> Optional[str]:
        """
        结束当前会话追踪并（可选）打印摘要。返回已结束的 session_id。
        """
        sid = _current_session.get()
        if sid is None:
            return None
        if print_summary:
            self.print_session_summary(sid)
        _current_session.set(None)
        return sid

    @staticmethod
    def current_session_id() -> Optional[str]:
        return _current_session.get()

    # ── 记录 ──────────────────────────────────────────────────────────

    def record(
        self,
        caller: str,
        response: Any,
        *,
        call_type: str = "chat",
        session_id: Optional[str] = None,
    ) -> None:
        """
        从 OpenAI SDK response 中提取 usage 并记录。

        Parameters
        ----------
        caller : str
            调用来源标识，如 ``"Run.call_openai_simple"``。
        response : Any
            ``client.chat.completions.create()`` 或 ``client.embeddings.create()`` 的返回对象。
        call_type : str
            调用类型：``"chat"`` / ``"embedding"`` / ``"audio"``。
        session_id : str | None
            可选的会话 ID；为 None 时自动使用 ``start_session()`` 设置的当前会话。
        """
        usage = getattr(response, "usage", None)
        if usage is None:
            logger.debug("[Token] %s 的 response 无 usage 字段，跳过记录", caller)
            return

        if session_id is None:
            session_id = _current_session.get()

        model = getattr(response, "model", None) or "unknown"
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0
        total_tokens = getattr(usage, "total_tokens", 0) or 0

        rec = TokenRecord(
            caller=caller,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            call_type=call_type,
            session_id=session_id,
        )

        with self._lock:
            self._records.append(rec)
            if session_id:
                self._session_records[session_id].append(rec)

        logger.info(
            "[Token] %-40s | model=%-25s | type=%-9s | prompt=%6d  completion=%6d  total=%6d",
            caller, model, call_type, prompt_tokens, completion_tokens, total_tokens,
        )

    # ── 汇总查询 ──────────────────────────────────────────────────────

    def get_totals(self) -> Dict[str, int]:
        """全局累计 Token 消耗。"""
        with self._lock:
            return self._aggregate(self._records)

    def get_session_totals(self, session_id: str) -> Dict[str, int]:
        """指定 session 的累计 Token 消耗。"""
        with self._lock:
            return self._aggregate(self._session_records.get(session_id, []))

    def get_session_records(self, session_id: str) -> List[TokenRecord]:
        """返回指定 session 的所有记录副本。"""
        with self._lock:
            return list(self._session_records.get(session_id, []))

    def get_breakdown_by_caller(
        self, session_id: Optional[str] = None
    ) -> Dict[str, Dict[str, int]]:
        """按 caller 分组的消耗明细。"""
        with self._lock:
            recs = (
                self._session_records.get(session_id, [])
                if session_id
                else self._records
            )
            groups: Dict[str, List[TokenRecord]] = defaultdict(list)
            for r in recs:
                groups[r.caller].append(r)
            return {k: self._aggregate(v) for k, v in groups.items()}

    def get_breakdown_by_model(
        self, session_id: Optional[str] = None
    ) -> Dict[str, Dict[str, int]]:
        """按 model 分组的消耗明细。"""
        with self._lock:
            recs = (
                self._session_records.get(session_id, [])
                if session_id
                else self._records
            )
            groups: Dict[str, List[TokenRecord]] = defaultdict(list)
            for r in recs:
                groups[r.model].append(r)
            return {k: self._aggregate(v) for k, v in groups.items()}

    # ── 日志打印 ──────────────────────────────────────────────────────

    def print_summary(self, session_id: Optional[str] = None) -> None:
        """将 Token 消耗的完整统计写入日志。"""
        label = f"会话 {session_id}" if session_id else "全局"
        totals = (
            self.get_session_totals(session_id)
            if session_id
            else self.get_totals()
        )
        by_caller = self.get_breakdown_by_caller(session_id)
        by_model = self.get_breakdown_by_model(session_id)

        sep = "==" * 40
        logger.info(sep)
        logger.info("📊 Token 消耗统计（%s）", label)
        logger.info(sep)
        logger.info(
            "  总计  ▸ 调用次数=%d  prompt=%s  completion=%s  total=%s",
            totals["call_count"],
            f"{totals['prompt_tokens']:,}",
            f"{totals['completion_tokens']:,}",
            f"{totals['total_tokens']:,}",
        )
        if by_caller:
            logger.info("  ── 按调用方 ──")
            for name, agg in sorted(by_caller.items()):
                logger.info(
                    "    %-40s  calls=%d  prompt=%s  completion=%s  total=%s",
                    name, agg["call_count"],
                    f"{agg['prompt_tokens']:,}",
                    f"{agg['completion_tokens']:,}",
                    f"{agg['total_tokens']:,}",
                )
        if by_model:
            logger.info("  ── 按模型 ──")
            for name, agg in sorted(by_model.items()):
                logger.info(
                    "    %-25s  calls=%d  prompt=%s  completion=%s  total=%s",
                    name, agg["call_count"],
                    f"{agg['prompt_tokens']:,}",
                    f"{agg['completion_tokens']:,}",
                    f"{agg['total_tokens']:,}",
                )
        logger.info(sep)

    def print_session_summary(self, session_id: str) -> None:
        """打印指定 session 的逐步明细 + 汇总。"""
        records = self.get_session_records(session_id)
        if not records:
            logger.info("[Token] 会话 %s 无任何 Token 记录", session_id)
            return

        sep = "==" * 40
        logger.info(sep)
        logger.info("📊 Token 消耗明细（会话 %s，共 %d 次调用）", session_id, len(records))
        logger.info(sep)
        for i, r in enumerate(records, 1):
            logger.info(
                "  #%-3d  %-40s  model=%-25s  prompt=%6d  completion=%6d  total=%6d  [%s]",
                i, r.caller, r.model,
                r.prompt_tokens, r.completion_tokens, r.total_tokens,
                r.timestamp.strftime("%H:%M:%S"),
            )
        self.print_summary(session_id)

    # ── 清理 ──────────────────────────────────────────────────────────

    def clear_session(self, session_id: str) -> None:
        """清除指定 session 的记录（全局记录保留）。"""
        with self._lock:
            self._session_records.pop(session_id, None)
            self._session_started_at.pop(session_id, None)

    def finalize_web_run(
        self,
        run_id: str,
        *,
        web_session_id: str = "",
        mode: str = "",
        user_preview: str = "",
    ) -> Dict[str, Any]:
        """
        将单次 Web 对话轮次（run_id）的 Token 快照写入环形历史，并清理该 run 的 session 记录。
        供 FastAPI 线程在 run_master_agent 结束后调用。
        """
        with self._lock:
            records = list(self._session_records.get(run_id, []))
            started = self._session_started_at.get(run_id)
        totals = (
            self._aggregate(records)
            if records
            else {
                "call_count": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }
        )
        steps: List[Dict[str, Any]] = []
        for i, r in enumerate(records, 1):
            steps.append(
                {
                    "index": i,
                    "caller": r.caller,
                    "agent_label": format_agent_label(r.caller),
                    "model": r.model,
                    "call_type": r.call_type,
                    "prompt_tokens": r.prompt_tokens,
                    "completion_tokens": r.completion_tokens,
                    "total_tokens": r.total_tokens,
                    "time": r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
        preview = (user_preview or "").strip()
        if len(preview) > 160:
            preview = preview[:160] + "…"
        entry: Dict[str, Any] = {
            "run_id": run_id,
            "web_session_id": web_session_id,
            "mode": mode or "",
            "user_preview": preview,
            "started_at": started.isoformat() if started else None,
            "totals": totals,
            "steps": steps,
        }
        with self._lock:
            self._session_records.pop(run_id, None)
            self._session_started_at.pop(run_id, None)
        if (web_session_id or "").strip():
            try:
                session_token_store.append_run(web_session_id.strip(), entry)
            except Exception:
                logger.exception("写入会话 Token 持久化失败 session=%s", web_session_id)
        return entry

    def get_web_runs_summaries(
        self, chat_session_id: str, limit: int = 50
    ) -> List[Dict[str, Any]]:
        """按对话会话列出轮次摘要（不含 steps）；数据来自磁盘。"""
        return session_token_store.get_summaries_for_session(
            chat_session_id, max(1, min(limit, MAX_WEB_RUN_HISTORY))
        )

    def get_web_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """单条完整快照（含每一步 model / caller）。"""
        return session_token_store.get_run_detail(run_id)

    def delete_chat_session_runs(self, chat_session_id: str) -> None:
        """删除某对话会话的全部 Token 轮次持久化（与会话删除同步）。"""
        session_token_store.delete_chat_session((chat_session_id or "").strip())

    def clear_all_chat_session_runs(self) -> None:
        """清空全部对话的 Token 轮次文件（与清空全部历史同步）。"""
        session_token_store.clear_all()

    def clear_all(self) -> None:
        """清空内存中的全局/追踪记录，并清空全部会话级 Token 快照文件。"""
        with self._lock:
            self._records.clear()
            self._session_records.clear()
            self._session_started_at.clear()
        session_token_store.clear_all()

    # ── 内部 ──────────────────────────────────────────────────────────

    @staticmethod
    def _aggregate(records: List[TokenRecord]) -> Dict[str, int]:
        prompt = sum(r.prompt_tokens for r in records)
        completion = sum(r.completion_tokens for r in records)
        total = sum(r.total_tokens for r in records)
        return {
            "call_count": len(records),
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total,
        }


def get_tracker() -> TokenTracker:
    """获取全局唯一 TokenTracker 实例。"""
    return TokenTracker()
