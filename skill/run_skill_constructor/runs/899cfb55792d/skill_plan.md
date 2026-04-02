# Skill Plan - Windows Desktop Automation Skill

## 1. Requirement response

Based on `requirement.md`, this delivery targets a **new Windows-only desktop automation Skill** for the current agent, with final registration into the agent and a returned `registered_skill_id`.

Requirement-by-requirement response:

1. **Windows only**
   - Plan a Windows-specific Skill and make platform checks explicit in implementation and testing.
   - `use_manual.py` and tool descriptions should clearly state Windows-only scope.
   - Core runtime should fail fast with a structured error on non-Windows platforms.

2. **Prefer coordinate click; image recognition click as fallback**
   - Primary interaction path should be coordinate-based mouse control.
   - Image/template matching should be retained as a secondary fallback path when coordinates are unavailable or invalid.
   - Tool descriptions and prompt guidance should communicate this priority clearly.

3. **Built-in / preset actions including opening WeChat, browser, folder**
   - The Skill should expose explicit preset actions for common desktop launch/open tasks.
   - At minimum include:
     - open WeChat
     - open browser
     - open folder
   - These should be implemented as thin tool entrypoints backed by reusable script modules.

4. **Position as a desktop automation Skill for later agent calls**
   - The Skill should be structured as a reusable general desktop automation capability, not a one-off task script.
   - It should include both atomic actions and a few preset convenience actions.

5. **Register into the agent and return `registered_skill_id`**
   - Development/testing should include successful registration to the agent runtime.
   - Final report must include the actual returned `registered_skill_id` and registration evidence/path.

6. **Follow project conventions and produce build/test/audit/final report**
   - New or updated Skill must stay under `skill/` only.
   - Must follow the required structure: `use_manual.py`, `tool.py`, `script/`.
   - Downstream stages must produce `dev_completion.md`, `acceptance_report.md`, `code_audit_report.md` (if acceptance passes), and `final_skill_report.md`.

---

## 2. Reuse vs new-build analysis

### Existing reusable Skill found
- `desktop_automation`
- `browser_automation`

### Assessment
There is already an existing `desktop_automation` Skill in the repository, and it already covers a large portion of the requested capability:
- Windows desktop app launch/focus
- coordinate mouse click
- image-based click/match
- keyboard control
- screenshot
- workflow execution

This means **the requirement does not justify building a desktop automation capability from scratch**.

### Product decision
**Prefer incremental enhancement and registration of the existing `desktop_automation` Skill**, rather than creating a second overlapping Windows desktop Skill.

Reason:
- highest reuse
- least duplication
- aligns with repository conventions
- already positioned as desktop automation
- already contains coordinate-first + image-assisted interaction primitives

### Scope choice for development
The developer should treat this as:
- **primary plan:** extend `skill/desktop_automation/` to fully satisfy the new requirement
- **not recommended:** create a parallel new Skill directory unless a hard technical blocker appears

If a separate registration artifact or agent-side wrapper is required by the runtime, that wrapper may be added only if truly necessary, but the business capability should still reuse `desktop_automation` as the canonical Skill.

---

## 3. Planned Skill target

### Canonical Skill directory
- `skill/desktop_automation/`

### Skill ID
- `desktop_automation`

### Why keep this ID
- already exists and is meaningful
- avoids duplicate overlapping tools in the agent tool list
- consistent with current repository registration/discovery behavior

---

## 4. Planned file-level change scope

The developer should **modify/enhance** the existing Skill in-place, following the current standard structure.

### Required files in scope
- `skill/desktop_automation/use_manual.py`
- `skill/desktop_automation/tool.py`
- `skill/desktop_automation/script/` (new/updated modules as needed)
- optional: `skill/desktop_automation/config.jsonl`
- optional: `skill/desktop_automation/requirements.txt`

### Expected structure after implementation

```text
skill/
  desktop_automation/
    use_manual.py
    tool.py
    config.jsonl               # optional update
    requirements.txt          # optional update
    script/
      app_control.py
      mouse_keyboard.py
      screenshot.py
      vision_match.py
      workflow.py
      presets.py              # recommended new module
      platform_guard.py       # recommended new module
      registration_helper.py  # only if agent registration logic is needed inside skill-side support
```

Note:
- `tool.py` must remain a **thin entrypoint/registry layer**.
- Main business logic must stay under `script/`.

---

## 5. Tool-entry planning

The existing tool set already covers many atomic actions. Development should preserve backward compatibility where possible, and add/adjust tools to meet the requirement more explicitly.

### 5.1 Existing atomic tools to retain
- `desktop_launch_app`
- `desktop_focus_window`
- `desktop_list_windows`
- `desktop_mouse_move`
- `desktop_mouse_click`
- `desktop_mouse_drag`
- `desktop_keyboard_type`
- `desktop_keyboard_hotkey`
- `desktop_find_image`
- `desktop_take_screenshot`
- `desktop_run_workflow`
- `desktop_get_screen_size`
- `desktop_abort_workflow`

### 5.2 Required behavioral adjustment
For `desktop_mouse_click`:
- document and implement **coordinate click as the preferred path**
- use image matching only as fallback when:
  - coordinates are absent, or
  - coordinate click is reported unusable by the caller workflow, or
  - explicit fallback mode is requested

If current implementation already behaves this way, keep it and strengthen docs/tests.
If not, update implementation accordingly.

### 5.3 Recommended new preset tools
To satisfy the “built-in / preset actions” requirement explicitly, add thin tool entrypoints such as:
- `desktop_open_wechat`
- `desktop_open_browser`
- `desktop_open_folder`

Recommended semantics:
- `desktop_open_wechat`
  - launch WeChat by known executable path, common installation path, Start Menu, or `start` command fallback
  - optionally wait for a visible WeChat window
- `desktop_open_browser`
  - open default browser, or open a specified browser if provided
  - optionally accept a URL
- `desktop_open_folder`
  - open Windows File Explorer at a specified path
  - if no path is given, open a default safe folder such as Desktop or Documents

These tools should call reusable helpers in `script/presets.py`, not place logic in `tool.py`.

### 5.4 Optional helpful tool
If implementation needs clearer orchestration, one optional helper tool may be added:
- `desktop_click_with_fallback`

Suggested behavior:
- try coordinate click first
- if not possible and image target is supplied, fallback to image match + click
- return structured metadata showing which route succeeded

This is optional because the same behavior may also be folded into `desktop_mouse_click`.

---

## 6. `script/` module planning

Recommended implementation split:

### `script/platform_guard.py`
Purpose:
- central Windows-only check
- shared structured error response for unsupported platforms

### `script/presets.py`
Purpose:
- built-in desktop presets
- reusable app-opening helpers

Suggested functions:
- `open_wechat(...)`
- `open_browser(...)`
- `open_folder(...)`
- helper resolution functions for executable/path selection

### `script/app_control.py`
Purpose:
- keep generic application launch/focus/list logic
- may be enhanced to support preset helpers cleanly

### `script/mouse_keyboard.py`
Purpose:
- coordinate-first mouse/keyboard actions
- fallback orchestration if implemented here

### `script/vision_match.py`
Purpose:
- template/image matching support
- keep as auxiliary support, not primary path

### `script/workflow.py`
Purpose:
- workflow execution and logging
- ensure workflows can call preset actions and click fallback logic

### `script/screenshot.py`
Purpose:
- evidence capture for testing/failure analysis

### `script/registration_helper.py` (only if needed)
Purpose:
- if agent registration requires local helper logic tied to skill metadata
- otherwise do not add unnecessary abstraction

---

## 7. `use_manual.py` planning

The manual should be updated to reflect the requested positioning.

### Key points to state
- this Skill is **Windows-only**
- use it for native desktop automation outside the browser
- **prefer coordinate-based clicking first**
- use image recognition only as fallback/support
- built-in convenience actions exist for:
  - WeChat
  - browser
  - folder / File Explorer

### Prompt guidance should recommend a practical order
Suggested order:
1. open/focus the target desktop app
2. inspect screen/window if needed
3. click by coordinates first
4. use image fallback only when coordinate path is insufficient
5. type/hotkey/workflow
6. capture screenshots/logs on failure

---

## 8. `tool.py` planning

`tool.py` must remain thin and only do the following:
- import from `script/` modules
- define `TOOLS`
- define `FUNCTION_REGISTRY`
- optionally maintain `SKILL_ID = "desktop_automation"`

### Entry list expected in `tool.py`
At minimum, after enhancement:
- existing desktop atomic tools
- newly added preset tools:
  - `desktop_open_wechat`
  - `desktop_open_browser`
  - `desktop_open_folder`

### Constraints
- do not write long business logic in `tool.py`
- do not hardcode large control flows in registry file

---

## 9. Registration planning

The requirement explicitly asks to register the Skill to the current agent and return `registered_skill_id`.

### Developer must verify
- the updated `desktop_automation` Skill is discoverable by the project registry
- the agent-side registration step succeeds in the current environment
- the returned `registered_skill_id` is captured in the development/test output

### Expected evidence
The downstream reports should include:
- registration command or method used
- success output
- actual `registered_skill_id`
- where this was recorded

### Product expectation
If repository/runtime uses an existing registration utility, reuse it. Do not invent a second registration path unless necessary.

---

## 10. Dependencies planning

The existing `desktop_automation` already has `requirements.txt`.
Developer should inspect and only add dependencies if truly needed.

Likely categories:
- Windows desktop control library
- screenshot library
- image matching library
- optional window enumeration/focus library

### Constraint
Any dependency installation must follow project standard:
- first identify the same interpreter used by Web/Master via `python -c "import sys; print(sys.executable)"`
- then install with that interpreter
- record interpreter path and installation result in `dev_completion.md`

---

## 11. Acceptance criteria

### Functional acceptance
1. Skill is available under `skill/desktop_automation/` and conforms to structure standard.
2. Skill clearly rejects non-Windows execution.
3. Coordinate click is the default/preferred click method.
4. Image recognition is available as fallback/support.
5. Preset actions exist and work for:
   - opening WeChat
   - opening browser
   - opening folder
6. Skill is discoverable and usable by the agent.
7. Registration succeeds and returns a real `registered_skill_id`.

### Structural acceptance
1. `use_manual.py` exists and is updated.
2. `tool.py` exists and is thin.
3. All major implementation logic is inside `script/`.
4. No business logic is improperly piled into `tool.py`.

### Testing acceptance
Developer/tester should provide at least:
1. platform guard test
2. coordinate click success path test
3. image fallback path test
4. preset open-folder test
5. preset open-browser test
6. preset open-WeChat test or, if environment lacks WeChat, a clearly documented environment-limited validation with graceful failure behavior
7. registry/discovery test
8. agent registration test with captured `registered_skill_id`

### Reporting acceptance
The run should end with:
- `dev_completion.md`
- `acceptance_report.md`
- `code_audit_report.md` (when acceptance passes)
- `final_skill_report.md`

---

## 12. Default assumptions

To reduce clarification churn, use these defaults unless blocked by reality:

1. **Reuse existing Skill**
   - Default to enhancing `desktop_automation`, not creating a new parallel Skill.

2. **Browser preset**
   - `desktop_open_browser` opens the system default browser unless a specific browser is provided.

3. **Folder preset**
   - `desktop_open_folder` opens the provided path; if omitted, use a safe default such as Desktop or Documents.

4. **WeChat preset**
   - If WeChat is installed, open it by common Windows resolution paths/process names.
   - If not installed in the test environment, behavior should fail gracefully with a structured message rather than crashing.

5. **Fallback strategy**
   - Coordinate route is primary.
   - Image route is secondary fallback.

6. **Registration**
   - Reuse the project’s current registration/discovery mechanism rather than inventing a custom registry format.

---

## 13. Risks and edge cases

1. **WeChat may not exist in the environment**
   - Must support graceful failure and document environment limitation in testing.

2. **Desktop automation is environment-sensitive**
   - Resolution, scaling, focus, and permissions may affect coordinates.
   - Testing should capture screenshots/logs.

3. **Image matching can be brittle**
   - Keep it auxiliary and bounded by confidence/region when possible.

4. **Agent registration path may differ by environment**
   - Must record exact command/method used and final registration result.

5. **Existing users of `desktop_automation` may rely on current APIs**
   - Prefer backward-compatible enhancement rather than breaking renames.

---

## 14. Deliverables expected from downstream roles

### From developer
- enhanced `skill/desktop_automation/` implementation
- dependency handling notes
- registration execution result with `registered_skill_id`
- `dev_completion.md`

### From tester
- `acceptance_report.md` with explicit pass/fail per acceptance item
- include environment notes for WeChat if unavailable

### From code auditor
- `code_audit_report.md`
- confirm Windows guard, thin `tool.py`, and fallback strategy are implemented safely

### Final product report
- `final_skill_report.md` must summarize:
  - requirement completion status
  - reused Skill path
  - registration result and `registered_skill_id`
  - testing summary
  - code audit summary
  - remaining limitations

---

## 15. Implementation priority order

Recommended execution order for downstream development:

1. inspect current `desktop_automation` implementation details
2. add/confirm Windows platform guard
3. adjust click behavior to coordinate-first, image-fallback
4. add preset actions: WeChat / browser / folder
5. update `use_manual.py` and `tool.py`
6. run discovery/registration verification
7. execute tests and collect evidence
8. complete audit and final report

---

## 16. Clear decision summary

**Decision:** Do not create a brand-new overlapping Skill directory by default. **Enhance and register the existing `skill/desktop_automation/` Skill** to fulfill the requirement, and ensure the final outputs include the real `registered_skill_id` plus build, test, audit, and final reports.
