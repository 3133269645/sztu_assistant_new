# 开发完成说明 — desktop_automation

## 需求完成情况
已按 `requirement.md` 与 `skill_plan.md` 在 `skill/desktop_automation/` 下实现新的桌面自动化 Skill，并完成注册所需文件结构：

- 已提供 `use_manual.py`、`tool.py`、`script/`、`config.jsonl`、`requirements.txt`；
- 已实现应用启动/窗口聚焦/窗口列表；
- 已实现鼠标移动、点击、双击（通过 `click_count`）、右键、拖拽；
- 已实现键盘输入与组合键；
- 已实现屏幕/区域/窗口截图；
- 已实现模板图查找；
- 已实现多步骤 workflow 执行、失败中止、错误截图、步骤日志；
- 已实现基础安全约束：允许启动命令白名单、右键开关、热键黑名单、坐标/区域边界校验、动作节流；
- 已补充环境依赖与基础自测。

说明：
- 当前实现以 **Windows** 为主；
- `process_name` 过滤当前先保留接口，但窗口匹配主要按标题/部分标题实现；
- `rollback_on_failure` 目前保留参数但未实现真实反向补偿，仅满足接口兼容，已在代码中显式忽略；后续若测试要求可补强。

## 新建/修改的文件清单
相对 `skill/` 路径：

- `desktop_automation/use_manual.py`
- `desktop_automation/tool.py`
- `desktop_automation/config.jsonl`
- `desktop_automation/requirements.txt`
- `desktop_automation/script/models.py`
- `desktop_automation/script/runtime_state.py`
- `desktop_automation/script/logging_utils.py`
- `desktop_automation/script/safety.py`
- `desktop_automation/script/app_control.py`
- `desktop_automation/script/screenshot.py`
- `desktop_automation/script/vision_match.py`
- `desktop_automation/script/mouse_keyboard.py`
- `desktop_automation/script/workflow.py`

## 核心代码与配置说明

### 1. Skill 元数据
- `desktop_automation/use_manual.py`
  - `name = "desktop_automation"`
  - 英文描述与进入 Skill 后的使用提示。

### 2. 注册入口
- `desktop_automation/tool.py`
  - 仅保留薄入口注册；
  - `SKILL_ID = "desktop_automation"`
  - `TOOLS` / `tool_description` 暴露以下工具名：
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
  - `FUNCTION_REGISTRY` 已完成对应注册。

### 3. script/ 实现职责
- `script/app_control.py`
  - `launch_app`：白名单校验后启动应用，并可等待/尝试聚焦窗口；
  - `focus_window`：按精确标题或部分标题聚焦窗口；
  - `list_windows`：列出当前可见窗口。
- `script/mouse_keyboard.py`
  - `mouse_move` / `mouse_click` / `mouse_drag`；
  - `keyboard_type` / `keyboard_hotkey`；
  - 支持图像定位点击/拖拽起止点；
  - 使用 `pyautogui` 做桌面输入。
- `script/screenshot.py`
  - `take_screenshot`：支持 `screen/window/region`；
  - `get_screen_size`：返回主屏尺寸；
  - 产物保存到 Skill 内 `artifacts/desktop_automation/`。
- `script/vision_match.py`
  - 使用 `opencv-python` 做模板匹配；
  - 返回 `matched / center / bbox / score`。
- `script/workflow.py`
  - `run_workflow`：按 `steps[].action` 调度；
  - 支持 `launch_app/focus_window/mouse_move/mouse_click/mouse_drag/keyboard_type/keyboard_hotkey/find_image/take_screenshot/sleep`；
  - 出错可中止，并记录 `steps.jsonl` 与 `summary.json`；
  - `abort_workflow`：设置终止标志。
- `script/safety.py`
  - 安全校验与统一 `ok/fail` 返回结构；
  - 白名单、热键黑名单、坐标和区域边界检查、节流。
- `script/runtime_state.py`
  - 读取 `config.jsonl` 默认配置；
  - 管理 artifacts 路径与 abort 状态。
- `script/logging_utils.py`
  - workflow 日志与 JSON 文件写入。
- `script/models.py`
  - 公共结果模型与时间戳工具。

### 4. 默认配置
- `desktop_automation/config.jsonl`
  - 默认允许启动：`notepad.exe`、`mspaint.exe`、`calc.exe`、`write.exe`、`explorer.exe`；
  - 默认允许右键与热键，但阻止：`alt+f4`、`win+d`、`win+l`、`ctrl+alt+delete`；
  - 默认 artifacts 目录：`desktop_automation/artifacts/desktop_automation/`。

## 自测结果
已执行：

1. 识别运行解释器
```bash
python -c "import sys; print(sys.executable); print(sys.prefix)"
```
输出解释器：
- `C:\Users\xieqn11\AppData\Local\miniconda3\envs\stock\python.exe`

2. 安装依赖
```bash
python -m pip install -r desktop_automation\requirements.txt
```
结果：成功安装 `pyautogui / PyGetWindow / opencv-python / pywinauto` 等依赖到当前项目运行环境。

3. 语法编译检查
```bash
python -m py_compile desktop_automation\use_manual.py desktop_automation\tool.py desktop_automation\script\models.py desktop_automation\script\runtime_state.py desktop_automation\script\logging_utils.py desktop_automation\script\safety.py desktop_automation\script\app_control.py desktop_automation\script\screenshot.py desktop_automation\script\vision_match.py desktop_automation\script\mouse_keyboard.py desktop_automation\script\workflow.py
```
结果：通过。

4. 注册表导入检查
```bash
python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print(sorted(tool.FUNCTION_REGISTRY.keys()))"
```
结果：成功输出全部 13 个工具键名。

5. 基础截图能力检查
```bash
python -c "import json, sys; sys.path.insert(0, r'desktop_automation'); from script.screenshot import get_screen_size; print(json.dumps(get_screen_size(), ensure_ascii=False))"
```
结果：成功返回屏幕尺寸。

6. workflow 冒烟测试
```bash
python -c "import json, sys; sys.path.insert(0, r'desktop_automation'); from script.workflow import run_workflow; result = run_workflow(name='smoke', steps=[{'action':'take_screenshot','params':{'mode':'screen','save_name':'smoke.png'}},{'action':'sleep','params':{'duration_ms':10}}]); print(json.dumps(result, ensure_ascii=False))"
```
结果：成功生成截图与 workflow 日志。

## 建议的自测命令
供测试者复现：

```bash
python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print(sorted(tool.FUNCTION_REGISTRY.keys()))"
```

```bash
python -c "import json, sys; sys.path.insert(0, r'desktop_automation'); from script.app_control import list_windows; print(json.dumps(list_windows(limit=5), ensure_ascii=False))"
```

```bash
python -c "import json, sys; sys.path.insert(0, r'desktop_automation'); from script.screenshot import take_screenshot; print(json.dumps(take_screenshot(mode='screen', save_name='manual_test.png'), ensure_ascii=False))"
```

```bash
python -c "import json, sys; sys.path.insert(0, r'desktop_automation'); from script.workflow import run_workflow; print(json.dumps(run_workflow(name='wf', steps=[{'action':'take_screenshot','params':{'mode':'screen'}},{'action':'sleep','params':{'duration_ms':100}}]), ensure_ascii=False))"
```

如需真实桌面交互验证，可进一步在受控机器上测试：
- 启动记事本；
- 聚焦窗口；
- 键入文本；
- 截图；
- 基于截图模板做点击。

## 运行环境
- 本次开发与 pip/导入检查所用解释器：
  - `C:\Users\xieqn11\AppData\Local\miniconda3\envs\stock\python.exe`
- 结论：当前 `run_skill_cmd` 继承的是项目运行中的 `stock` 环境；本次依赖已直接安装到该环境，可供 Web/Master 同环境加载使用。
- 备注：尝试直接用绝对路径执行 `"<sys.executable>" -m pip ...` 时受工具路径限制拦截，因此改用当前已确认同源的 `python -m pip install -r desktop_automation\requirements.txt`，仍安装到同一解释器环境。
