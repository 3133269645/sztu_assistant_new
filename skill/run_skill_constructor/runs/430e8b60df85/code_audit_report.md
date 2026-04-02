# 代码审计报告

## 审查范围
- 目标 Skill：`skill/browser_automation/`
- 重点文件：
  - `skill/browser_automation/tool.py`
  - `skill/browser_automation/script/selectors.py`
  - `skill/browser_automation/script/interactions.py`
  - `skill/browser_automation/script/interactive_snapshot.py`
- 参考材料：本会话内嵌的 `requirement.md`、`skill_plan.md`、`dev_completion.md`、`acceptance_report.md`
- 只读检查：已执行 `python -m py_compile browser_automation/tool.py browser_automation/script/selectors.py browser_automation/script/interactions.py browser_automation/script/interactive_snapshot.py`，通过；已执行候选生成检查，输出与开发/验收说明基本一致。

## 规范符合性
1. **Skill 结构符合规范**
   - `browser_automation` 仍保持 `use_manual.py`、`tool.py`、`script/`、`config.jsonl` 的既有结构。
   - 本轮审查范围内，核心业务实现位于 `script/` 下，未发现把大段业务逻辑堆叠到 `tool.py` 的情况。

2. **tool.py 仍为薄入口/注册层**
   - `tool.py` 主要包含工具描述、函数导入与 `FUNCTION_REGISTRY` 注册，符合 skill_standard 中“薄封装”要求。
   - `SKILL_ID = "browser_automation"` 为 ASCII 英文命名，工具描述整体为英文，符合规范建议。

3. **实现拆分基本合理**
   - `selectors.py` 负责归一化、候选生成、locator 构造。
   - `interactions.py` 负责高层点击流程、回退、校验与截图。
   - `interactive_snapshot.py` 负责交互元素快照与解析。
   - 分层与 `skill_plan.md`、`dev_completion.md` 描述一致，未见明显越层失控。

## 安全与稳健性审计
### 已确认的正向改进
1. **空 selector 不再直接致命失败**
   - `normalize_locator_request()` 与 `generate_locator_attempts()` 已将“空 selector + 有语义信号”的场景转为候选策略生成，满足需求目标。
   - `build_locator()` 在完全无有效输入时给出更明确错误信息，优于旧版“selector 不能为空”的单点报错。

2. **回退链路更完整**
   - `element_click()` 采用多候选尝试、force click、JS click、snapshot fallback、可选 vision fallback 的分层策略，整体鲁棒性明显提升。
   - 失败时提供 `attempted_strategies`、`errors`、`screenshot_path`、`recommended_next_step`，可审计性较好。

3. **快照侧定位元数据增强**
   - `interactive_snapshot.py` 补充了 `rect.width/height/right/bottom` 与 `center.x/y`，支撑右侧/邻域打分逻辑，符合需求中的相对定位增强方向。

### 发现项
#### 1. 相对语义清洗仍可能保留操作性噪声，影响误命中概率
- **级别**：中
- **位置**：`skill/browser_automation/script/selectors.py`
- **说明**：
  - `_semantic_aliases()` 会保留原始整句，如 `点击右侧的新币我看一下`，同时 `_strip_side_phrases()` 只去除方位短语，未系统去除“点击 / 我看一下 / 帮我 / 打开”等操作性噪声。
  - 当前候选生成中，首批 `text_candidate_exact/partial` 仍会尝试整句文本；虽然这不构成安全漏洞，但会增加无效匹配、误判或页面文本偶然包含整句时的非预期点击风险。
- **影响**：
  - 在复杂页面或资讯流页面中，可能先尝试低质量候选，影响效率与定位准确性。
- **建议**：
  - 增加对常见操作动词/口语尾缀的归一化剥离，优先把候选聚焦到目标实体词，如“新币”。
  - 对整句候选的优先级做下调，避免其排在实体词候选前面。

#### 2. Snapshot fallback 基于文本包含与 side score，缺少更强约束，存在误点相邻元素风险
- **级别**：中
- **位置**：`skill/browser_automation/script/interactions.py`
- **说明**：
  - `_choose_snapshot_candidate()` 当前主要依据 `text/tag/attr` 文本包含与 `_score_element_for_side()` 打分选取候选。
  - 若页面右侧存在多个相似标签/入口（如“新币专区”“新币挖矿”“New Coins FAQ”），算法可能选中语义相近但非用户目标的元素。
  - 当前未见更严格的多特征过滤，例如可点击角色优先级、同类标签激活态排除、锚点邻域约束、候选置信度阈值等。
- **影响**：
  - 对“右侧的新币”类相对指令有帮助，但在高密度页面中仍可能出现误点击，尤其是排行榜/资讯聚合页。
- **建议**：
  - 增加候选分数阈值与 top-N 冲突检测；
  - 将激活态、标签角色、可见文本精确度纳入评分；
  - 当最佳候选与次佳候选差距过小时，返回需确认或走视觉链路，而不是直接点击。

#### 3. 失败截图文件名依赖页面执行 `Date.now()`，虽风险较低，但异常场景下可用性略脆弱
- **级别**：低
- **位置**：`skill/browser_automation/script/interactions.py`
- **说明**：
  - `_capture_failure_screenshot()` 通过 `page.evaluate('() => Date.now()')` 生成文件名的一部分；若页面上下文异常、evaluate 失败，则整个截图流程直接回退为 `None`。
  - 这不是安全问题，但在正需要审计证据的失败场景里，可能降低产物留存概率。
- **建议**：
  - 可考虑在本地 Python 侧补充时间戳/uuid 兜底，而不完全依赖页面 JS 执行。

## 安全检查结论
- **未发现明显高危问题**，包括：
  - 未发现硬编码凭据/密钥；
  - 未发现新增任意文件写入路径拼接风险；
  - 未发现明显命令注入逻辑；
  - 未发现新增不受控外网请求代码；
  - 未发现 `tool.py` 违规承载主要业务实现。
- 当前主要风险集中在**稳健性与误点击控制**，属于浏览自动化场景中的中低风险质量问题，而非阻塞上线的直接安全漏洞。

## 可维护性审计
1. **可维护性整体良好**
   - `LocatorAttempt` 数据结构化较清晰，有利于后续扩展和问题定位。
   - `element_click()` 返回信息更丰富，便于测试、审计和后续产品汇总。

2. **存在一定复杂度上升，需要持续控制**
   - `element_click()` 已成为较重的核心流程，随着 fallback 继续增加，后续可考虑进一步拆分“DOM click executor / snapshot candidate resolver / post verification / failure artifact collector”以控制函数复杂度。
   - 目前尚未达到必须阻塞的程度，但建议作为后续维护项关注。

3. **与开发/验收说明基本一致**
   - 静态源码与 `dev_completion.md`、`acceptance_report.md` 对主要改动点的描述一致，未发现明显“文档声称已实现但源码未落地”的问题。

## 结论
**通过（含建议）**

本轮 `browser_automation` 优化在规范符合性、核心鲁棒性和可审计性上表现良好，已基本满足“修复空 selector、增强相对定位、补充回退与校验”的目标。未发现阻塞上线的高危安全问题；但建议后续继续优化语义噪声清洗与 snapshot 候选误点控制，以进一步降低复杂页面中的误点击概率。