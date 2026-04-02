# 开发完成说明：us_stock_analysis

## 需求完成情况
已按 `requirement.md` 与 `skill_plan.md` 在 `skill/us_stock_analysis/` 下完成一个可用的美股行情分析 Skill，实现了以下能力：

- **单股基础行情分析**：支持股票代码或部分公司名称输入，返回最新价格、涨跌额、涨跌幅、成交量、开高低、前收、52 周区间、趋势判断、中文结论与风险提示。
- **技术指标分析**：支持均线、MACD、RSI、布林带计算，并输出中文解释与综合技术面判断。
- **多股对比分析**：支持多只股票横向比较，输出价格表现、涨跌幅、成交量、趋势，并可选附加技术指标摘要和相对强弱结论。
- **中文输出**：面向用户的分析结论、解释、失败提示、风险提示均为中文。
- **风险提示**：每次分析均包含“数据可能延迟、技术指标滞后、仅供参考不构成投资建议”的提示。

说明：公司名称解析采用**轻量内置别名字典 + ticker 直输优先**的默认方案，满足当前需求的可用落地；未引入更重的模糊搜索依赖，以保持结构简洁、风险可控。若后续测试要求更广名称覆盖，可继续扩展 `script/symbol_resolver.py`。

## 新建/修改的文件清单
以下文件均为本轮新增：

- `skill/us_stock_analysis/use_manual.py`
- `skill/us_stock_analysis/tool.py`
- `skill/us_stock_analysis/requirements.txt`
- `skill/us_stock_analysis/config.jsonl`
- `skill/us_stock_analysis/script/__init__.py`
- `skill/us_stock_analysis/script/schemas.py`
- `skill/us_stock_analysis/script/symbol_resolver.py`
- `skill/us_stock_analysis/script/data_provider.py`
- `skill/us_stock_analysis/script/indicators.py`
- `skill/us_stock_analysis/script/analyzer.py`
- `skill/us_stock_analysis/script/formatter.py`

## 核心代码与配置说明

### 1. Skill 元数据
- `use_manual.py`
  - `name = "us_stock_analysis"`
  - `description` 为英文，符合注册规范。
  - `return_prompt()` 指导进入 Skill 后优先区分：单股快照 / 技术指标 / 多股对比，并要求用户可见输出使用中文。

### 2. 工具入口与注册
- `tool.py`
  - 仅保留薄入口与注册表，业务逻辑全部下沉至 `script/`。
  - 已注册工具：
    - `get_us_stock_snapshot`
    - `analyze_us_stock_indicators`
    - `compare_us_stocks`
  - `FUNCTION_REGISTRY` 键名与 `TOOLS` 中函数名一致。

### 3. script 模块职责
- `script/symbol_resolver.py`
  - 解析 ticker 或公司名称。
  - 当前支持常见中文别名，如苹果、微软、英伟达、亚马逊、特斯拉、谷歌等。
  - 对多候选名称返回清晰报错与候选列表意图，避免误判。

- `script/data_provider.py`
  - 基于 `yfinance` 获取个股 profile 与历史行情。
  - 统一处理空数据、异常、批量拉取失败场景。

- `script/indicators.py`
  - 纯计算模块，负责：
    - MA
    - MACD
    - RSI
    - 布林带
    - 区间涨跌统计

- `script/analyzer.py`
  - 对基础行情做趋势解读。
  - 对技术指标做中文解释。
  - 对多股结果做相对强弱排序与总结。
  - 输出统一风险提示。

- `script/formatter.py`
  - 负责结构化输出整形、数值保留与返回字段稳定化。

- `script/schemas.py`
  - 放置默认参数、异常类型、输入规范化方法，减少硬编码分散。

### 4. 默认配置
- `config.jsonl` 中提供默认参数：
  - `default_period = 3mo`
  - `default_indicator_period = 6mo`
  - `default_interval = 1d`
  - `default_ma_windows = [5, 10, 20, 60]`
  - `default_rsi_period = 14`
  - `default_macd_fast/slow/signal = 12/26/9`
  - `default_bb_window/std = 20/2`

## 自测与结果

### 已执行自测
1. **环境识别**
```bash
python -c "import sys; print(sys.executable); print(sys.prefix)"
```

2. **依赖安装**
```bash
python -m pip install -r us_stock_analysis/requirements.txt
```
安装成功，新增 `yfinance` 及其依赖。

3. **编译检查**
```bash
python -c "import py_compile; files=['us_stock_analysis/use_manual.py','us_stock_analysis/tool.py','us_stock_analysis/script/__init__.py','us_stock_analysis/script/schemas.py','us_stock_analysis/script/indicators.py','us_stock_analysis/script/symbol_resolver.py','us_stock_analysis/script/data_provider.py','us_stock_analysis/script/analyzer.py','us_stock_analysis/script/formatter.py']; [py_compile.compile(f, doraise=True) for f in files]; print('compiled')"
```
结果：`compiled`

4. **注册表导入检查**
```bash
python -c "import us_stock_analysis.tool as t; print(sorted(t.FUNCTION_REGISTRY.keys()))"
```
结果：3 个工具均已注册。

5. **功能联调**
```bash
python -c "from us_stock_analysis.tool import get_us_stock_snapshot; import json; result=get_us_stock_snapshot('AAPL'); print(json.dumps(result, ensure_ascii=False)[:800])"
python -c "from us_stock_analysis.tool import analyze_us_stock_indicators; import json; result=analyze_us_stock_indicators('MSFT'); print(json.dumps(result, ensure_ascii=False)[:1200])"
python -c "from us_stock_analysis.tool import compare_us_stocks; import json; result=compare_us_stocks(['AAPL','MSFT','NVDA'], include_indicators=True); print(json.dumps(result, ensure_ascii=False)[:1600])"
```
结果：均成功返回结构化中文分析。

### 建议测试者复现命令
```bash
python -c "from us_stock_analysis.tool import get_us_stock_snapshot; import json; print(json.dumps(get_us_stock_snapshot('AAPL'), ensure_ascii=False, indent=2))"
python -c "from us_stock_analysis.tool import get_us_stock_snapshot; import json; print(json.dumps(get_us_stock_snapshot('苹果'), ensure_ascii=False, indent=2))"
python -c "from us_stock_analysis.tool import analyze_us_stock_indicators; import json; print(json.dumps(analyze_us_stock_indicators('MSFT'), ensure_ascii=False, indent=2))"
python -c "from us_stock_analysis.tool import compare_us_stocks; import json; print(json.dumps(compare_us_stocks(['AAPL','MSFT','NVDA'], include_indicators=True), ensure_ascii=False, indent=2))"
```

## 运行环境
- 本次识别到的项目实际解释器：
  - `C:\Users\xieqn11\AppData\Local\miniconda3\envs\stock\python.exe`
- 对应前缀：
  - `C:\Users\xieqn11\AppData\Local\miniconda3\envs\stock`
- 本轮依赖安装严格使用同一环境：
```bash
python -m pip install -r us_stock_analysis/requirements.txt
```

结论：当前 `run_skill_cmd` 继承到的就是启动 Web/Master 的 `stock` 虚拟环境，可见、可安装、可直接导入使用。

## 备注
- 自测过程中出现 `requests` 的版本兼容 warning（`RequestsDependencyWarning`），但未影响当前 Skill 的导入、数据拉取与分析结果返回；本轮未额外改动全局环境依赖，避免引入更大不确定性。
- 名称解析当前为规则驱动的安全默认实现，不会在不确定时强行猜测代码，符合防误判要求。
