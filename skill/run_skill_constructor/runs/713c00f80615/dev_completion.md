# 开发完成说明 — `skill/desktop_automation`（第2轮调优）

## 需求完成情况
本轮严格依据 `requirement.md`、`skill_plan.md` 与测试反馈 `tuning.md`，针对上一轮未通过项做了定向修复，重点解决“低分噪声候选被误判为歧义”问题，并增强校验可观测性：

- **修复目标解析低分噪声误判**
  - 为 `resolve_target()` 引入统一的**最低有效分阈值**判断；
  - 当所有候选都低于有效阈值时，返回：
    - `ambiguous=False`
    - `low_confidence=True`
    - `failure_reason='no_effective_candidate'`
  - 同时输出：`effective_candidates`、`noise_candidates`、`top_score`、`effective_score_threshold`、`filtered_out_count`，便于上层与测试区分“真歧义”与“低置信度未命中”。

- **修复窗口校验阶段的失败原因过于笼统**
  - `verify_window_target()` 现复用同一套候选有效性判断；
  - 无有效窗口候选时不再只返回 `window_verification_timeout`，而是返回更精确的：
    - `no_effective_window_candidate`
    - `ambiguous_window_candidates`
    - `low_confidence_window_candidate`
  - 每轮观测中补充：
    - `effective_candidates`
    - `noise_candidates`
    - `low_confidence`
    - `reason`
    - `top_score`
    - `effective_score_threshold`
    - `verification_match_threshold`
    - `filtered_out_count`

- **统一匹配置信度模型**
  - 在 `script/text_matching.py` 中新增统一候选评估函数，避免 `target_resolution` 与 `action_verifier` 各自使用不一致的歧义规则；
  - 仅当存在**达到有效阈值**的候选时，才进入“歧义/命中”判定。

## 本轮新建/修改文件清单
### 修改
- `skill/desktop_automation/script/text_matching.py`
- `skill/desktop_automation/script/target_resolution.py`
- `skill/desktop_automation/script/action_verifier.py`

## 核心代码与配置说明
### 1. `script/text_matching.py`
本轮新增统一置信度常量与评估函数：
- `DEFAULT_EFFECTIVE_SCORE_THRESHOLD`
- `DEFAULT_HIGH_CONFIDENCE_SCORE_THRESHOLD`
- `DEFAULT_AMBIGUITY_GAP_THRESHOLD`
- `evaluate_candidate_confidence()`

职责：
- 将候选分成：
  - `effective_candidates`
  - `noise_candidates`
- 在**没有有效候选**时明确给出：
  - `low_confidence=True`
  - `reason='no_effective_candidate'`
- 只有有效候选存在时，才做“是否歧义”判断。

### 2. `script/target_resolution.py`
`resolve_target()` 现使用统一置信度评估，新增返回字段：
- `effective_candidates`
- `noise_candidates`
- `low_confidence`
- `failure_reason`
- `top_score`
- `second_score`
- `effective_score_threshold`
- `ambiguity_gap_threshold`
- `filtered_out_count`

行为变化：
- 无明显命中时，不再返回 `ambiguous=True`；
- 而是返回低置信度未命中，并保留噪声候选供调试。

### 3. `script/action_verifier.py`
`verify_window_target()` 现：
- 复用统一的候选有效性判断；
- 将失败根因从“超时”细化为：
  - `no_effective_window_candidate`
  - `ambiguous_window_candidates`
  - `low_confidence_window_candidate`
- 观测日志中显式区分：
  - 真歧义
  - 低置信度未命中
  - 被过滤噪声数量

## 对测试反馈的逐条响应
### 1. 关于 `resolve_target('notepad')` 低分噪声被标记为 `ambiguous=True`
已修复。

当前在无记事本窗口场景下：
- `ambiguous=False`
- `low_confidence=True`
- `failure_reason='no_effective_candidate'`
- `top_score=0.06`
- 噪声候选被归入 `noise_candidates`

### 2. 关于 `verify_window_target('notepad')` 只返回 `window_verification_timeout`
已修复。

当前在无目标窗口场景下：
- 返回 `reason='no_effective_window_candidate'`
- `observations` 中可看到每轮：
  - `ambiguous=False`
  - `low_confidence=True`
  - `top_score`
  - `effective_score_threshold`
  - `filtered_out_count`

## 运行环境
- 本轮识别到的项目实际解释器：
  - `sys.executable = C:\Users\xieqn11\AppData\Local\miniconda3\envs\stock\python.exe`
- 结论：当前 Web/Master 运行环境仍为 `stock` 环境。
- 本轮未执行 `pip install`，原因：
  - 本次调优仅涉及匹配逻辑与返回结构修复；
  - 不涉及新增依赖。

## 本轮已执行自测
```bash
python -c "import sys; print(sys.executable); print(sys.prefix)"
python -m compileall desktop_automation
python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.text_matching import score_text_match; print(score_text_match('微信', 'WeChat'))"
python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.target_resolution import resolve_target; print(resolve_target('notepad', include_ocr=False, limit=5))"
python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.action_verifier import verify_window_target; print(verify_window_target('notepad', timeout_ms=800))"
```

## 自测结果摘要
- `compileall`：通过
- `score_text_match('微信', 'WeChat')`：仍返回别名匹配高分，未回归破坏
- `resolve_target('notepad', include_ocr=False, limit=5)`：
  - 不再返回 `ambiguous=True`
  - 改为低置信度未命中
- `verify_window_target('notepad', timeout_ms=800)`：
  - 不再只返回 `window_verification_timeout`
  - 改为更精确的 `no_effective_window_candidate`

## 建议测试者回归命令
```bash
python -m compileall desktop_automation
python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print(sorted(tool.FUNCTION_REGISTRY.keys()))"
python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.text_matching import score_text_match; print(score_text_match('微信', 'WeChat'))"
python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.target_resolution import resolve_target; print(resolve_target('notepad', include_ocr=False, limit=5))"
python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.action_verifier import verify_window_target; print(verify_window_target('notepad', timeout_ms=800))"
```

## 备注
- 当前环境中的 `target_match_threshold` 配置值显示为 `0.78`，因此本轮实现已按配置进行统一阈值判定；
- 本轮优先修复测试明确指出的问题，未扩展新的对外工具面，保持对现有 Skill 的兼容性与稳定性。