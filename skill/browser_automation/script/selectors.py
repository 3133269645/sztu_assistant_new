# -*- coding: utf-8 -*-
"""Locator helpers for Playwright selectors."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


SIDE_HINT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "right": ("right", "右", "右侧", "右边", "右栏", "右半区", "右半边"),
    "left": ("left", "左", "左侧", "左边", "左栏", "左半区", "左半边"),
    "top": ("top", "上", "上方", "顶部"),
    "bottom": ("bottom", "下", "下方", "底部"),
}


SEMANTIC_TEXT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "新币": ("新币", "New Listings", "New Listing", "New Coins", "新上币", "最新上币", "新币专区"),
    "新闻": ("新闻", "News", "资讯", "快讯"),
    "排行榜": ("排行榜", "排行", "Top", "Ranking", "Leaderboard"),
}


@dataclass
class LocatorAttempt:
    strategy: str
    selector_type: str
    selector: Optional[str] = None
    role: Optional[str] = None
    name: Optional[str] = None
    exact: bool = False
    side_hint: Optional[str] = None
    source: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "strategy": self.strategy,
            "selector_type": self.selector_type,
            "exact": bool(self.exact),
        }
        if self.selector is not None:
            data["selector"] = self.selector
        if self.role is not None:
            data["role"] = self.role
        if self.name is not None:
            data["name"] = self.name
        if self.side_hint is not None:
            data["side_hint"] = self.side_hint
        if self.source is not None:
            data["source"] = self.source
        return data


def normalize_selector_type(selector_type: str) -> str:
    normalized = (selector_type or "css").strip().lower()
    if normalized in {"css", "xpath", "text", "role"}:
        return normalized
    raise ValueError("selector_type must be css, xpath, text, or role")


def _clean_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _dedupe(items: Sequence[str]) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for item in items:
        text = _clean_text(item)
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(text)
    return ordered


def _detect_side_hint(*values: Optional[str]) -> Optional[str]:
    merged = " ".join(filter(None, (_clean_text(v) for v in values))).casefold()
    if not merged:
        return None
    for canonical, aliases in SIDE_HINT_ALIASES.items():
        for alias in aliases:
            if alias.casefold() in merged:
                return canonical
    return None


def _strip_side_phrases(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    result = text
    patterns = [
        r"右侧的?",
        r"右边的?",
        r"左侧的?",
        r"左边的?",
        r"顶部的?",
        r"上方的?",
        r"底部的?",
        r"下方的?",
        r"右栏的?",
        r"左栏的?",
        r"right[-\s]*side",
        r"left[-\s]*side",
        r"on the right",
        r"on the left",
    ]
    for pattern in patterns:
        result = re.sub(pattern, " ", result, flags=re.IGNORECASE)
    result = re.sub(r"\s+", " ", result).strip(" -_，,。.;；:：")
    return result or None


def _semantic_aliases(text: Optional[str]) -> List[str]:
    cleaned = _clean_text(text)
    if not cleaned:
        return []
    candidates = [cleaned]
    lowered = cleaned.casefold()
    for key, aliases in SEMANTIC_TEXT_ALIASES.items():
        if key.casefold() in lowered or any(alias.casefold() in lowered for alias in aliases):
            candidates.extend(aliases)
    stripped = _strip_side_phrases(cleaned)
    if stripped and stripped.casefold() != lowered:
        candidates.append(stripped)
    return _dedupe(candidates)


def normalize_locator_request(
    *,
    selector_type: str,
    selector: Optional[str],
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
) -> Dict[str, Any]:
    normalized_type = normalize_selector_type(selector_type)
    normalized_selector = _clean_text(selector)
    normalized_role = _clean_text(role)
    normalized_name = _clean_text(name)
    side_hint = _detect_side_hint(normalized_selector, normalized_name)
    text_candidates = _dedupe(
        _semantic_aliases(normalized_name)
        + _semantic_aliases(normalized_selector)
    )
    role_name_candidates = _dedupe(_semantic_aliases(normalized_name) + _semantic_aliases(normalized_selector))
    has_any_signal = any([normalized_selector, normalized_role, normalized_name, text_candidates])
    return {
        "selector_type": normalized_type,
        "selector": normalized_selector,
        "exact": bool(exact),
        "role": normalized_role,
        "name": normalized_name,
        "side_hint": side_hint,
        "text_candidates": text_candidates,
        "role_name_candidates": role_name_candidates,
        "has_any_signal": has_any_signal,
        "selector_was_empty": selector is not None and normalized_selector is None,
    }


def generate_locator_attempts(
    *,
    selector_type: str,
    selector: Optional[str],
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
) -> List[LocatorAttempt]:
    normalized = normalize_locator_request(
        selector_type=selector_type,
        selector=selector,
        exact=exact,
        role=role,
        name=name,
    )
    attempts: List[LocatorAttempt] = []
    side_hint = normalized["side_hint"]
    normalized_type = normalized["selector_type"]
    normalized_selector = normalized["selector"]
    normalized_role = normalized["role"]
    normalized_name = normalized["name"]

    if normalized_type in {"css", "xpath"} and normalized_selector:
        attempts.append(
            LocatorAttempt(
                strategy="explicit_selector",
                selector_type=normalized_type,
                selector=normalized_selector,
                exact=bool(exact),
                side_hint=side_hint,
            )
        )
    elif normalized_type == "text" and normalized_selector:
        attempts.append(
            LocatorAttempt(
                strategy="explicit_text",
                selector_type="text",
                selector=normalized_selector,
                exact=bool(exact),
                side_hint=side_hint,
            )
        )
    elif normalized_type == "role" and normalized_role:
        attempts.append(
            LocatorAttempt(
                strategy="explicit_role",
                selector_type="role",
                role=normalized_role,
                name=normalized_name,
                exact=bool(exact),
                side_hint=side_hint,
            )
        )

    for candidate in normalized["text_candidates"]:
        attempts.append(
            LocatorAttempt(
                strategy="text_candidate_exact",
                selector_type="text",
                selector=candidate,
                exact=True,
                side_hint=side_hint,
                source="text_candidates",
            )
        )
        attempts.append(
            LocatorAttempt(
                strategy="text_candidate_partial",
                selector_type="text",
                selector=candidate,
                exact=False,
                side_hint=side_hint,
                source="text_candidates",
            )
        )

    if normalized_role:
        role_names = normalized["role_name_candidates"] or ([normalized_name] if normalized_name else [])
        if role_names:
            for candidate in role_names:
                attempts.append(
                    LocatorAttempt(
                        strategy="role_name_candidate",
                        selector_type="role",
                        role=normalized_role,
                        name=candidate,
                        exact=False,
                        side_hint=side_hint,
                        source="role_name_candidates",
                    )
                )
        else:
            attempts.append(
                LocatorAttempt(
                    strategy="role_only",
                    selector_type="role",
                    role=normalized_role,
                    name=None,
                    exact=False,
                    side_hint=side_hint,
                )
            )

    deduped: List[LocatorAttempt] = []
    seen = set()
    for attempt in attempts:
        key = (
            attempt.strategy,
            attempt.selector_type,
            attempt.selector,
            attempt.role,
            attempt.name,
            attempt.exact,
            attempt.side_hint,
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(attempt)
    return deduped


def build_locator_from_attempt(page: Any, attempt: LocatorAttempt) -> Any:
    if attempt.selector_type == "css":
        if not attempt.selector:
            raise ValueError("css selector is empty after normalization")
        return page.locator(attempt.selector)
    if attempt.selector_type == "xpath":
        if not attempt.selector:
            raise ValueError("xpath selector is empty after normalization")
        return page.locator(f"xpath={attempt.selector}")
    if attempt.selector_type == "text":
        if not attempt.selector:
            raise ValueError("text selector is empty after normalization")
        return page.get_by_text(attempt.selector, exact=bool(attempt.exact))
    if attempt.selector_type == "role":
        if not attempt.role:
            raise ValueError("when selector_type=role, role is required")
        return page.get_by_role(attempt.role, name=attempt.name, exact=bool(attempt.exact))
    raise ValueError(f"unsupported selector_type: {attempt.selector_type}")


def build_locator(
    page: Any,
    *,
    selector_type: str,
    selector: Optional[str],
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
) -> Any:
    attempts = generate_locator_attempts(
        selector_type=selector_type,
        selector=selector,
        exact=exact,
        role=role,
        name=name,
    )
    if not attempts:
        normalized = normalize_locator_request(
            selector_type=selector_type,
            selector=selector,
            exact=exact,
            role=role,
            name=name,
        )
        raise ValueError(
            "No usable locator input after normalization. Provide at least one of selector / role / name, "
            f"or a text-like target. selector_type={normalized['selector_type']}, selector_empty={normalized['selector_was_empty']}"
        )
    return build_locator_from_attempt(page, attempts[0])


def first_bbox_and_text(locator: Any, timeout_ms: int) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[bool]]:
    try:
        locator.first.wait_for(state="attached", timeout=timeout_ms)
    except Exception:
        return None, None, None
    bbox = None
    text = None
    visible = None
    try:
        raw_bbox = locator.first.bounding_box()
        if raw_bbox:
            bbox = {
                "x": raw_bbox["x"],
                "y": raw_bbox["y"],
                "width": raw_bbox["width"],
                "height": raw_bbox["height"],
            }
    except Exception:
        pass
    try:
        text = locator.first.inner_text(timeout=timeout_ms)
        text = re.sub(r"\s+", " ", text).strip()
        if text and len(text) > 200:
            text = text[:200] + "..."
    except Exception:
        pass
    try:
        visible = locator.first.is_visible()
    except Exception:
        pass
    return bbox, text, visible
