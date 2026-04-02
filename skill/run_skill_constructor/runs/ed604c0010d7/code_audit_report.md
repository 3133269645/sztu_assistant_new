# 代码审计报告 — `skill/desktop_automation`

## 一、审查范围
- 目标 Skill：`skill/desktop_automation/`
- 审查文件：
  - `skill/desktop_automation/use_manual.py`
  - `skill/desktop_automation/tool.py`
  - `skill/desktop_automation/config.jsonl`
  - `skill/desktop_automation/script/models.py`
  - `skill/desktop_automation/script/runtime_state.py`
  - `skill/desktop_automation/script/logging_utils.py`
  - `skill/desktop_automation/script/safety.py`
  - `skill/desktop_automation/script/app_control.py`
  - `skill/desktop_automation/script/screenshot.py`
  - `skill/desktop_automation/script/vision_match.py`
  - `skill/desktop_automation/script/mouse_keyboard.py`
  - `skill/desktop_automation/script/workflow.py`
- 参考材料：本轮消息内嵌的 `requirement.md`、`skill_plan.md`、`dev_completion.md`、`acceptance_report.md`

## 二、规范符合性审查
### 1. 目录与文件结构
- 已具备 `use_manual.py`、`tool.py`、`script/`、`config.jsonl`、`requirements.txt`，与 skill_standard 要求一致。
- 主要业务逻辑位于 `script/`，未见将大段实现堆入 `tool.py` 的问题。

### 2. `use_manual.py`
- `name = "desktop_automation"`，为 ASCII 英文命名，符合规范。
- `description` 为英文，风格与工具描述一致，符合规范。
- 提供 `return_prompt()`，内容清晰说明适用场景、推荐调用顺序与安全注意事项，符合规范。

### 3. `tool.py`
- 存在 `SKILL_ID`、`TOOLS` / `tool_description`、`FUNCTION_REGISTRY`，符合规范。
- `tool.py` 以导入 `script/` 实现并直接注册函数为主，整体属于薄入口。
- 工具命名均为英文且与需求/计划约定一致。

### 4. `script/` 职责拆分
- `app_control.py`、`mouse_keyboard.py`、`screenshot.py`、`vision_match.py`、`workflow.py`、`safety.py` 等拆分清晰。
- 结构符合 skill_standard 中“实现放在 `script/`，`tool.py` 仅做暴露与注册”的要求。

## 三、安全与稳健性审查
### 1. 已落实的安全措施
- **启动命令白名单**：`ensure_allowed_command()` 基于 `config.jsonl` 中 `allowed_commands` 限制可启动程序，能阻止未授权命令启动。
- **危险热键黑名单**：`ensure_hotkeys_allowed()` 对 `alt+f4`、`win+d`、`win+l`、`ctrl+alt+delete` 做阻断。
- **右键开关**：`ensure_button_allowed()` 支持按配置禁用右键。
- **坐标/区域边界校验**：`validate_coordinates()`、`validate_region()` 对屏幕范围进行约束。
- **动作节流**：`enforce_action_interval()` 能降低过快连发带来的误操作风险。
- **失败日志与错误截图**：`workflow.py` 在失败时可写入 `steps.jsonl`/`summary.json` 并抓取错误截图，具备一定可审计性。

### 2. 发现的问题

#### 发现 1：窗口匹配存在“默认回退到任意窗口”的危险行为
- **严重级别**：中
- **位置**：`skill/desktop_automation/script/app_control.py` 中 `_match_window()`
- **说明**：
  - `_match_window()` 在 `title`、`title_contains` 都未命中时，会执行 `return windows[0] if windows else None`。
  - 这意味着：
    - `desktop_focus_window()` 在未提供明确条件、或条件未命中时，可能激活第一个可见窗口；
    - `take_screenshot(mode="window")` / `find_image(window_title=...)` 等依赖 `_match_window()` 的能力，也可能在条件不充分时误操作/误截图到非目标窗口。
- **风险**：
  - 违反“优先显式目标”的安全预期；
  - 在桌面自动化场景中，误聚焦/误截图错误窗口属于高概率安全与稳定性问题，尤其当屏幕上存在敏感窗口时。
- **建议**：
  - 当调用方显式传入了 `title` 或 `title_contains` 但未匹配成功时，应返回 `None`，不要退回首个窗口；
  - 对未提供任何筛选条件的调用，也建议要求明确指定目标，或由上层先调用 `desktop_list_windows` 再选择。

#### 发现 2：`process_name` 参数仅保留接口，实际未按计划实现真实进程级过滤
- **严重级别**：低
- **位置**：
  - `skill/desktop_automation/script/app_control.py` 中 `focus_window()` 直接 `del process_name`
  - `list_windows()` 中 `process_name` 实际只是对窗口标题做字符串包含匹配
- **说明**：
  - 该参数已暴露在工具 schema 中，但当前不是基于真实进程名做过滤。
  - 这与接口语义存在偏差，容易让调用方误以为可以基于进程级准确定位窗口。
- **风险**：
  - 主要是行为误解与稳定性问题，不构成直接安全阻塞。
- **建议**：
  - 若短期不支持真实进程过滤，应在工具描述/返回消息中明确说明“当前仅标题级匹配”；
  - 后续可接入真实窗口句柄到进程名映射，实现真正的 `process_name` 过滤。

#### 发现 3：日志与返回结果可能记录敏感输入文本/绝对路径，缺少脱敏策略
- **严重级别**：低
- **位置**：
  - `keyboard_type()` 返回中直接包含 `text`
  - `workflow.py` 将完整 `step` 和 `result` 追加到 `steps.jsonl`
  - 截图路径、模板路径、命令参数等会被写入日志与返回结果
- **说明**：
  - 当前实现强调可审计性，但未对潜在敏感文本（例如用户输入的账号、临时口令、文档路径）进行脱敏。
- **风险**：
  - 若 workflow 被用于敏感桌面操作，日志文件可能成为二次泄露面。
- **建议**：
  - 为输入文本、命令参数、截图/模板路径增加可选脱敏或最小化记录策略；
  - 至少在文档中明确提示“不要将凭据直接写入 workflow 日志场景”。

### 3. 未发现的高危问题
- 未发现硬编码密钥、令牌、密码。
- 未发现明显的任意文件写入到 Skill 外路径的逻辑；当前产物目录由 `runtime_state.resolve_artifacts_dir()` 限定在 Skill 目录内。
- 未发现直接拼接 shell 命令并通过 shell 执行的高危模式；`subprocess.Popen(cmd, cwd=...)` 使用列表参数，风险相对可控。
- 未发现明显未受控外网访问逻辑。

## 四、可维护性审查
- 模块边界整体清晰，可维护性较好。
- `tool.py` 直接注册 `script/` 函数，简洁明了。
- 配置默认值同时存在于 `config.jsonl` 与 `runtime_state.DEFAULT_CONFIG`，属于合理兜底，但后续需注意双处维护一致性。
- `rollback_on_failure` 已按开发说明明确保留参数但未实现真实回滚，代码中通过 `del rollback_on_failure` 显式忽略，属于可接受的已知限制；建议后续在用户文档继续明确，避免误用。
- 本次只读编译复核命令因当前工具工作目录与开发记录不一致，未能直接复现 `skill/...` 相对路径检查；不影响基于源码内容的静态审计结论。

## 五、结论
**结论：通过（含建议）**

该 Skill 的目录结构、命名、薄入口设计、`script/` 拆分方式均符合 skill_standard；安全控制基础较完整，未见阻塞上线的高危漏洞。

需重点关注的是：**窗口匹配回退到首个窗口** 的行为会带来误聚焦、误截图、误操作风险，建议在后续迭代中优先修正。其余问题以接口语义清晰化、日志脱敏增强为主，当前不构成阻塞。