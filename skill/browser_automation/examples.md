# browser_automation Skill — examples

## 1) Recommended: one-shot search from natural language

Tool: `search_from_instruction`

```json
{
  "instruction": "打开百度，搜索周杰伦",
  "headless": true,
  "timeout_ms": 30000,
  "retries": 1,
  "verify": true,
  "trace": false
}
```

Key fields in the result:
- `ok`, `final_url`, `intent`, `verification`, `artifacts`, `log`

## 2) Split flow: parse intent + manual orchestration

### 2.1 Parse search intent

Tool: `parse_search_intent`

```json
{
  "instruction": "打开百度，搜索周杰伦"
}
```

### 2.2 Session + search flow

Order: `browser_launch` → `open_and_search` → `browser_close`

```json
{"headless": true}
```

```json
{
  "session_id": "<session_id from browser_launch>",
  "site": "baidu",
  "search_query": "周杰伦",
  "timeout_ms": 30000,
  "retries": 1,
  "verify": true,
  "trace": false
}
```

```json
{"session_id": "<session_id>"}
```

## 3) Atomic tool chain

### Navigation
- `browser_launch`, `page_new`, `page_goto`

### Locate / wait
- `element_query`, `element_wait`

### Interact
- `element_click`, `element_type`, `element_hover`, `page_scroll`, `page_keyboard`, `sleep_random`

### Extract / screenshot
- `page_extract`, `page_screenshot`

## 4) Local fixture debugging

`open_and_search` accepts `start_url` for a fixed local page:

```json
{
  "session_id": "<session_id>",
  "site": "baidu",
  "search_query": "周杰伦",
  "start_url": "file:///.../skill/browser_automation/tests/fixtures/fake_search.html",
  "verify": true
}
```

## 5) Troubleshooting

- Check `log`: `step / ok / elapsed_ms`, selector attempts, verification.
- Check `artifacts`: screenshots and optional trace under `skill/browser_automation/artifacts/` (relative to the Skill folder by config).
- Common error codes: `intent_parse_failed`, `searchbox_not_found`, `input_verify_failed`, `submit_failed`, `result_verify_failed`.
