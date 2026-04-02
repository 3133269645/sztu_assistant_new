# -*- coding: utf-8 -*-
"""Text normalization, fuzzy matching, and candidate ranking for desktop automation."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

try:
    from rapidfuzz import fuzz
except Exception:  # pragma: no cover
    fuzz = None

_APP_ALIASES: dict[str, tuple[str, ...]] = {
    "wechat": ("wechat", "weixin", "微信"),
    "explorer": ("explorer", "file explorer", "windows explorer", "资源管理器", "文件资源管理器", "此电脑"),
    "notepad": ("notepad", "记事本"),
    "paint": ("paint", "mspaint", "画图"),
    "calculator": ("calculator", "calc", "计算器"),
    "chrome": ("chrome", "google chrome", "谷歌浏览器"),
    "edge": ("edge", "microsoft edge", "浏览器", "edge浏览器"),
    "firefox": ("firefox", "mozilla firefox", "火狐", "火狐浏览器"),
}

DEFAULT_EFFECTIVE_SCORE_THRESHOLD = 0.3
DEFAULT_HIGH_CONFIDENCE_SCORE_THRESHOLD = 0.86
DEFAULT_AMBIGUITY_GAP_THRESHOLD = 0.08


def normalize_text(value: str | None) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("\u3000", " ")
    text = re.sub(r"\s+", " ", text)
    return text



def simplify_text(value: str | None) -> str:
    text = normalize_text(value)
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE)



def split_extension(value: str | None) -> tuple[str, str]:
    text = str(value or "").strip()
    if "." not in text:
        return text, ""
    head, tail = text.rsplit(".", 1)
    return head, tail.lower()



def alias_keys_for_target(value: str | None) -> set[str]:
    normalized = normalize_text(value)
    simplified = simplify_text(value)
    aliases = {normalized, simplified}
    for canonical, variants in _APP_ALIASES.items():
        variant_keys = {normalize_text(item) for item in variants} | {simplify_text(item) for item in variants}
        if normalized in variant_keys or simplified in variant_keys:
            aliases.add(canonical)
            aliases |= variant_keys
    return {item for item in aliases if item}



def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if fuzz is not None:
        try:
            return float(fuzz.ratio(a, b)) / 100.0
        except Exception:
            pass
    return SequenceMatcher(None, a, b).ratio()



def score_text_match(target: str | None, candidate: str | None, candidate_type: str | None = None, context_bonus: float = 0.0) -> dict[str, Any]:
    raw_target = str(target or "")
    raw_candidate = str(candidate or "")
    norm_target = normalize_text(raw_target)
    norm_candidate = normalize_text(raw_candidate)
    simple_target = simplify_text(raw_target)
    simple_candidate = simplify_text(raw_candidate)
    target_stem, target_ext = split_extension(raw_target)
    candidate_stem, candidate_ext = split_extension(raw_candidate)
    reasons: list[str] = []
    score = 0.0

    alias_keys = alias_keys_for_target(raw_target)
    if raw_target and raw_candidate and raw_target == raw_candidate:
        score = max(score, 1.0)
        reasons.append("exact")
    if norm_target and norm_target == norm_candidate:
        score = max(score, 0.98)
        reasons.append("normalized_exact")
    if simple_target and simple_target == simple_candidate:
        score = max(score, 0.96)
        reasons.append("simplified_exact")
    if norm_candidate in alias_keys or simple_candidate in alias_keys:
        score = max(score, 0.95)
        reasons.append("alias_match")
    if norm_target and norm_target in norm_candidate:
        score = max(score, 0.9 if len(norm_target) >= 4 else 0.84)
        reasons.append("contains_target")
    if simple_target and simple_target in simple_candidate:
        score = max(score, 0.88)
        reasons.append("contains_simplified")
    if target_stem and candidate_stem:
        stem_ratio = _ratio(simplify_text(target_stem), simplify_text(candidate_stem))
        if stem_ratio >= 0.82:
            score = max(score, min(0.92, 0.72 + stem_ratio * 0.2))
            reasons.append("stem_fuzzy")
    ratio = _ratio(simple_target or norm_target, simple_candidate or norm_candidate)
    if ratio >= 0.78:
        score = max(score, min(0.89, 0.55 + ratio * 0.35))
        reasons.append("fuzzy")
    if target_ext and candidate_ext and target_ext == candidate_ext:
        score += 0.02
        reasons.append("extension_match")
    if candidate_type == "application":
        score += 0.02
    elif candidate_type in {"file", "folder", "desktop_icon", "taskbar_item", "start_menu_item"}:
        score += 0.01
    score += max(min(float(context_bonus or 0.0), 0.08), -0.08)
    return {
        "target": raw_target,
        "candidate": raw_candidate,
        "normalized_target": norm_target,
        "normalized_candidate": norm_candidate,
        "simplified_target": simple_target,
        "simplified_candidate": simple_candidate,
        "score": round(max(min(score, 1.0), 0.0), 4),
        "reasons": sorted(set(reasons)),
        "candidate_type": candidate_type,
    }



def rank_candidates(target: str | None, candidates: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    ranked: list[dict[str, Any]] = []
    for item in candidates:
        label = item.get("name") or item.get("title") or item.get("text") or item.get("label") or ""
        match = score_text_match(target, label, candidate_type=item.get("candidate_type"), context_bonus=float(item.get("context_bonus") or 0.0))
        payload = dict(item)
        payload["match_score"] = match["score"]
        payload["match_reason"] = match["reasons"]
        payload["normalized_name"] = match["normalized_candidate"]
        ranked.append(payload)
    ranked.sort(key=lambda entry: (-float(entry.get("match_score") or 0.0), str(entry.get("name") or entry.get("title") or entry.get("text") or "")))
    return ranked[: max(int(limit), 1)]



def evaluate_candidate_confidence(
    ranked: list[dict[str, Any]],
    *,
    effective_score_threshold: float = DEFAULT_EFFECTIVE_SCORE_THRESHOLD,
    ambiguity_gap_threshold: float = DEFAULT_AMBIGUITY_GAP_THRESHOLD,
) -> dict[str, Any]:
    candidates = list(ranked or [])
    effective_threshold = float(effective_score_threshold)
    ambiguity_gap = float(ambiguity_gap_threshold)
    if not candidates:
        return {
            "matched": None,
            "ambiguous": False,
            "low_confidence": True,
            "reason": "no_candidates",
            "candidates": [],
            "effective_candidates": [],
            "noise_candidates": [],
            "top_score": 0.0,
            "second_score": 0.0,
            "effective_score_threshold": effective_threshold,
            "ambiguity_gap_threshold": ambiguity_gap,
            "filtered_out_count": 0,
        }

    effective_candidates = [item for item in candidates if float(item.get("match_score") or 0.0) >= effective_threshold]
    noise_candidates = [item for item in candidates if float(item.get("match_score") or 0.0) < effective_threshold]
    top = candidates[0]
    top_score = float(top.get("match_score") or 0.0)
    second_score = float(candidates[1].get("match_score") or 0.0) if len(candidates) > 1 else 0.0

    if not effective_candidates:
        return {
            "matched": None,
            "ambiguous": False,
            "low_confidence": True,
            "reason": "no_effective_candidate",
            "candidates": candidates,
            "effective_candidates": [],
            "noise_candidates": noise_candidates,
            "top_score": top_score,
            "second_score": second_score,
            "effective_score_threshold": effective_threshold,
            "ambiguity_gap_threshold": ambiguity_gap,
            "filtered_out_count": len(noise_candidates),
        }

    matched = effective_candidates[0]
    second_effective = effective_candidates[1] if len(effective_candidates) > 1 else None
    ambiguous = False
    reason = "resolved"
    if second_effective is not None:
        top_effective_score = float(matched.get("match_score") or 0.0)
        second_effective_score = float(second_effective.get("match_score") or 0.0)
        ambiguous = abs(top_effective_score - second_effective_score) < ambiguity_gap
        if ambiguous:
            matched = None
            reason = "ambiguous_candidates"
    return {
        "matched": matched,
        "ambiguous": ambiguous,
        "low_confidence": False,
        "reason": reason,
        "candidates": effective_candidates if effective_candidates else candidates,
        "effective_candidates": effective_candidates,
        "noise_candidates": noise_candidates,
        "top_score": float(effective_candidates[0].get("match_score") or 0.0),
        "second_score": float(effective_candidates[1].get("match_score") or 0.0) if len(effective_candidates) > 1 else 0.0,
        "effective_score_threshold": effective_threshold,
        "ambiguity_gap_threshold": ambiguity_gap,
        "filtered_out_count": len(noise_candidates),
    }



def disambiguate_candidates(ranked: list[dict[str, Any]], threshold: float = DEFAULT_AMBIGUITY_GAP_THRESHOLD) -> dict[str, Any]:
    return evaluate_candidate_confidence(ranked, ambiguity_gap_threshold=threshold)
