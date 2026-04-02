# -*- coding: utf-8 -*-
"""Session/page state for browser_automation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Dict, Tuple


@dataclass
class SessionState:
    playwright: Any
    browser: Any
    context: Any
    pages: Dict[str, Any]


_SESSIONS: Dict[str, SessionState] = {}
_PAGE_INDEX: Dict[str, Tuple[str, Any]] = {}


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def register_session(playwright: Any, browser: Any, context: Any) -> str:
    session_id = new_id("sess")
    _SESSIONS[session_id] = SessionState(playwright=playwright, browser=browser, context=context, pages={})
    return session_id


def get_session(session_id: str) -> SessionState:
    session = _SESSIONS.get(session_id)
    if not session:
        raise ValueError("session_id 不存在")
    return session


def has_session(session_id: str) -> bool:
    return session_id in _SESSIONS


def register_page(session_id: str, page: Any) -> str:
    session = get_session(session_id)
    page_id = new_id("page")
    session.pages[page_id] = page
    _PAGE_INDEX[page_id] = (session_id, page)
    return page_id


def get_page(page_id: str) -> Tuple[str, Any]:
    item = _PAGE_INDEX.get(page_id)
    if not item:
        raise ValueError("invalid or unknown page_id")
    return item


def pop_session(session_id: str) -> SessionState | None:
    session = _SESSIONS.pop(session_id, None)
    if not session:
        return None
    for page_id in list(session.pages.keys()):
        _PAGE_INDEX.pop(page_id, None)
    return session
