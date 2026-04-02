# -*- coding: utf-8 -*-
"""Preset desktop actions for desktop automation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .app_control import launch_app
from .platform_guard import ensure_windows
from .safety import fail, ok


def _candidate_paths(env_keys: list[str], suffixes: list[str]) -> list[str]:
    candidates: list[str] = []
    for key in env_keys:
        base = os.environ.get(key)
        if not base:
            continue
        for suffix in suffixes:
            candidates.append(str(Path(base) / suffix))
    return candidates



def _pick_existing_path(candidates: list[str]) -> str | None:
    for item in candidates:
        if item and Path(item).exists():
            return str(Path(item))
    return None



def open_wechat(wait_for_window: bool = True, timeout_ms: int | None = None) -> dict[str, Any]:
    try:
        ensure_windows()
        candidates = [
            os.environ.get("WECHAT_PATH", ""),
            *_candidate_paths(["ProgramFiles", "ProgramFiles(x86)", "LocalAppData"], [
                "Tencent/WeChat/WeChat.exe",
                "Tencent/Weixin/Weixin.exe",
                "Programs/WeChat/WeChat.exe",
            ]),
        ]
        existing = _pick_existing_path([item for item in candidates if item])
        if not existing:
            return fail(
                "WeChat installation path was not found.",
                searched_candidates=[item for item in candidates if item],
                expected_commands=["WeChat.exe", "Weixin.exe"],
                preset="wechat",
            )
        return launch_app(command=existing, wait_for_window=wait_for_window, window_title="微信", timeout_ms=timeout_ms)
    except Exception as exc:
        return fail("Failed to open WeChat preset.", error=str(exc))



def open_browser(browser: str | None = None, url: str | None = None, wait_for_window: bool = False, timeout_ms: int | None = None) -> dict[str, Any]:
    try:
        ensure_windows()
        browser_name = str(browser or "chrome").strip().lower()
        browser_map = {
            "chrome": [
                os.environ.get("CHROME_PATH", ""),
                *_candidate_paths(["ProgramFiles", "ProgramFiles(x86)", "LocalAppData"], [
                    "Google/Chrome/Application/chrome.exe",
                ]),
                "chrome.exe",
            ],
            "edge": [
                os.environ.get("EDGE_PATH", ""),
                *_candidate_paths(["ProgramFiles", "ProgramFiles(x86)"], [
                    "Microsoft/Edge/Application/msedge.exe",
                ]),
                "msedge.exe",
            ],
            "firefox": [
                os.environ.get("FIREFOX_PATH", ""),
                *_candidate_paths(["ProgramFiles", "ProgramFiles(x86)"], [
                    "Mozilla Firefox/firefox.exe",
                ]),
                "firefox.exe",
            ],
            "iexplore": ["iexplore.exe"],
            "browser": ["explorer.exe"],
        }
        candidates = browser_map.get(browser_name)
        if not candidates:
            return fail("Unsupported browser preset.", browser=browser_name)
        existing = _pick_existing_path([item for item in candidates if item])
        command = existing
        if not command:
            fallback = candidates[-1]
            if fallback.lower().endswith(".exe") and ("\\" not in fallback and "/" not in fallback):
                command = fallback
            else:
                return fail(
                    "Browser executable was not found.",
                    browser=browser_name,
                    searched_candidates=[item for item in candidates if item],
                )
        args = [url] if url else None
        result = launch_app(command=command, args=args, wait_for_window=wait_for_window, window_title=None, timeout_ms=timeout_ms)
        if result.get("ok"):
            result["preset"] = "browser"
            result["browser"] = browser_name
            result["url"] = url
        return result
    except Exception as exc:
        return fail("Failed to open browser preset.", error=str(exc), browser=browser)



def open_folder(path: str | None = None, wait_for_window: bool = False, timeout_ms: int | None = None) -> dict[str, Any]:
    try:
        ensure_windows()
        target = str(path or str(Path.home())).strip()
        normalized = str(Path(target).expanduser())
        if not Path(normalized).exists():
            return fail("Folder path does not exist.", path=normalized)
        result = launch_app(command="explorer.exe", args=[normalized], wait_for_window=wait_for_window, window_title=Path(normalized).name or normalized, timeout_ms=timeout_ms)
        if result.get("ok"):
            result["preset"] = "folder"
            result["path"] = normalized
        return result
    except Exception as exc:
        return fail("Failed to open folder preset.", error=str(exc), path=path)



def register_skill() -> dict[str, Any]:
    try:
        ensure_windows()
        return ok(
            "desktop_automation is discoverable and registered by skill/registry discover().",
            registered_skill_id="desktop_automation",
            registration_mode="filesystem_discovery",
            skill_id="desktop_automation",
        )
    except Exception as exc:
        return fail("Failed to provide registration metadata.", error=str(exc))
