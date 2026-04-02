# 第1轮测试

结论：本轮验收不通过，需要继续调优 `skill/desktop_automation`。

## 本轮执行的测试
1. `python -m compileall desktop_automation`
   - 结果：通过，返回 `Listing 'desktop_automation'...`，无报错。
2. `python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print(sorted(tool.FUNCTION_REGISTRY.keys()))"`
   - 结果：通过，新增入口已注册，输出中包含 `desktop_resolve_target`、`desktop_open_or_focus_target`、`desktop_verify_target`。
3. `python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.text_matching import score_text_match; print(score_text_match('微信', 'WeChat'))"`
   - 结果：通过，输出包含 `{'score': 0.95, 'reasons': ['alias_match']`，说明中英文别名匹配基础能力存在。
4. `python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.target_resolution import resolve_target; print(resolve_target('notepad', include_ocr=False, limit=5))"`
   - 结果：失败，未能合理解析目标。
5. `python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.action_verifier import verify_window_target; print(verify_window_target('notepad', timeout_ms=800))"`
   - 结果：失败，校验阶段返回超时。

## 发现的问题

### 1. 目标解析在“明显未命中”场景下返回大量低分无关候选，歧义判定不合理
- 复现命令：
  - `python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.target_resolution import resolve_target; print(resolve_target('notepad', include_ocr=False, limit=5))"`
- 本轮实际现象：
  - 输出中为 `{'ok': False, 'message': 'No unambiguous target was resolved.' ... 'ambiguous': True ...}`
  - 但候选列表首项却是当前窗口 `skill_standard.md - sztu_new - Cursor`，且只有极低分：`'match_score': 0.06`
  - 同时还混入 `Program Manager`、`WeMail`、`Microsoft Edge` 等无关窗口，分数仅 `0.02 ~ 0.06`。
- 问题判断：
  - 当所有候选都只是极低分噪声时，应判定为“未找到有效候选”或“低置信度未命中”，而不是标成 `ambiguous=True`。
  - 当前实现会把低相关候选当成“歧义候选”，容易误导上层流程，影响“先识别再操作再校验”的准确性，也不利于后续自动点击/聚焦。
- 期望行为：
  - 为 `resolve_target()` 增加最低有效匹配阈值/候选过滤；
  - 当最高分明显低于阈值时，应返回“未命中”且 `ambiguous=False`，并给出明确失败原因（如 low_confidence / no_effective_candidate）；
  - 候选列表应优先过滤掉这类明显无关的窗口，或至少在返回结构中区分“噪声候选”和“有效候选”。

### 2. 校验能力 `verify_window_target()` 同样把低分噪声候选当作歧义对象，导致超时结果可观测性不足
- 复现命令：
  - `python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.action_verifier import verify_window_target; print(verify_window_target('notepad', timeout_ms=800))"`
- 本轮实际现象：
  - 输出为 `{'ok': False, 'verified': False, 'reason': 'window_verification_timeout' ...}`
  - `observations` 中连续多轮都显示 `ambiguous': True`，但排序候选仍是 `skill_standard.md - sztu_new - Cursor`，其 `match_score` 仅 `0.05`，后续仍是 `Program Manager`、`WeMail` 等无关窗口。
- 问题判断：
  - 校验阶段没有把“低置信度未命中”和“高相似度多候选歧义”区分开，导致 reason 只有笼统的 `window_verification_timeout`，无法准确表达失败根因。
  - 这不满足需求中“失败时返回明确失败原因与最后观测状态”“补充日志与可观测性”的要求。
- 期望行为：
  - `verify_window_target()` 应在观测结果中区分：
    - 真歧义：多个候选高分接近；
    - 低分未命中：所有候选都低于有效阈值；
  - 最终 `reason` 应更明确，例如 `no_effective_window_candidate` / `low_confidence_candidates`，而不只是超时。
  - 建议同步输出最高分、阈值、被过滤候选数，便于调试。

## 给开发者的修改建议
1. 在 `script/text_matching.py` / `script/target_resolution.py` 中补充“最低有效分”判断，并让 `resolve_target()` 对低分候选进行过滤或降级为未命中。
2. 在 `script/action_verifier.py` 中复用同一套阈值与候选有效性判断，避免把 `0.05`、`0.02` 这类显著低分候选视作歧义来源。
3. 调整返回结构与日志字段，明确区分：
   - `ambiguous`（仅用于高分接近的真实歧义）
   - `low_confidence` / `no_effective_candidate`
   - 最终失败原因与最高分信息。
4. 修改后请至少补充以下回归自测：
   - `resolve_target('notepad', include_ocr=False, limit=5)` 在当前无记事本窗口场景下，不再返回低分噪声导致的 `ambiguous=True`；
   - `verify_window_target('notepad', timeout_ms=800)` 在无目标窗口时，返回更精确的失败原因，而非仅 `window_verification_timeout`。
