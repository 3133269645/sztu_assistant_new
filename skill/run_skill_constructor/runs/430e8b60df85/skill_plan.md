# Skill Plan - browser_automation optimization

## 1. Requirement response

This task is **not a new Skill**. It is an **incremental optimization of the existing `skill/browser_automation/` Skill**, because the repository already contains a mature browser automation Skill and the requirement explicitly asks to optimize it.

Target issue and goals from `requirement.md`:
1. Fix the failure when a relative instruction such as “点击右侧的新币我看一下” causes the locator chain to end with **empty selector** and raises `selector 不能为空`.
2. Strengthen **visual / semantic relative positioning** so the current page can identify and stably click regions/tabs like “右侧” / “新币”.
3. Add high-level browsing robustness: **parameter validation**, **candidate selector fallback**, **text matching fallback**, **neighbor / anchor based positioning**, and **clearer error messages**, instead of failing immediately on empty selector.
4. Optimize the pacing between **page open → wait → recognition → action**, reducing stall / no-op behavior.
5. Add stronger **post-action verification**, including checking whether the page/tab really switched and supporting **screenshot artifacts**.
6. Improve efficiency and locator accuracy, and accumulate stable strategies for **news / ranking / tab switch** pages.
7. Final downstream deliverables must include `run_id`, `run_dir`, `final_report_path`, `status` in the final report stage.

## 2. Reuse vs new-build analysis

### Existing Skill inspection result
- Existing skills in `skill/`: `browser_automation`, `pdf_maker_skill`
- `browser_automation` already has compliant structure:
  - `use_manual.py`
  - `tool.py`
  - `script/`
  - `config.jsonl`
- `tool.py` is already a thin registration layer.
- Main interaction logic is already split under `script/`, especially:
  - `script/interactions.py`
  - `script/selectors.py`
  - `script/visual_loop.py`
  - `script/interactive_snapshot.py`

### Product decision
**Reuse and modify `skill/browser_automation/`; do not create a new Skill directory.**

Reason:
- The reported defect is clearly inside current browser element-locating and interaction flow.
- Existing architecture already supports DOM click + vision fallback + screenshot tooling.
- New Skill creation would duplicate capability and increase maintenance cost with no product value.

## 3. Scope of planned modification

### 3.1 Keep unchanged
- `skill/browser_automation/use_manual.py`
  - Normally no structural change required unless developer needs to slightly update prompt wording for recommended usage.
- `skill/browser_automation/tool.py`
  - Keep as **thin entrypoint / registry only**.
  - Only update tool schema/descriptions if new optional parameters are truly introduced.

### 3.2 Main files to modify in `script/`

#### A. `skill/browser_automation/script/selectors.py`
Planned responsibility:
- Upgrade low-level locator construction and validation.
- Stop treating empty selector as a hard dead-end when other signals exist.

Planned changes:
1. Add a **selector request normalization / validation layer**:
   - normalize `selector_type`, `selector`, `role`, `name`
   - trim whitespace
   - distinguish between:
     - truly missing locator input
     - relative-intent input that has text/name but no selector string
2. Change `build_locator(...)` behavior from “empty selector immediately hard fail” to more nuanced logic:
   - if `selector_type=css/xpath/text` and selector is empty, attempt fallback only when other valid signals exist
   - for text-like intent, prefer converting to text/role-based locator candidates when possible
   - otherwise raise a **clearer actionable error**, e.g. explain which fields were empty and what fallbacks were attempted
3. Add helper functions for **candidate locator generation**, such as:
   - text candidate list
   - role+name candidate list
   - partial/exact text candidate list
   - normalized multilingual text matching candidates
4. Return or expose richer metadata for callers:
   - attempted strategies
   - final strategy used
   - reason for failure

#### B. `skill/browser_automation/script/interactions.py`
Planned responsibility:
- Strengthen high-level click flow, especially for relative instructions and empty-selector cases.

Planned changes:
1. Refactor `element_click(...)` into a more defensive pipeline:
   - input validation
   - locator candidate generation
   - DOM click attempts in priority order
   - JS click fallback
   - visual fallback on failure
2. Add **candidate selector fallback** strategy sequence, for example:
   - explicit CSS/XPath if valid
   - text-based locator using selector/name text
   - role-based locator if role/name available
   - semantic/alias candidates for label words like “新币”
   - anchor/neighbor derived candidates if present
3. Add **relative-position support** for phrases like “右侧的新币”:
   - parse or infer anchor intent from incoming selector/name/vision_goal text
   - when direct target lookup is weak, prefer a scoped search near right-side / side-panel / ranking/news regions
   - allow reuse of snapshot/DOM metadata to filter candidates by bounding-box region (right half/right column)
4. Improve wait rhythm before action:
   - lightweight readiness wait after navigation or before clicking unstable targets
   - scroll-into-view + short stability check before click
   - bounded retries with explicit logs
5. Add **post-click verification**:
   - detect URL/title/DOM state changes where feasible
   - verify active tab/page changed if click opens/switches content
   - when verification is uncertain, return structured warning instead of silent success
6. On failure, return richer diagnostics:
   - attempted locator strategies
   - whether selector was empty after normalization
   - whether JS click/vision fallback was used
   - final recommended next step

#### C. `skill/browser_automation/script/interactive_snapshot.py`
Planned responsibility:
- Provide stronger page-interactive metadata to support relative-position and semantic selection.

Planned changes:
1. Enrich interactive element JSON fields, preferably without breaking old consumers:
   - text/aria/title/placeholder summary
   - more stable class/id/role/tag info
   - bounding box width/height and maybe center point
   - visibility / clickable hints
2. Add enough geometry metadata so upper layers can identify:
   - right-side region
   - side panel blocks
   - nearby anchor relationships
3. Preserve backward compatibility with existing `visual_loop.py` consumers.

#### D. `skill/browser_automation/script/visual_loop.py`
Planned responsibility:
- Improve fallback browsing cadence and result extraction for hard pages.

Planned changes:
1. Improve wait timing between screenshot → model decision → action → state refresh.
2. Ensure actions that click tabs / ranking / news items can better confirm whether the UI changed.
3. Improve `EXTRACT_CONTENT` / screenshot output path consistency so failed/verified runs can retain artifacts.
4. If practical, strengthen prompts or action handling for page areas like rankings/tabs/right-side panels.

#### E. Optional supporting modules under `script/`
Developer may add small helper modules if needed, but **must keep all business logic inside `script/`**, for example:
- `script/relative_locator.py` or `script/semantic_locator.py`
- `script/action_verify.py`

These are acceptable if they reduce complexity in `interactions.py` / `selectors.py`.

## 4. Planned tool entry impact

`tool.py` should remain thin. Current public tool entry list is already sufficient for the requirement, especially:
- `element_click`
- `element_query`
- `element_wait`
- `page_interactive_snapshot`
- `page_screenshot`
- `visual_continue_on_page`
- `visual_browser_run`

### Entry-level expectations
1. **No major new public tool is required by default.**
2. If developer adds new optional parameters to `element_click` or snapshot-related tools, update:
   - OpenAI tool schema in `tool.py`
   - function doc description
   - registry remains thin
3. Do not move business logic into `tool.py`.

## 5. Functional design expectations

### 5.1 Empty-selector defect fix
Acceptance-oriented design expectation:
- When upstream passes an instruction that eventually results in missing selector text, the system must **not directly fail with a raw `selector 不能为空`** if there are other recoverable signals.
- It should either:
  - recover via alternative locator strategies; or
  - fail with a richer message that states what was missing and what fallback was tried.

### 5.2 Relative instruction support
For natural relative instructions such as:
- 点击右侧的新币
- 点一下右边那个新币标签
- 看下右侧区域的新币内容

Expected capability:
- identify target text like `新币`
- combine position clue such as `右侧`
- search candidates within likely right-side / sidebar / right-half regions
- prefer visible and clickable candidates
- if multiple matches exist, choose nearest/most plausible one and record why

### 5.3 Robust click flow
Expected layered strategy:
1. validate input
2. generate locator candidates
3. query candidates and rank them
4. click best candidate
5. retry with alternates if needed
6. JS click fallback if suitable
7. vision fallback if DOM path remains unreliable
8. verify action result
9. emit screenshot / diagnostics on uncertain or failed outcomes

### 5.4 Result verification
Expected verification evidence can include one or more of:
- tab active state changed
- target area text/state changed
- URL changed or hash changed
- selected tab style/state changed
- screenshot artifact path returned

## 6. Default assumptions for development

Because the product phase should avoid excessive clarification, downstream development may use these defaults:
1. The primary failing scenario is within **币安/Binance-like dynamic page**, but the fix should remain generic enough for similar news/ranking/tab pages.
2. Relative phrases like “右侧” should be interpreted first as **viewport right half / right column / side panel**, not pixel-perfect NLP.
3. Text like “新币” may appear as:
   - exact visible text
   - partial text
   - tab label
   - nearby heading / clickable card title
4. Backward compatibility matters: existing direct CSS/XPath/text/role calls should continue working.
5. Screenshot artifact generation on failure or uncertain verification is highly desirable even if not mandatory on every success path.

## 7. Acceptance criteria for downstream tester

### Core bug fix
- Reproduce or simulate the original failure path and confirm it no longer ends in raw `selector 不能为空` for recoverable relative instructions.

### Relative click robustness
- On a page with multiple clickable items, verify a command analogous to “点击右侧的新币” can:
  - identify at least one plausible target
  - click successfully or produce an explainable structured fallback result

### Fallback behavior
- Verify empty or weak locator input triggers:
  - candidate fallback attempts
  - clearer errors
  - no abrupt uninformative failure

### Verification & artifacts
- Verify click flow can return or store evidence such as:
  - screenshot path
  - verification result fields
  - attempted strategies / fallback metadata

### Non-regression
- Existing standard actions should still work:
  - explicit selector click
  - text click
  - role/name click
  - visual fallback path

## 8. Testing suggestions for downstream developer/tester

Suggested test focus:
1. Unit-level or function-level tests for selector normalization and fallback ranking.
2. Manual/integration scenario on Binance or an equivalent dynamic tabbed page.
3. Cases:
   - selector empty + name present
   - selector empty + only relative phrase present
   - multiple “新币” candidates, right-side candidate preferred
   - target click opens new tab vs same-page tab switch
   - no valid candidate exists, but error is structured and useful
4. Capture screenshots before and after click when possible.

## 9. Deliverable expectations for final report stage

Final report should clearly include:
- whether requirement is completed
- modified Skill path: `skill/browser_automation/`
- test result summary
- code audit summary
- run metadata:
  - `run_id`
  - `run_dir`
  - `final_report_path`
  - `status`
- any residual risks or known limitations

## 10. File-level implementation boundary reminder

Per `skill_standard`:
- `tool.py` = thin wrappers + tool schema + registry only
- all substantial implementation must stay in `skill/browser_automation/script/`
- no new parallel Skill should be created for this requirement

---

## Recommended implementation checklist for downstream development

1. Inspect current call chain into `element_click` and `build_locator`.
2. Add selector normalization and candidate generation helpers.
3. Implement relative/semantic candidate ranking with right-side preference.
4. Add structured fallback and richer error reporting.
5. Add click-result verification and screenshot evidence support.
6. Tune wait/retry rhythm for dynamic pages.
7. Run regression tests on standard click flows.
8. Produce final report with run metadata and audit/test conclusions.
