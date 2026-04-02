# -*- coding: utf-8 -*-
"""Workflow execution for desktop automation."""

from __future__ import annotations

import time
from typing import Any, Callable

from .app_control import focus_window, launch_app
from .logging_utils import append_jsonl, ensure_run_dir, exception_summary, write_json
from .mouse_keyboard import keyboard_hotkey, keyboard_type, mouse_click, mouse_drag, mouse_move
from .runtime_state import get_abort_flag, set_abort_flag
from .safety import fail, ok, validate_workflow_steps
from .screenshot import take_screenshot
from .target_resolution import open_or_focus_target, resolve_target
from .vision_match import find_image

STEP_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "launch_app": launch_app,
    "focus_window": focus_window,
    "resolve_target": resolve_target,
    "open_or_focus_target": open_or_focus_target,
    "mouse_move": mouse_move,
    "mouse_click": mouse_click,
    "mouse_drag": mouse_drag,
    "keyboard_type": keyboard_type,
    "keyboard_hotkey": keyboard_hotkey,
    "find_image": find_image,
    "take_screenshot": take_screenshot,
}



def abort_workflow() -> dict[str, Any]:
    set_abort_flag(True)
    return ok("Abort flag set for desktop workflows.")



def run_workflow(name: str | None, steps: list[dict[str, Any]], stop_on_error: bool = True, rollback_on_failure: bool = False, take_screenshot_on_error: bool = True) -> dict[str, Any]:
    del rollback_on_failure
    try:
        set_abort_flag(False)
        validate_workflow_steps(steps)
        run_dir = ensure_run_dir("workflow")
        log_path = run_dir / "steps.jsonl"
        step_results: list[dict[str, Any]] = []
        failed_step_index = None
        error_screenshot = None
        strategies_used: list[str] = []
        for index, step in enumerate(steps):
            if get_abort_flag():
                failed_step_index = index
                result = fail("Workflow aborted before executing the step.", index=index)
                step_results.append(result)
                append_jsonl(log_path, {"index": index, "step": step, "result": result})
                break
            action = str(step.get("action"))
            params = dict(step.get("params") or {})
            step_started_at = time.time()
            if action == "sleep":
                duration_ms = int(params.get("duration_ms", 1000))
                time.sleep(max(duration_ms / 1000.0, 0))
                result = ok("Sleep finished.", duration_ms=duration_ms)
            else:
                handler = STEP_HANDLERS.get(action)
                if handler is None:
                    result = fail("Unsupported workflow action.", action=action)
                else:
                    result = handler(**params)
            result["step_action"] = action
            result["elapsed_ms"] = int((time.time() - step_started_at) * 1000)
            if result.get("strategy_used"):
                strategies_used.extend([str(item) for item in (result.get("strategy_used") or [])])
            step_results.append(result)
            append_jsonl(log_path, {"index": index, "step": step, "result": result})
            if not result.get("ok"):
                failed_step_index = index
                if take_screenshot_on_error:
                    shot = take_screenshot(mode="screen", save_name=f"workflow_error_{index}.png")
                    if shot.get("ok"):
                        error_screenshot = shot.get("path")
                if stop_on_error:
                    break
        summary = {
            "ok": failed_step_index is None,
            "workflow_name": name,
            "step_results": step_results,
            "failed_step_index": failed_step_index,
            "log_path": str(log_path),
            "error_screenshot": error_screenshot,
            "strategy_used": sorted(set(strategies_used)),
        }
        write_json(run_dir / "summary.json", summary)
        return summary
    except Exception as exc:
        return fail("Failed to run workflow.", **exception_summary(exc))
