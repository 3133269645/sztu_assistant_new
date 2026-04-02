# 代码审计报告

## 一、审查范围
- 目标 Skill：`skill/desktop_automation/`
- 重点审查文件：
  - `skill/desktop_automation/use_manual.py`
  - `skill/desktop_automation/tool.py`
  - `skill/desktop_automation/script/app_control.py`
  - `skill/desktop_automation/script/platform_guard.py`
  - `skill/desktop_automation/script/mouse_keyboard.py`
  - `skill/desktop_automation/script/presets.py`
  - `skill/desktop_automation/script/safety.py`
  - `skill/desktop_automation/script/workflow.py`
- 对照依据：用户消息内嵌的 `requirement.md`、`skill_plan.md`、`dev_completion.md`、`acceptance_report.md`

## 二、规范符合性
1. **目录结构**
   - 已采用 `use_manual.py` + `tool.py` + `script/` 的标准结构，符合 skill_standard。
   - 业务实现主要位于 `script/` 下，`tool.py` 主要承担导入、工具描述与注册表职责，整体符合“薄入口”要求。

2. **命名与元数据**
   - `use_manual.py` 中 `name = "desktop_automation"`，为 ASCII 英文命名，符合规范。
   - `description` 与 `return_prompt` 为英文，且明确标注 Windows-only、坐标优先/图像回退，符合计划与规范要求。

3. **注册与工具暴露**
   - `tool.py` 中存在 `SKILL_ID = "desktop_automation"`、`TOOLS`、`FUNCTION_REGISTRY`，注册形态完整。
   - `FUNCTION_REGISTRY` 键名与工具定义一致，结构清晰。

4. **需求映射情况**
   - Windows-only：`platform_guard.ensure_windows()` 在多处入口中使用，具备失败前置检查。
   - 坐标优先、图像回退：`mouse_keyboard._resolve_target()` 的控制流与描述一致。
   - 预置动作：`open_wechat`、`open_browser`、`open_folder` 已实现。
   - 注册结果：`register_skill()` 返回 `registered_skill_id="desktop_automation"`，与验收记录一致。

## 三、安全与稳健性审计
### 1. 正向发现
- **命令白名单控制存在**：`launch_app()` 调用 `ensure_allowed_command()`，对桌面启动命令实施白名单校验，较好限制了任意命令执行风险。
- **Windows 平台边界明确**：多个关键入口先调用 `ensure_windows()`，可避免非目标平台误运行。
- **坐标合法性校验存在**：`validate_coordinates()` 对屏幕边界进行检查，降低误操作风险。
- **工作流步数受限**：`validate_workflow_steps()` 对步骤数量和结构做了基本约束，有助于控制滥用。
- **错误返回结构化**：多数接口通过 `ok()/fail()` 返回结构化结果，便于上层审计与追踪。

### 2. 发现项
#### 发现 1：`cwd` 参数缺少目录边界/存在性校验
- **严重级别**：中
- **位置**：`skill/desktop_automation/script/app_control.py` -> `launch_app()`
- **说明**：
  - `launch_app()` 允许调用方直接传入 `cwd`，并透传给 `subprocess.Popen(cmd, cwd=cwd or None)`。
  - 当前只对白名单中的可执行文件进行了约束，但未对 `cwd` 做存在性、规范化、允许范围等检查。
  - 这不会直接形成任意命令执行，因为命令名仍受控；但可能导致在非预期工作目录下启动受允许程序，带来数据暴露、错误加载本地资源、触发应用侧脚本/插件副作用等风险。
- **建议**：
  - 对 `cwd` 增加 `Path.resolve()` 后的存在性校验；
  - 结合配置限制可允许的工作目录范围；
  - 至少在返回结果中记录规范化后的 `cwd`，增强可审计性。

#### 发现 2：`open_folder()` 对路径仅做存在性校验，缺少访问边界策略
- **严重级别**：中
- **位置**：`skill/desktop_automation/script/presets.py` -> `open_folder()`
- **说明**：
  - 该接口接受任意 `path`，只要本地存在即会调用 `explorer.exe` 打开。
  - 从桌面自动化功能角度这属于预期能力，但若该 Skill 面向更宽泛 agent 调用场景，缺少目录白名单/策略控制，可能被用于浏览敏感目录。
- **建议**：
  - 若产品预期面向受限业务场景，应加入允许目录前缀配置；
  - 或在产品终稿中明确声明：该能力可打开任意本机已存在目录，调用侧需自行进行权限控制。

#### 发现 3：`list_windows()` 的 `process_name` 过滤并未按真实进程名实现
- **严重级别**：低
- **位置**：`skill/desktop_automation/script/app_control.py` -> `list_windows()`、`focus_window()`
- **说明**：
  - `list_windows()` 中 `process_name` 实际是对窗口标题做包含匹配，而不是真实进程名匹配；`focus_window()` 甚至直接 `del process_name`。
  - 这不是直接安全漏洞，但会造成工具参数语义与描述不完全一致，可能误导调用方，影响后续自动化决策。
- **建议**：
  - 若无法获取真实进程名，应在工具描述中删去该参数或明确注明是“标题近似过滤”；
  - 否则补充真实进程名解析实现。

#### 发现 4：注册接口仅返回元数据，不执行真实注册动作
- **严重级别**：低
- **位置**：`skill/desktop_automation/script/presets.py` -> `register_skill()`
- **说明**：
  - `register_skill()` 返回的是“discoverable and registered by skill/registry discover()”的元数据，而不是显式执行注册逻辑。
  - 按当前项目机制这可能是合理设计，但函数名容易让调用方误解为“执行注册”。
- **建议**：
  - 在产品终稿中明确其语义为“返回注册元信息/registered_skill_id”；
  - 或调整工具描述，使其与实际行为完全一致。

## 四、可维护性审计
- `tool.py` 仍保持较纯粹的注册层角色，可维护性良好。
- `presets.py` 中浏览器与微信候选路径逻辑较集中，结构清楚。
- `app_control.py` 中 `process_name` 参数当前为“接口保留但未真实生效”状态，建议后续统一修正，避免接口漂移。
- `run_skill_cmd` 鸟瞰命令未列出 `script/*.py` 文件，说明本次命令仅作为辅助检查，不足以替代源码通读；本报告结论以实际 `read_file` 审读内容为准。

## 五、结论
**结论：通过（含建议）**

该 Skill 整体结构符合项目规范，核心需求点（Windows-only、坐标优先+图像回退、预置动作、注册 ID 返回）已有对应实现，未发现明显的高危漏洞，如硬编码凭据、无约束任意命令执行、明显路径穿越写入等问题。

但仍建议在后续迭代中重点关注：
- `cwd` 的目录边界控制；
- `open_folder()` 的访问范围策略；
- `process_name` 参数语义与实现不一致；
- `register_skill()` 的命名/描述与真实行为对齐。

**是否阻塞上线**：当前审计意见**不阻塞**本轮上线/交付，但建议由产品在终稿中明确能力边界与调用约束。