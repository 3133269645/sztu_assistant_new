# 代码审计报告

## 审查范围
- 目标 Skill：`skill/us_stock_analysis/`
- 审查文件：
  - `skill/us_stock_analysis/use_manual.py`
  - `skill/us_stock_analysis/tool.py`
  - `skill/us_stock_analysis/config.jsonl`
  - `skill/us_stock_analysis/requirements.txt`
  - `skill/us_stock_analysis/script/schemas.py`
  - `skill/us_stock_analysis/script/symbol_resolver.py`
  - `skill/us_stock_analysis/script/data_provider.py`
  - `skill/us_stock_analysis/script/indicators.py`
  - `skill/us_stock_analysis/script/analyzer.py`
  - `skill/us_stock_analysis/script/formatter.py`
- 参考资料：用户消息内嵌的 `requirement.md`、`skill_plan.md`、`dev_completion.md`、`acceptance_report.md`
- 辅助检查：执行了只读编译与注册检查，结果通过。

## 规范符合性
### 1. 目录与文件结构
- 已按规范提供 `use_manual.py`、`tool.py`、`script/` 目录、`config.jsonl`、`requirements.txt`。
- 主要业务逻辑位于 `script/` 下，未发现将大段核心实现堆叠在 `tool.py` 中的情况。

### 2. use_manual / 命名 / 描述
- `use_manual.name = "us_stock_analysis"`，为 ASCII 英文命名，符合规范。
- `description` 为英文描述，符合规范建议。
- `return_prompt()` 存在，且对中文输出、模糊解析、分析类型区分给出明确指导。

### 3. tool.py 薄入口与注册
- `tool.py` 中暴露了 3 个工具入口：
  - `get_us_stock_snapshot`
  - `analyze_us_stock_indicators`
  - `compare_us_stocks`
- `TOOLS` 与 `FUNCTION_REGISTRY` 一致，注册关系清晰。
- `tool.py` 主要负责参数接收、调用 `script/` 模块、格式化返回，整体符合“薄入口”要求。

### 4. 与 skill_plan / dev_completion 一致性
- 实现基本覆盖需求与开发说明中承诺的核心能力：单股快照、技术指标分析、多股对比、中文结论与风险提示。
- 公司名称解析确实采用轻量别名字典方案，与 `dev_completion.md` 描述一致。

## 安全与稳健性
### 发现 1：批量对比结果可能发生“股票解析结果与快照错位”
- 严重级别：**须关注（中）**
- 位置：`skill/us_stock_analysis/tool.py`、`skill/us_stock_analysis/script/data_provider.py`
- 说明：
  - `compare_us_stocks()` 先解析所有输入得到 `resolved_items`，再调用 `get_batch_snapshots()` 拉取快照，最后用 `zip(resolved_items, snapshots)` 逐项配对。
  - 但 `get_batch_snapshots()` 在某个 symbol 拉取失败时，会**跳过失败项**、仅返回成功结果列表，而不会保留原始位置占位。
  - 这样一来，只要中间某只股票取数失败，后续成功股票就可能与前面的 `resolved.symbol` 错位配对，导致：
    - 返回结果中的 `symbol` 来自 A，但 `company_name/latest_price/change_pct` 实际来自 B；
    - 多股对比结论可能基于错误映射输出。
- 风险：
  - 这是一个数据完整性问题，虽然不是典型安全漏洞，但会直接影响金融分析结果可信度；
  - 在金融场景下属于应尽快修复的问题，建议视为上线前重点关注项。
- 建议：
  - 让 `get_batch_snapshots()` 返回“按 symbol 建立映射的结果结构”或“成功/失败逐项保序结果”；
  - `compare_us_stocks()` 依据 symbol 显式关联，不要依赖 `zip()` 对齐长度。

### 发现 2：外部数据源调用缺少超时/边界控制，稳健性一般
- 严重级别：**建议优化（低）**
- 位置：`skill/us_stock_analysis/script/data_provider.py`
- 说明：
  - 当前通过 `yfinance.Ticker(...).info` 与 `.history(...)` 直接访问外部数据源；
  - 代码未显式设置超时、重试、频率限制或熔断策略。
- 风险：
  - 在上游网络抖动、远端限流、接口异常时，可能出现响应变慢或错误信息不稳定；
  - 更偏可用性与稳健性问题，暂未见直接安全突破口。
- 建议：
  - 在数据访问层统一增加超时/重试策略说明；
  - 若框架受库能力限制，至少在异常信息与调用耗时上做好兜底。

### 发现 3：错误信息直接拼接第三方异常文本，存在少量内部实现泄露面
- 严重级别：**建议优化（低）**
- 位置：`skill/us_stock_analysis/script/data_provider.py`
- 说明：
  - `get_history()` 中 `except Exception as exc: raise DataProviderError(f"拉取 {symbol} 行情数据失败：{exc}")`
  - 会把第三方库原始异常文本直接透传给上层。
- 风险：
  - 一般只会暴露网络/请求失败细节，不属于高危问题；
  - 但从最小泄露原则看，用户可见错误信息宜更稳定、抽象。
- 建议：
  - 对用户返回通用中文错误；
  - 将详细异常保留在内部日志而非直接向外暴露。

### 未发现的明显问题
- 未发现硬编码 API Key、令牌、密码等敏感凭据。
- 未发现本地路径拼接、文件写入、路径穿越类风险。
- 未发现 `subprocess` / `os.system` / shell 拼接执行等危险调用。
- 未发现自定义网络目标或任意 URL 输入透传；网络边界主要来自固定第三方库 `yfinance`。

## 可维护性审查
### 1. 模块划分清晰
- `symbol_resolver / data_provider / indicators / analyzer / formatter / schemas` 分层明确，可维护性较好。
- 指标计算与文案解释解耦程度尚可，后续扩展新指标成本相对可控。

### 2. 错误处理仍可加强
- 单股分析路径对异常会直接抛出，整体简单直接；
- 但多股对比路径采用“部分失败即跳过”的策略，却未在结果中暴露失败项详情，容易造成静默降级与结果错位风险。

### 3. 配置一致性一般
- `config.jsonl` 中定义了默认 MA、RSI、MACD、BB 等参数；
- 但 `compare_us_stocks(include_indicators=True)` 内部仍直接写死 `[5, 10, 20, 60]` 等默认值，未完全统一复用配置常量。
- 该问题不阻塞当前使用，但后续若调整默认参数，可能出现局部不一致。

## 结论
**结论：须关注**

- 该 Skill 在结构规范、命名、工具注册、业务拆分方面整体符合 `skill_standard`，也基本满足需求与验收描述。
- 未发现高危安全漏洞或敏感信息泄露问题。
- 但存在一个较关键的数据正确性缺陷：**多股对比在部分股票拉取失败时，`resolved_items` 与 `snapshots` 可能错位配对**，会导致返回的股票代码与行情数据不一致，影响金融分析可信度。
- 因此，本次审计建议标记为 **“须关注”**。若当前上线场景要求结果准确可追溯，建议在产品终稿中明确提示该问题，并优先安排修复后再正式推广；若仅作内部试用，可在知晓风险前提下有限放行。
