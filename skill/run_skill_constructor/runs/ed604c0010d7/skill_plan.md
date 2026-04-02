# Skill Plan — desktop_automation

## 1. 需求理解与结论

### 1.1 需求目标
根据 `requirement.md`，需在 `skill/` 下新建并注册一个**桌面操纵 Skill**，用于受控环境中的桌面级自动化，覆盖以下核心能力：

1. 启动/聚焦本地应用窗口；
2. 基于坐标或图像识别进行鼠标移动、点击、双击、右键、拖拽；
3. 键盘输入与组合键；
4. 桌面或指定窗口截图；
5. 执行多步骤桌面自动化流程；
6. 基础安全约束、失败回退与执行日志；
7. 补充合理的接口设计、异常处理、权限与环境说明、测试用例与使用文档。

### 1.2 复用 vs 新建分析
- 已有 Skill：`browser_automation`、`pdf_maker_skill`、`us_stock_market_analysis`。
- 其中 **`browser_automation` 仅覆盖浏览器内自动化**，不覆盖原生桌面应用启动/窗口聚焦/系统级鼠标键盘/桌面截图等能力。
- 因此：**不能直接复用为最终方案，应新建桌面自动化 Skill。**
- 可借鉴点：
  - `browser_automation/use_manual.py` 的英文命名、清晰行为提示；
  - `browser_automation/tool.py` 的“薄入口 + TOOLS + FUNCTION_REGISTRY”结构；
  - 将主要实现拆分到 `script/` 目录的方式。

## 2. 建议 Skill 标识与目录规划

### 2.1 Skill 目录名
建议新建目录：

- `skill/desktop_automation/`

### 2.2 对外标识
- `use_manual.py`
  - `name = "desktop_automation"`
  - `description`：英文，描述为 desktop-level automation for launching/focusing apps, mouse/keyboard control, screenshots, and scripted workflows.
- `tool.py`
  - `SKILL_ID = "desktop_automation"`

### 2.3 目录结构
按规范规划如下：

```text
skill/desktop_automation/
├─ use_manual.py
├─ tool.py
├─ config.jsonl                  # 可选，建议提供默认安全配置
├─ requirements.txt             # 若使用 pyautogui / pygetwindow / pillow / pywinauto / opencv-python 等
└─ script/
   ├─ app_control.py            # 启动应用、窗口查找、聚焦、激活、关闭/最小化/恢复等
   ├─ mouse_keyboard.py         # 鼠标移动/点击/双击/右键/拖拽，键盘输入/热键
   ├─ vision_match.py           # 模板匹配、屏幕区域识别、坐标定位
   ├─ screenshot.py             # 全屏/区域/窗口截图
   ├─ workflow.py               # 多步骤流程编排与执行
   ├─ safety.py                 # 白名单、危险动作校验、坐标边界、节流、failsafe
   ├─ logging_utils.py          # 执行日志、步骤日志、错误摘要、产物路径
   ├─ models.py                 # 参数模型/统一结果结构（可选）
   └─ runtime_state.py          # 会话状态、默认配置、执行上下文（可选）
```

说明：
- **`tool.py` 只保留 Master 入口函数与注册，不放主要业务实现。**
- 主要逻辑全部落在 `script/`。

## 3. 接口设计（开发应按此实现）

以下为建议入口清单；名称英文化，适合 Master 调用。

## 3.1 应用与窗口管理

### `desktop_launch_app`
用途：启动本地应用或文档。

建议参数：
- `command: string` 启动命令、可执行文件路径或文档路径
- `args: array[string] | null` 启动参数
- `cwd: string | null`
- `wait_for_window: boolean = true`
- `window_title: string | null`
- `timeout_ms: integer | null`

返回重点：
- `ok`
- `pid`
- `window_found`
- `window_title`
- `message`

### `desktop_focus_window`
用途：按标题、部分标题或进程信息聚焦窗口。

建议参数：
- `title: string | null`
- `title_contains: string | null`
- `process_name: string | null`
- `timeout_ms: integer | null`

返回重点：
- `ok`
- `window_title`
- `bounds`
- `message`

### `desktop_list_windows`
用途：列出可见窗口，辅助定位目标。

建议参数：
- `title_contains: string | null`
- `process_name: string | null`
- `limit: integer = 20`

## 3.2 鼠标动作

### `desktop_mouse_move`
建议参数：
- `x: integer`
- `y: integer`
- `duration_ms: integer | null`

### `desktop_mouse_click`
建议参数：
- `x: integer | null`
- `y: integer | null`
- `button: string = "left"` (`left/right/middle`)
- `click_count: integer = 1`
- `target_image: string | null`
- `confidence: number | null`
- `search_region: object | null`
- `move_before_click: boolean = true`

说明：
- 允许坐标点击；
- 允许基于图像模板识别后点击；
- 双击通过 `click_count=2` 或单独工具实现均可，优先统一到同一入口。

### `desktop_mouse_drag`
建议参数：
- `start_x: integer | null`
- `start_y: integer | null`
- `end_x: integer | null`
- `end_y: integer | null`
- `start_image: string | null`
- `target_image: string | null`
- `duration_ms: integer | null`
- `button: string = "left"`

## 3.3 键盘动作

### `desktop_keyboard_type`
建议参数：
- `text: string`
- `interval_ms: integer | null`
- `press_enter: boolean = false`

### `desktop_keyboard_hotkey`
建议参数：
- `keys: array[string]`

示例：`["ctrl", "s"]`、`["alt", "tab"]`

## 3.4 图像识别与截图

### `desktop_find_image`
用途：在全屏、区域或指定窗口截图中查找模板。

建议参数：
- `image_path: string`
- `confidence: number | null`
- `search_region: object | null`
- `window_title: string | null`
- `grayscale: boolean | null`

返回重点：
- `ok`
- `matched`
- `center`
- `bbox`
- `score`

### `desktop_take_screenshot`
用途：桌面、区域或窗口截图。

建议参数：
- `mode: string` (`screen/window/region`)
- `window_title: string | null`
- `region: object | null`（`x/y/width/height`）
- `save_name: string | null`
- `return_base64: boolean = false`

返回重点：
- `ok`
- `path`
- `size`
- `window_title`

## 3.5 多步骤工作流

### `desktop_run_workflow`
用途：执行多步骤桌面流程。

建议参数：
- `name: string | null`
- `steps: array[object]`
- `stop_on_error: boolean = true`
- `rollback_on_failure: boolean = false`
- `take_screenshot_on_error: boolean = true`

步骤建议支持的 `action`：
- `launch_app`
- `focus_window`
- `mouse_move`
- `mouse_click`
- `mouse_drag`
- `keyboard_type`
- `keyboard_hotkey`
- `find_image`
- `take_screenshot`
- `sleep`

返回重点：
- `ok`
- `workflow_name`
- `step_results`
- `failed_step_index`
- `log_path`
- `error_screenshot`

## 4. tool.py 入口清单建议

`tool.py` 应只做薄封装与注册，建议暴露如下工具：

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

如开发认为需要补充：
- `desktop_get_screen_size`
- `desktop_abort_workflow`

可作为次要增强，但非必须。

## 5. script/ 模块职责细化

### `script/app_control.py`
负责：
- 调用系统命令/子进程启动应用；
- 根据窗口标题、进程名查找窗口；
- 聚焦、激活、恢复最小化窗口；
- 必要时等待窗口出现。

### `script/mouse_keyboard.py`
负责：
- 鼠标移动、单击、双击、右键、拖拽；
- 键盘输入与组合键；
- 动作节流和基础 failsafe。

### `script/vision_match.py`
负责：
- 读取模板图；
- 对当前桌面/窗口/区域截图做模板匹配；
- 返回匹配坐标、评分、边界框；
- 找不到时给出结构化失败信息。

### `script/screenshot.py`
负责：
- 全屏截图；
- 指定窗口截图；
- 指定区域截图；
- 保存到 `artifacts` 下可追踪目录。

### `script/workflow.py`
负责：
- 执行 `steps` 数组；
- 统一步骤调度；
- 遇错停止、可选回退、日志收集；
- 输出整体执行结果。

### `script/safety.py`
负责：
- 安全白名单校验（允许启动的应用、允许操作的路径、是否允许右键/热键等）；
- 坐标边界检查；
- 防止高风险组合键误触；
- 执行前确认配置是否允许。

### `script/logging_utils.py`
负责：
- 每步日志；
- 异常堆栈摘要；
- 错误截图路径；
- workflow 总结日志。

## 6. 默认实现假设

为避免反复确认，产品侧给出以下默认假设：

1. **优先支持 Windows 桌面环境**，因为会话路径和“桌面操纵”语境更符合本地 Windows。若开发实现可跨平台，可在文档中注明；但验收以 Windows 可用为主。
2. 图像识别优先采用常见 Python 方案（如 `opencv-python` + `Pillow`），鼠标键盘控制优先采用桌面自动化常用库（如 `pyautogui` / `pywinauto` / `pygetwindow` 组合，具体由开发落地）。
3. 所有截图、日志、错误现场产物应落到本项目可追踪目录（如 Skill 自身约定的 `artifacts` 子目录或现有统一产物目录），并在返回结果中给出路径。
4. Workflow 暂不要求图形化 DSL；以 JSON `steps` 数组即可。
5. 不做“完全开放的任意系统控制”，而是以**受控环境、可审计、可限制**为原则。

## 7. 安全与权限规划

开发必须落实以下约束：

### 7.1 安全控制
- 默认仅允许受控环境执行；
- 应提供白名单/限制项，至少包括：
  - 允许启动的应用路径或命令前缀；
  - 允许截图的范围说明；
  - 是否允许高风险快捷键；
- 禁止默认执行破坏性系统命令；
- 对坐标越界、空屏幕尺寸、窗口不存在、模板图缺失等情况做显式报错。

### 7.2 失败回退
- 工作流在失败时至少支持：
  - 停止后续步骤；
  - 记录失败步骤；
  - 自动截取错误现场；
  - 返回明确错误原因；
- 若实现回退，建议从低风险能力开始，例如：
  - 失败时尝试聚焦原窗口；
  - 输入失败前先记录当前窗口状态；
  - 不要求复杂“撤销全部系统状态”。

### 7.3 权限与环境说明
使用文档中应明确：
- 桌面自动化通常要求**本地可见桌面会话**；
- 远程无头/锁屏状态下部分能力可能不可用；
- 某些系统或安全软件可能拦截输入模拟；
- 若使用图像匹配，对分辨率、缩放比例、主题变化敏感；
- 如依赖第三方库，需要在 `requirements.txt` 中列明，由开发按规范安装并记录解释器路径。

## 8. 配置规划

建议提供 `config.jsonl` 默认配置，至少包含以下思想：

- `allowed_apps`: 允许启动的应用白名单；
- `default_timeout_ms`: 默认超时；
- `screenshot_on_error`: 失败是否自动截图；
- `log_level`: 默认日志等级；
- `enable_image_match`: 是否启用图像识别；
- `failsafe_enabled`: 是否启用鼠标移动到角落即中止的保护；
- `max_workflow_steps`: 工作流最大步数；
- `blocked_hotkeys`: 默认禁用的危险快捷键列表。

## 9. use_manual.py 规划

`use_manual.py` 应向模型说明：

- 这是一个**桌面级自动化 Skill**；
- 推荐调用顺序：
  1. `desktop_list_windows` / `desktop_launch_app`
  2. `desktop_focus_window`
  3. `desktop_find_image` 或直接坐标操作
  4. `desktop_mouse_click` / `desktop_keyboard_type`
  5. `desktop_take_screenshot`
  6. `desktop_run_workflow` 用于重复多步骤流程
- 优先小步、可验证、可截图；
- 在不确定控件位置时，优先截图或图像识别，不要盲点；
- 涉及高风险操作时，遵循受控环境原则。

## 10. 异常处理要求

开发实现时至少覆盖以下异常：

- 应用启动失败；
- 窗口未找到/无法聚焦；
- 屏幕坐标非法或超出边界；
- 图像模板不存在/无法读取；
- 图像未匹配到目标；
- 键盘/鼠标控制被系统拒绝；
- 截图失败；
- 工作流步骤定义非法；
- 依赖库缺失。

返回应尽量结构化，至少包括：
- `ok: bool`
- `message: str`
- `error_code: str | null`
- `details: object | null`

## 11. 测试与验收标准

## 11.1 最低测试用例
开发/测试阶段应至少覆盖：

1. **启动应用**：可成功启动如记事本或计算器，并返回窗口信息；
2. **窗口聚焦**：可将目标窗口切到前台；
3. **坐标点击**：在已知区域完成单击/双击/右键；
4. **键盘输入**：向记事本输入文本并触发组合键如 `Ctrl+A`；
5. **全屏截图**：成功输出截图文件；
6. **窗口截图**：对指定窗口输出截图文件；
7. **图像匹配点击**：基于模板定位并点击指定 UI；
8. **工作流执行**：完成一个示例流程（启动记事本 → 输入文本 → 截图）；
9. **失败处理**：错误窗口名、错误图片路径、越界坐标时返回清晰错误；
10. **日志记录**：工作流执行后生成日志并可追踪失败步骤。

## 11.2 验收口径
以下条件同时满足视为通过：

- `skill/desktop_automation/` 按规范存在 `use_manual.py`、`tool.py`、`script/`；
- Skill 被项目发现并可注册；
- 至少覆盖需求中的 6 类核心能力；
- 测试报告包含成功场景与失败场景；
- 使用文档说明依赖、环境限制、示例调用；
- 代码审计无阻断性高风险问题。

## 12. 对开发的实现提醒

1. `tool.py` 中仅保留薄入口、`TOOLS`、`FUNCTION_REGISTRY`，主要逻辑不得堆在此文件；
2. 优先输出结构化结果，避免只返回纯文本；
3. 必须补充使用说明，至少写清：
   - 依赖安装方式；
   - 支持的系统环境；
   - 示例调用 JSON；
   - 安全限制与已知风险；
4. 如果某些能力受运行环境限制，应在文档和返回结果里显式说明，不要静默失败。

## 13. 产出清单预期

开发完成后，预期至少可见：

- `skill/desktop_automation/use_manual.py`
- `skill/desktop_automation/tool.py`
- `skill/desktop_automation/script/*.py`
- `skill/desktop_automation/config.jsonl`（建议）
- `skill/desktop_automation/requirements.txt`（如有第三方依赖）
- 使用说明文档（若开发放在 Skill 目录内，命名自定）
- `runs/ed604c0010d7/dev_completion.md`
- 后续测试与审计报告。

## 14. 一句话执行建议

**结论：新建 `desktop_automation` Skill；以 Windows 桌面自动化为主目标，采用“薄 tool 入口 + script 实现拆分 + 安全白名单 + 日志/错误截图 + workflow 编排”的方案落地。**
