# Skill Plan - Optimize `skill/desktop_automation`

## 1. Requirement response
This task is an **optimization of the existing Skill** `skill/desktop_automation`, not a new Skill build.

### Reuse vs new build conclusion
- **Reuse existing Skill:** `skill/desktop_automation`
- **Do not create a new sibling Skill directory** unless development discovers a hard architectural blocker.
- Reason:
  - The repository already has a Windows desktop automation Skill with compliant structure: `use_manual.py` + `tool.py` + `script/`.
  - Current capability already covers screenshots, window listing/focus, image matching, mouse/keyboard actions, and workflows.
  - The requirement is clearly a **capability enhancement** around desktop visual perception and minimization robustness, so incremental enhancement is the lowest-risk, highest-ROI path.

## 2. Current gap analysis
From the current implementation, the main issues are:
- `desktop_automation` is still **coordinate-first**, with only generic template matching as fallback.
- There is **no dedicated desktop scene understanding layer** for:
  - foreground window identification
  - title bar / caption area estimation
  - top-right window control area detection
  - taskbar / desktop icon area awareness
  - window boundary inference under different themes / DPI / partial occlusion
- There is **no specialized minimization strategy toolchain** for:
  - minimizing current app robustly
  - minimizing all apps and showing desktop
  - minimizing a named target window via control-area-aware visual logic
- Existing `find_image` is generic template matching only, which is insufficient for cases like:
  - browser title bar style changes
  - dark/light mode switching
  - DPI scaling differences
  - partially covered windows
  - common Win32/UWP style variations
- Current workflow engine can orchestrate steps, but lacks **higher-level reusable minimization actions and post-action verification**.

## 3. Product goal
Enhance `skill/desktop_automation` so it can more reliably understand Windows desktop layout and perform minimization-related actions in real desktop scenes, especially when users ask to click the minimize button of the currently running browser or other application.

## 4. Planned scope

### 4.1 Must-have optimization goals
1. Strengthen recognition of:
   - desktop global layout
   - foreground window
   - title bar region
   - minimize / maximize / close button cluster
   - window edges and top-right control area
2. Improve robustness under:
   - partial occlusion
   - theme/style variation
   - DPI scaling / resolution change
   - dark mode / light mode
3. Improve perception and positioning for:
   - app window boundary
   - taskbar
   - desktop icon area
4. Add robust execution strategies for typical scenarios:
   - minimize current application
   - minimize all applications and show desktop
   - identify and click the top-right minimize button of a specified window
5. Improve efficiency:
   - reduce unnecessary waits
   - reduce redundant full-screen matching
   - reduce misclicks
6. Add tests and reports validating minimize behavior for:
   - browser windows
   - File Explorer
   - common application windows

### 4.2 Non-goals for this round
- Do not attempt full OCR-based generic desktop understanding unless needed for key robustness gaps.
- Do not redesign the whole Skill into a new framework.
- Do not broaden into unrelated desktop automation scenarios beyond the requested perception/minimize improvements.

## 5. Planned directory/file changes
All changes should remain inside the existing Skill directory:
- `skill/desktop_automation/use_manual.py`
- `skill/desktop_automation/tool.py`
- `skill/desktop_automation/script/`
- optional config updates in `skill/desktop_automation/config.jsonl`
- optional test assets / artifacts under existing allowed structure

### 5.1 `tool.py` plan
`tool.py` must remain a **thin entrypoint** only. Business logic should be implemented in `script/` modules.

Planned updates:
- Keep existing tool registrations intact unless incompatible.
- Add new thin-entry tools for high-value minimize scenarios.

### 5.2 Planned tool entrypoints
Development should assess exact naming, but the preferred public tool additions are:
- `desktop_analyze_desktop_scene`
  - Return structured scene perception output: screen size, active window, candidate title bar region, top-right control cluster region, taskbar region, desktop-visible heuristics.
- `desktop_minimize_current_window`
  - Robustly minimize the current foreground window using layered strategy.
- `desktop_minimize_window`
  - Minimize a specified window by title / partial title / process hint, with visual/control fallback.
- `desktop_show_desktop`
  - Minimize all apps and show desktop, preferring safe/reliable Windows-native strategy with optional verification.
- `desktop_click_window_control`
  - Generic control click for `minimize|maximize|close` in a named/current window, enabling reuse beyond just minimize.

If development determines that one or more of these should be internal-only helpers rather than public tools, that is acceptable, but **at minimum** the Skill must expose a reliable minimization-oriented entrypoint rather than forcing the Master to handcraft low-level clicks.

## 6. `script/` module planning
Keep implementation inside `skill/desktop_automation/script/`.

Recommended module split:

### 6.1 New module: `script/window_perception.py`
Purpose:
- desktop/window visual structure analysis
- estimate foreground window bounds
- infer title bar region
- infer top-right window-control cluster region
- identify likely minimize button candidate area
- identify taskbar region and desktop-visible area heuristics

Suggested responsibilities:
- combine OS window geometry + screenshot evidence
- normalize by DPI / scaling
- provide region constraints for downstream click tools
- return confidence / source metadata (`window_api`, `visual_heuristic`, `hybrid`)

### 6.2 New module: `script/window_controls.py`
Purpose:
- encapsulate robust window-control actions
- execute minimize/maximize/close logic
- support multi-strategy fallback and verification

Suggested strategy layers:
1. **Native/window API first** when safe and target window is reliably identified.
2. **Window-bound-based control area estimation** for top-right controls.
3. **Region-constrained visual matching** against control button templates or heuristics.
4. **Coordinate fallback** inside inferred control cluster with bounded retries.
5. **Post-action verification** by checking minimized state / active-window change / desktop visibility change.

### 6.3 New module: `script/desktop_scene.py` or extend `window_perception.py`
Purpose:
- global desktop scene helpers
- taskbar / show-desktop area inference
- visible desktop determination
- region narrowing to avoid blind full-screen operations

### 6.4 Existing module updates
- `script/app_control.py`
  - enrich window enumeration payloads
  - include stronger matching/focus/minimize-related metadata where feasible
  - support process-based filtering more accurately if possible
- `script/screenshot.py`
  - support better bounded capture / foreground-window capture / region reuse
  - optionally expose metadata useful for scene perception
- `script/vision_match.py`
  - support region-constrained matching and scale-tolerant/template-set matching if feasible
  - return richer scores / candidate lists if needed
- `script/mouse_keyboard.py`
  - reuse perception outputs to perform safer control-area clicks
  - support tighter retry/verification handling for bounded clicks
- `script/workflow.py`
  - register new high-level actions if useful for workflows

## 7. Functional design details

### 7.1 Desktop scene understanding
The implementation should move from “raw screenshot + generic match” toward a **hybrid perception approach**:
- use Windows window APIs / existing window listing to identify candidate active window
- combine screenshot evidence to infer title bar/control region location
- reason about the desktop in coarse zones:
  - active app window area
  - title bar band
  - control-button cluster at top-right
  - taskbar band/edge
  - desktop icon area / wallpaper-visible area

Expected output example fields:
- active window title
- active/minimized state
- window bounds
- title bar bounds
- control cluster bounds
- minimize button candidate bounds
- taskbar bounds
- scene confidence
- strategy source(s)

### 7.2 Robust minimization strategies
For requested scenarios, development should implement layered strategies:

#### A. “Minimize current application”
Preferred order:
1. identify active foreground window
2. if reliable native minimize API exists, use it
3. verify minimized state
4. if native strategy unavailable/failed, infer title bar/control area
5. perform bounded visual/control-area click on minimize button
6. retry with constrained fallback if verification fails

#### B. “Minimize all applications and show desktop”
Preferred order:
1. prefer Windows-native safe strategy such as show-desktop mechanism
2. verify desktop became visible or app windows lost foreground prominence
3. if verification uncertain, allow one retry or backup strategy

Note: this may require revisiting current hotkey blocking policy because `Win+D` is presently blocked in config defaults. Development should choose one of:
- safe dedicated native implementation that avoids blocked generic hotkey path, or
- explicit config/policy adjustment with justification, narrow scope, and test coverage.

#### C. “Click the minimize button of a specified window”
Preferred order:
1. locate/focus target window
2. derive top-right control cluster region from bounds + style heuristics
3. narrow search to that region only
4. detect minimize candidate
5. click and verify success
6. if verification fails, retry with alternate geometry assumptions

### 7.3 Robustness requirements
Implementation should explicitly consider:
- dark/light theme contrast changes
- browser-specific caption styles
- non-maximized vs maximized windows
- DPI scaling causing offset drift
- partially obscured windows
- window shadows/borders affecting naive edge calculations
- multi-window confusion when several similar titles exist

### 7.4 Efficiency requirements
Optimization expectations:
- prefer window-bounded region analysis over repeated full-screen scans
- avoid repeated screenshots when one capture can support several inferences
- keep retry count bounded
- fail fast with structured reason when confidence is too low
- return verification evidence to support debugging

## 8. Config and dependency considerations
Current dependencies already include:
- `pyautogui`
- `PyGetWindow`
- `opencv-python`
- `pywinauto`
- `Pillow`
- `pywin32`

These may already be sufficient. If development introduces new dependencies, they must be justified in `dev_completion.md` and installed with the same interpreter as the running Web/Master process per repository standard.

Config review points:
- review whether blocked hotkeys need adjustment for a controlled show-desktop action
- consider adding thresholds / retry counts / control-region ratios / verification timeouts to `config.jsonl`
- avoid exposing dangerous broad permissions just to satisfy this enhancement

## 9. Acceptance criteria
The build should be considered acceptable only if all the following are met:

### 9.1 Structure
- No new unrelated Skill directory is created.
- Existing Skill remains standards-compliant:
  - `skill/desktop_automation/use_manual.py`
  - `skill/desktop_automation/tool.py`
  - `skill/desktop_automation/script/`
- `tool.py` remains thin; major logic lives under `script/`.

### 9.2 Capability
- Skill can reliably identify or infer the current window’s top control area.
- Skill supports a robust way to minimize current foreground app.
- Skill supports a robust way to minimize a specified target window.
- Skill supports a robust way to show desktop / minimize all apps.
- Returned result includes enough metadata to understand which strategy succeeded.

### 9.3 Robustness
- The solution is materially more robust than plain full-screen generic template matching.
- There is explicit handling for theme/style/DPI/resolution variance.
- There is bounded retry and post-action verification.
- Misclick risk is reduced via region constraints and/or native API preference.

### 9.4 Efficiency
- Repeated full-screen scans are minimized.
- Unnecessary waiting is reduced.
- Tool execution remains responsive for common desktop cases.

### 9.5 Validation
- Tests/report demonstrate successful minimization scenarios on at least:
  - browser window
  - File Explorer
  - one additional common app window if environment allows
- Validation output should clearly state scenario, expected result, actual result, and evidence.

## 10. Suggested testing plan for downstream roles
The tester should validate at least the following scenarios:
1. Browser in foreground, request “minimize current app”.
2. File Explorer in foreground, request “minimize current app”.
3. Named target window, request “click top-right minimize button”.
4. Desktop clutter / other windows present, request “show desktop”.
5. Different window states:
   - maximized
   - restored window
   - partially overlapped window
6. If environment supports it:
   - dark mode vs light mode
   - different DPI/scaling or resolution

Each test should record:
- target app/window
- invocation parameters
- strategy chosen
- verification result
- screenshots/log/evidence path if available

## 11. Default assumptions
To minimize back-and-forth, downstream development may assume:
- target runtime is Windows desktop environment.
- optimization is performed in-place on `skill/desktop_automation`.
- modest public API expansion is allowed if it improves usability and robustness.
- using native window APIs is preferred over fragile pixel-only clicking when available.
- visual matching is a bounded fallback/enhancement layer, not the sole strategy.
- show-desktop behavior may require a narrowly scoped exception/implementation path if the current hotkey policy blocks the safest route.

## 12. Deliverables expected from downstream roles
Development/test/audit should ultimately provide evidence for:
- updated code under `skill/desktop_automation`
- test report with minimize-related scenarios
- acceptance summary
- code audit summary, especially around safety of native actions, hotkey policy changes, and misclick risk

## 13. Final product decision
**Decision:** extend and optimize `skill/desktop_automation` in place.

**Target path:** `skill/desktop_automation`

**Key success definition:** the Skill can robustly minimize active or specified application windows in realistic desktop scenes by combining window APIs, bounded scene perception, constrained visual fallback, retry, and verification rather than relying on coarse screenshot matching alone.