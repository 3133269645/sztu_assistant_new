# 第4轮测试验收报告

本轮结论：**通过**。

## 测试步骤与结果

1. 语法检查
   - 命令：`python -m py_compile desktop_automation\tool.py desktop_automation\use_manual.py desktop_automation\script\window_perception.py desktop_automation\script\window_actions.py`
   - 结果：通过，返回码 `0`。

2. 注册项检查
   - 命令：`python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print(sorted([k for k in tool.FUNCTION_REGISTRY.keys() if 'minimize' in k or 'scene' in k or 'window_control' in k or 'show_desktop' in k]))"`
   - 实际输出：`['desktop_analyze_desktop_scene', 'desktop_click_window_control', 'desktop_minimize_current_window', 'desktop_minimize_window', 'desktop_show_desktop']`
   - 结果：计划中的关键入口均已注册。

3. 桌面场景分析
   - 命令：`python -c "import sys, json; sys.path.insert(0, r'desktop_automation'); from script.window_perception import analyze_desktop_scene; result = analyze_desktop_scene(include_candidates=False); print(json.dumps(result, ensure_ascii=False))"`
   - 实际输出摘要：
     - `"ok": true`
     - `"active_window": {"title": "Program Manager"...}`
     - 包含 `title_bar_region`、`top_right_control_cluster`、`window_controls`、`taskbar`、`desktop_visible` 等结构化区域。
   - 结果：桌面整体感知能力可用，且能输出窗口控件簇与任务栏/桌面区域信息。

4. 当前窗口最小化
   - 命令：`python -c "import sys, json; sys.path.insert(0, r'desktop_automation'); from script.window_actions import minimize_current_window; result = minimize_current_window(); print(json.dumps(result, ensure_ascii=False, indent=2))"`
   - 本轮实际输出关键片段：
     - `"ok": true`
     - `"strategy": "visual_control_region_click"`
     - `"verification": "scene_window_changed"`
     - `"target_resolution": "foreground_is_desktop_shell"`
     - `"window": {"title": "设置"...}`
   - 结果：相较上一轮已修复。当前前景为桌面壳窗口时，不再错误地对 `Program Manager` 做超时点击，而是成功回退到最近可最小化应用窗口并完成最小化验证。

5. 指定窗口最小化
   - 命令：`python -c "import sys, json; sys.path.insert(0, r'desktop_automation'); from script.window_actions import minimize_window; result = minimize_window(title='设置'); print(json.dumps(result, ensure_ascii=False))"`
   - 实际输出关键片段：
     - `"ok": true`
     - `"strategy": "visual_control_region_click"`
     - `"verification": "foreground_switched"`
   - 结果：指定窗口右上角最小化按钮识别与点击链路通过。

6. 显示桌面
   - 命令：`python -c "import sys, json; sys.path.insert(0, r'desktop_automation'); from script.window_actions import show_desktop; result = show_desktop(); print(json.dumps(result, ensure_ascii=False))"`
   - 实际输出关键片段：
     - `"ok": true`
     - `"strategy": "enumerate_and_minimize"`
     - `"verification": "desktop_shell_active"`
     - `"hotkey_result": {"ok": false, "message": "Hotkey 'win+d' is blocked by policy."}`
   - 结果：在系统策略阻止 `Win+D` 的情况下，仍能通过枚举并最小化窗口成功显示桌面，且顶层成功校验语义已为正向值，不再是上一轮的问题状态。

## 结论
- 本轮关键缺陷已修复：`desktop_minimize_current_window()` 不再把桌面壳窗口当作普通应用错误处理。
- `desktop_show_desktop()` 的成功语义已统一为正向验证值。
- 与需求/计划对应的核心场景——桌面场景分析、当前窗口最小化、指定窗口最小化、显示桌面——本轮实测均通过。

验收结论：**通过，建议进入下游代码审计阶段**。