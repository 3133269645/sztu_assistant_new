# -*- coding: utf-8 -*-
"""Unified target resolution for desktop applications, windows, and visible scene elements."""

from __future__ import annotations

from typing import Any

from .action_verifier import verify_window_target
from .app_control import _list_windows_raw, _window_to_payload, focus_window, launch_app
from .logging_utils import exception_summary
from .ocr_perception import extract_text_candidates, ocr_available
from .runtime_state import get_config
from .screenshot import take_screenshot
from .text_matching import evaluate_candidate_confidence, rank_candidates
from .window_perception import analyze_desktop_scene

_APP_LAUNCH_COMMANDS: dict[str, str] = {
    "wechat": "wechat.exe",
    "weixin": "weixin.exe",
    "notepad": "notepad.exe",
    "记事本": "notepad.exe",
    "calculator": "calc.exe",
    "计算器": "calc.exe",
    "paint": "mspaint.exe",
    "画图": "mspaint.exe",
    "explorer": "explorer.exe",
    "资源管理器": "explorer.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "firefox": "firefox.exe",
}


def _window_candidates() -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for window in _list_windows_raw():
        payload = _window_to_payload(window)
        payload.update(
            {
                "name": payload.get("title"),
                "candidate_type": "application",
                "strategy": "window_api",
                "context_bonus": 0.03 if payload.get("is_active") else 0.0,
            }
        )
        candidates.append(payload)
    return candidates



def _scene_candidates(scene: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    active = scene.get("active_window") or {}
    if active:
        candidates.append(
            {
                "name": active.get("title") or "",
                "candidate_type": "application",
                "strategy": "active_window",
                "context_bonus": 0.04,
                "window": active,
            }
        )
    taskbar = ((scene.get("regions") or {}).get("taskbar") or {})
    if taskbar:
        candidates.append(
            {
                "name": "taskbar",
                "candidate_type": "taskbar_item",
                "strategy": "scene_region",
                "context_bonus": 0.01,
                "bounds": taskbar,
            }
        )
    return candidates



def _ocr_candidates() -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    screenshot = take_screenshot(mode="screen", save_name="target_resolution_ocr.png")
    if not screenshot.get("ok"):
        return [], screenshot
    ocr_result = extract_text_candidates(screenshot.get("path"))
    candidates: list[dict[str, Any]] = []
    for item in ocr_result.get("candidates") or []:
        candidates.append(
            {
                "name": item.get("text"),
                "text": item.get("text"),
                "candidate_type": "ocr_text",
                "strategy": "ocr",
                "context_bonus": 0.0,
                "bbox": item.get("bbox"),
                "ocr_confidence": item.get("confidence"),
            }
        )
    return candidates, {"screenshot": screenshot, "ocr": ocr_result}



def resolve_target(target_name: str, target_type: str = "any", include_ocr: bool | None = None, limit: int = 5) -> dict[str, Any]:
    try:
        scene = analyze_desktop_scene(include_candidates=True, limit=10)
        candidates: list[dict[str, Any]] = []
        strategies: list[str] = []
        config = get_config()
        effective_threshold = float(config.get("target_match_threshold") or 0.3)
        ambiguity_gap_threshold = float(config.get("target_ambiguity_gap_threshold") or 0.08)

        window_candidates = _window_candidates()
        candidates.extend(window_candidates)
        strategies.append("window_api")

        if scene.get("ok"):
            candidates.extend(_scene_candidates(scene))
            strategies.append("scene_analysis")

        should_use_ocr = ocr_available() if include_ocr is None else bool(include_ocr)
        ocr_debug = None
        if should_use_ocr:
            ocr_candidates, ocr_debug = _ocr_candidates()
            candidates.extend(ocr_candidates)
            strategies.append("ocr")
        ranked = rank_candidates(target_name, candidates, limit=max(int(limit), 1))
        confidence = evaluate_candidate_confidence(
            ranked,
            effective_score_threshold=effective_threshold,
            ambiguity_gap_threshold=ambiguity_gap_threshold,
        )
        matched = confidence.get("matched")
        low_confidence = bool(confidence.get("low_confidence"))
        ambiguous = bool(confidence.get("ambiguous"))
        if matched is not None:
            message = "Target resolved."
        elif low_confidence:
            message = "No effective target candidate was found."
        elif ambiguous:
            message = "Multiple high-confidence candidates remain ambiguous."
        else:
            message = "No unambiguous target was resolved."
        return {
            "ok": matched is not None,
            "message": message,
            "target_name": target_name,
            "target_type": target_type,
            "matched_target": matched,
            "candidates": confidence.get("candidates") or [],
            "effective_candidates": confidence.get("effective_candidates") or [],
            "noise_candidates": confidence.get("noise_candidates") or [],
            "ambiguous": ambiguous,
            "low_confidence": low_confidence,
            "failure_reason": None if matched is not None else confidence.get("reason"),
            "top_score": confidence.get("top_score"),
            "second_score": confidence.get("second_score"),
            "effective_score_threshold": confidence.get("effective_score_threshold"),
            "ambiguity_gap_threshold": confidence.get("ambiguity_gap_threshold"),
            "filtered_out_count": confidence.get("filtered_out_count"),
            "strategy_used": strategies,
            "match_reason": (matched or {}).get("match_reason"),
            "scene": scene,
            "ocr_debug": ocr_debug,
        }
    except Exception as exc:
        return {"ok": False, "message": "Failed to resolve target.", **exception_summary(exc)}



def open_or_focus_target(target_name: str, target_type: str = "application", timeout_ms: int | None = None, allow_launch: bool = True) -> dict[str, Any]:
    resolution = resolve_target(target_name=target_name, target_type=target_type, include_ocr=False, limit=5)
    matched = resolution.get("matched_target")
    timeout_ms = int(timeout_ms or get_config().get("default_timeout_ms") or 10000)
    if matched and matched.get("candidate_type") == "application":
        focus = focus_window(title=matched.get("title") or matched.get("name"), title_contains=matched.get("name"), timeout_ms=timeout_ms)
        verification = verify_window_target(target_name=target_name, timeout_ms=min(timeout_ms, 3000))
        return {
            "ok": bool(focus.get("ok")) and bool(verification.get("verified")),
            "message": "Target focused." if focus.get("ok") else "Target focus failed.",
            "matched_target": matched,
            "candidates": resolution.get("candidates"),
            "match_reason": matched.get("match_reason") if matched else None,
            "strategy_used": ["resolve", "focus_window", "verify_window_target"],
            "verification": verification,
            "retry_count": 0,
            "timeout_hit": not verification.get("verified"),
            "focus_result": focus,
        }
    if allow_launch:
        command = _APP_LAUNCH_COMMANDS.get(target_name.strip().lower()) or _APP_LAUNCH_COMMANDS.get(target_name.strip())
        if command:
            launch = launch_app(command=command, wait_for_window=True, window_title=target_name, timeout_ms=timeout_ms)
            verification = verify_window_target(target_name=target_name, timeout_ms=min(timeout_ms, 4000))
            return {
                "ok": bool(launch.get("ok")) and bool(verification.get("verified")),
                "message": "Target launched." if launch.get("ok") else "Target launch failed.",
                "matched_target": matched,
                "candidates": resolution.get("candidates"),
                "match_reason": "launch_fallback",
                "strategy_used": ["resolve", "launch_fallback", "verify_window_target"],
                "verification": verification,
                "retry_count": 1,
                "timeout_hit": not verification.get("verified"),
                "launch_result": launch,
            }
    return {
        "ok": False,
        "message": "Target could not be focused or launched.",
        "matched_target": matched,
        "candidates": resolution.get("candidates"),
        "match_reason": resolution.get("match_reason"),
        "strategy_used": ["resolve"],
        "verification": None,
        "retry_count": 0,
        "timeout_hit": False,
    }
