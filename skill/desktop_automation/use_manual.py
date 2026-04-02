# -*- coding: utf-8 -*-

name = "desktop_automation"

description = (
    "Windows-only desktop automation for robust app/file target resolution, desktop scene analysis, verified window actions, "
    "coordinate-first mouse control, screenshots, workflows, OCR-assisted perception, and preset desktop actions."
)


def return_prompt() -> str:
    return """You are using the **desktop_automation** Skill for Windows desktop automation.

Scope:
- Windows only. Fail fast on non-Windows systems.
- Prefer identify-then-act-then-verify flows over blind clicks.
- Prefer native window APIs and structured scene analysis before OCR, image match, or raw coordinates.
- Use OCR and generic image matching as bounded fallback strategies when API-based targeting is insufficient.

Use this skill when the task requires native desktop interaction outside the browser, such as:
- launching, focusing, switching, or verifying local Windows applications/windows
- resolving named targets like apps, visible labels, desktop items, or file-like names
- analyzing the desktop layout, active window, taskbar, title bar, top-right controls, start area, and system tray region
- minimizing the current app, a named window, or showing the desktop reliably
- moving/clicking/dragging the mouse
- typing text or sending hotkeys
- taking desktop/window/region screenshots
- finding UI elements by template image
- running multi-step desktop workflows with logs and failure screenshots
- using preset actions like opening WeChat, a browser, or a folder

Preferred usage order:
1. `desktop_resolve_target` when the user names an app, file, folder, or desktop element and you need candidates before acting.
2. `desktop_open_or_focus_target` for requests like “open WeChat”, “switch to Notepad”, or similar app-centric tasks.
3. `desktop_analyze_desktop_scene` when the user refers to current desktop layout, taskbar, start menu, tray, a foreground app, or window controls.
4. `desktop_list_windows` / `desktop_focus_window` when the target window identity is unclear but likely already open.
5. `desktop_verify_target` after focus/open/switch operations when you need explicit confirmation.
6. `desktop_minimize_current_window`, `desktop_minimize_window`, `desktop_show_desktop`, or `desktop_click_window_control` for minimize/maximize/close scenarios.
7. `desktop_take_screenshot` or `desktop_find_image` only when additional visual confirmation is needed.
8. `desktop_mouse_click` with coordinates first once a stable target region is known.
9. `desktop_keyboard_*` and `desktop_run_workflow` for follow-up actions.

Safety expectations:
- Prefer ranked candidates and verification fields before retrying risky actions.
- Prefer native window actions and bounded regions over free-form clicks.
- Avoid dangerous hotkeys unless truly required.
- Review returned candidates, match_reason, strategy_used, verification, timeout_hit, logs, and screenshot paths before retrying.
- OCR-assisted behavior depends on optional runtime dependencies and local OCR engine availability.
- Preset app launchers depend on local installation paths and configured allowed commands.
"""
