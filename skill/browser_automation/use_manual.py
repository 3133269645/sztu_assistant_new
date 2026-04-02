# -*- coding: utf-8 -*-

name = "browser_automation"

description = (
    "Playwright-based browser automation: sessions, navigation, element interaction, screenshots/extraction, "
    "high-level search flows, visual loop (`visual_browser_run` or `visual_continue_on_page` on an existing tab), "
    "and `page_interactive_snapshot` / `page_scroll_capture`."
)


def return_prompt() -> str:
    return """You are using the **browser_automation** Skill (Playwright).

Principles:
- Prefer atomic tools in order: start session → new page → navigate → wait/locate → interact → extract/screenshot → close session.
- For “go to a search site and search for X”, prefer `search_from_instruction` or `open_and_search` so the page does not stall after load.
- Naming: `browser_*` (session), `page_*` (page), `element_*` (elements).

Recommended chain:
1. `browser_launch` (defaults to **visible** browser; use `headless=true` only when you need no window)
2. `page_new`
3. `page_goto`
4. `element_wait` / `element_query`
5. `element_click` / `element_type` / `element_hover` / `page_scroll` / `page_keyboard`
6. `page_extract` / `page_screenshot`
7. `browser_close`

Task-oriented flows:
- Natural-language search: `search_from_instruction`
- Search with an existing session: `open_and_search`
- Parse intent only: `parse_search_intent`

Vision & long-page capture:
- **Vague goal / few selectors**: `visual_browser_run(goal, url)` — standalone Chromium session, closed when done; needs the **simple-task** API; vision model defaults to **gpt-4o** (optional `simple.vision_model` in API settings to override).
- **Same window as your session** (default is already visible): navigate → if `element_click` fails (menus/overlays), use `element_click(..., vision_fallback_on_failure=true)` or `visual_continue_on_page(page_id, goal)` — reuses the same tab, no second browser.
- **Snapshot only** (viewport base64 + interactive-element JSON + optional tab list): `browser_launch` → `page_new` → `page_goto`, then `page_interactive_snapshot(page_id)`; no LLM inside this tool.
- **Multi-viewport capture**: `page_scroll_capture(page_id)` (default up to 3 screens → `artifacts/scroll_capture`).
- For OCR on returned image paths, use the general tool `analyze_image` if needed.

Clicks:
- After Playwright synthetic click (+ optional `force`), `element_click` tries **JavaScript** `node.click()` on the same locator (default `js_click_fallback=true`; left button only). Set `js_click_only=true` to skip synthetic clicks entirely.

Stability:
- After navigation, proceed to wait/locate/interact; do not stop at “page opened” only.
- Navigation and critical actions support retries/backoff.
- Readiness checks after navigation (network/DOM stability where configured).
- Search flows return screenshots, checks, DOM hints, and structured logs on failure.

Selectors:
- Prefer CSS, then text/role, then XPath.
- If flaky, use `element_query` first (count / visible / bbox / text) before click/type.
"""
