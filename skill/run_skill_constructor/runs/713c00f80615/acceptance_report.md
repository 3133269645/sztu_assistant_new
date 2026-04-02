# 第2轮测试验收报告

## 测试对象
- Skill：`skill/desktop_automation`
- 轮次：第2轮

## 测试步骤与结果

### 1. 编译检查
- 命令：`python -m compileall desktop_automation`
- 结果：通过。
- 关键输出：`Listing 'desktop_automation'...`、`Listing 'desktop_automation\\script'...`

### 2. 工具注册检查
- 命令：`python -c "import sys; sys.path.insert(0, r'desktop_automation'); import tool; print(sorted(tool.FUNCTION_REGISTRY.keys()))"`
- 结果：通过。
- 关键输出：包含 `desktop_resolve_target`、`desktop_open_or_focus_target`、`desktop_verify_target`，说明增强入口仍已正确注册。

### 3. 文本别名匹配回归检查
- 命令：`python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.text_matching import score_text_match; print(score_text_match('微信', 'WeChat'))"`
- 结果：通过。
- 关键输出：`'score': 0.95`、`'reasons': ['alias_match']`
- 结论：中英文别名匹配能力未回归破坏。

### 4. 目标解析低置信度场景回归
- 命令：`python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.target_resolution import resolve_target; print(resolve_target('notepad', include_ocr=False, limit=5))"`
- 结果：通过，已修复上一轮问题。
- 关键输出摘要：
  - `message': 'No effective target candidate was found.'`
  - `'effective_candidates': []`
  - `'noise_candidates': [...]`
  - `'ambiguous': False`
  - `'low_confidence': True`
  - `'failure_reason': 'no_effective_candidate'`
  - `'top_score': 0.06`
  - `'effective_score_threshold': 0.78`
  - `'filtered_out_count': 5`
- 结论：当仅存在低分噪声候选时，当前实现不再误判为 `ambiguous=True`，而是明确归类为低置信度未命中，并区分有效候选与噪声候选，符合上一轮调优要求。

### 5. 窗口校验低置信度场景回归
- 命令：`python -c "import sys; sys.path.insert(0, r'desktop_automation'); from script.action_verifier import verify_window_target; print(verify_window_target('notepad', timeout_ms=800))"`
- 结果：通过，已修复上一轮问题。
- 关键输出摘要：
  - `'verified': False`
  - `'reason': 'no_effective_window_candidate'`
  - `observations` 内包含：
    - `'effective_candidates': []`
    - `'noise_candidates': [...]`
    - `'ambiguous': False`
    - `'low_confidence': True`
    - `'reason': 'no_effective_candidate'`
    - `'top_score': 0.05`
    - `'effective_score_threshold': 0.78`
    - `'verification_match_threshold': 0.86`
    - `'filtered_out_count': 5`
- 结论：校验链路不再笼统返回超时，已能区分无有效候选的失败根因，并暴露充足观测字段用于复盘。

## 验收结论
本轮测试通过。

开发针对第1轮 tuning 中指出的两个核心问题已完成修复：
1. `resolve_target()` 在明显未命中场景下不再把低分噪声误判为歧义；
2. `verify_window_target()` 不再仅返回笼统超时，而能返回 `no_effective_window_candidate` 等更精确原因，并附带有效/噪声候选等可观测信息。

综合本轮实际命令输出，当前 `skill/desktop_automation` 已满足本轮回归验收要求，可进入下游代码审计阶段。