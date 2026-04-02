# =============================================================================
# Token 消耗追踪模块
# =============================================================================
#
# 统一管理项目中所有模型 API 调用的 Token 消耗统计与日志记录。
#
# 用法：
#   from token_consume import token_tracker
#
#   response = client.chat.completions.create(...)
#   token_tracker.record("call_openai_simple", response)
#
#   token_tracker.print_summary()            # 打印全局摘要
#   token_tracker.print_session_summary(sid) # 打印某次会话的摘要
# =============================================================================

from token_consume.tracker import TokenTracker, get_tracker

token_tracker: TokenTracker = get_tracker()

__all__ = ["token_tracker", "TokenTracker", "get_tracker"]
