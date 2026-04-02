# Code Audit Report

## 一、审查范围
- 目标 Skill：`skill/desktop_automation`
- 审查依据：用户消息内嵌的 `requirement.md`、`skill_plan.md`、`dev_completion.md`、`acceptance_report.md`
- 重点审查文件：
  - `skill/desktop_automation/use_manual.py`
  - `skill/desktop_automation/tool.py`
  - `skill/desktop_automation/script/text_matching.py`
  - `skill/desktop_automation/script/target_resolution.py`
  - `skill/desktop_automation/script/action_verifier.py`
  - 抽样关联文件：
    - `skill/desktop_automation/script/app_control.py`
    - `skill/desktop_automation/script/ocr_perception.py`
    - `skill/desktop_automation/script/logging_utils.py`
- 只读检查：
  - `python -m py_compile desktop_automation/tool.py desktop_automation/script/text_matching.py desktop_automation/script/target_resolution.py desktop_automation/script/action_verifier.py`
  - `python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print('desktop_resolve_target' in tool.FUNCTION_REGISTRY, 'desktop_open_or_focus_target' in tool.FUNCTION_REGISTRY, 'desktop_verify_target' in tool.FUNCTION_REGISTRY)"`

## 二、规范符合性
### 1. Skill 结构与注册
- `use_manual.py`、`tool.py`、`script/` 目录均存在，符合 skill_standard 目录规范。
- `use_manual.py` 中：
  - `name = "desktop_automation"`，为 ASCII 英文命名，符合规范。
  - `description` 为英文描述，符合规范建议。
  - `return_prompt()` 可调用，符合规范。
- `tool.py` 中：
  - 导出了 `TOOLS` 与 `FUNCTION_REGISTRY`，符合注册规范。
  - 入口层保持薄封装，主体业务逻辑位于 `script/` 下，符合“tool.py 不堆积业务实现”的要求。
  - `from script... import ...` 的导入方式符合规范。
- 静态编译通过，且 `desktop_resolve_target`、`desktop_open_or_focus_target`、`desktop_verify_target` 已正确注册。

### 2. 本轮改动与计划一致性
- `text_matching.py`、`target_resolution.py`、`action_verifier.py` 的改动与 `dev_completion.md` 中声称内容整体一致：
  - 新增统一候选有效性阈值判断；
  - 低置信度与歧义场景已区分；
  - 校验链路失败原因细化；
  - 增强了观测字段输出。
- 从实现看，当前对“先识别再操作再校验”的链路已有基础支撑，和需求方向一致。

## 三、安全与稳健性审查
### 1. 正向观察
- `app_control.launch_app()` 在启动应用前调用 `ensure_allowed_command(command)`，具备一定命令白名单/安全边界意识，未发现直接无约束执行任意命令的代码迹象。
- OCR 能力在 `ocr_perception.py` 中做了可选依赖判断；缺少依赖时返回结构化结果而非直接崩溃，稳健性较好。
- `target_resolution.resolve_target()` 与 `action_verifier.verify_window_target()` 对低置信度、歧义、无候选场景均有明确字段输出，降低了上层误判风险。
- 未发现明显的凭据硬编码、密钥写死、显式外网请求、危险反序列化、任意文件写入等高风险问题。

### 2. 发现项
#### 发现 1：`resolve_target()` 的 `target_type` 参数当前未真正参与候选过滤与策略约束
- 严重级别：中
- 位置：`skill/desktop_automation/script/target_resolution.py`
- 说明：
  - 函数签名与工具参数公开了 `target_type`（`application` / `file` / `folder` / `desktop_element` / `any`），但当前实现里仅把该值原样写回返回结构；
  - 候选收集仍主要来自窗口 API、scene、OCR，且未基于 `target_type` 做明确过滤或差异化排序；
  - 这意味着当调用方声明要找“file/folder”时，依然可能优先返回应用窗口类候选，存在误操作前置风险。
- 影响：
  - 与需求中“文件/文件夹对象识别”语义边界不完全一致；
  - 若上层直接信任 `matched_target` 并执行操作，可能出现类型错配。
- 建议：
  - 按 `target_type` 对候选进行过滤、加权或分流；
  - 至少在无法满足目标类型时返回显式失败原因，而不是复用通用解析结果。

#### 发现 2：OCR 截图文件名固定，存在并发覆盖与审计可追溯性不足问题
- 严重级别：低
- 位置：`skill/desktop_automation/script/target_resolution.py` 中 `_ocr_candidates()`
- 说明：
  - OCR 前截图使用固定文件名 `target_resolution_ocr.png`；
  - 在并发调用或短时间多次调用时，可能发生覆盖，影响调试复盘与日志可追溯性；
  - 这不属于直接安全漏洞，但会削弱“不可篡改性/可审计性”。
- 建议：
  - 使用带时间戳或 run id 的唯一文件名；
  - 或将该截图路径纳入结构化日志统一管理。

#### 发现 3：`open_or_focus_target()` 在 focus 失败但 verify 成功/或反之时的状态表达较粗
- 严重级别：低
- 位置：`skill/desktop_automation/script/target_resolution.py`
- 说明：
  - 当前 `ok` 基于 `focus.get("ok") and verification.get("verified")` 或 `launch.get("ok") and verification.get("verified")`；
  - 但返回 `message` 主要取决于 focus/launch 是否成功，未完整表达“双阶段部分成功”的情况；
  - 这不是安全漏洞，但对上层编排来说可观测性略弱，可能导致错误恢复策略不够精准。
- 建议：
  - 将“动作成功但校验失败”“动作失败但目标已处于正确状态”等情形分别编码；
  - 补充更细粒度 `failure_reason` 或 `state_transition` 字段。

## 四、可维护性审查
- `text_matching.py` 中统一了置信度评估逻辑，减少了不同模块各自判断带来的规则漂移，属于可维护性正向改进。
- `target_resolution.py` 目前已承担候选收集、OCR 触发、评分、消息拼装、打开/聚焦流程编排等多种职责，后续继续扩展文件/桌面元素识别时，存在单文件继续膨胀的风险。
- `logging_utils.py` 已提供 `make_resolution_log()`，但本次抽样实现中未见 `resolve_target()` / `open_or_focus_target()` 显式调用该日志封装落盘；从“需求强调日志与可观测性”的角度看，当前更偏“返回结构可观测”，而不完全等同于“关键操作日志已系统化落盘”。此项更偏能力完善建议，当前不作为阻塞问题。

## 五、与开发说明/验收结论的一致性
- 已核对到：
  - `text_matching.py` 中存在 `DEFAULT_EFFECTIVE_SCORE_THRESHOLD`、`DEFAULT_HIGH_CONFIDENCE_SCORE_THRESHOLD`、`DEFAULT_AMBIGUITY_GAP_THRESHOLD` 与 `evaluate_candidate_confidence()`；
  - `target_resolution.py` 返回了 `effective_candidates`、`noise_candidates`、`low_confidence`、`failure_reason`、`top_score`、`effective_score_threshold`、`filtered_out_count` 等字段；
  - `action_verifier.py` 返回更细粒度的 `reason`，与 `dev_completion.md`、`acceptance_report.md` 描述一致。
- 未发现“开发说明宣称已实现但源码不存在”的明显不一致。

## 六、结论
**结论：通过（含建议）**

- 该 Skill 本轮改动总体符合 skill_standard 规范，工具注册正常，静态编译通过。
- 抽样代码未发现明显高危安全问题；当前主要问题集中在：
  1. `target_type` 已公开但尚未形成严格的解析边界；
  2. OCR 调试截图命名的并发可追溯性不足；
  3. 部分动作与校验状态的结果表达还可细化。
- 上述问题**目前不构成强阻塞上线项**，但建议产品在终稿中标注为后续优化关注点，尤其是 `target_type` 语义兑现问题，避免调用方对“文件/文件夹目标解析”能力产生过度预期。