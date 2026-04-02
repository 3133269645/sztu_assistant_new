# Code Audit Report

## 审查范围
- 目标 Skill：`skill/pdf_maker_skill/`
- 审查依据：用户消息内嵌的 `requirement.md`、`skill_plan.md`、`dev_completion.md`、`acceptance_report.md`
- 重点审查文件：
  - `skill/pdf_maker_skill/use_manual.py`
  - `skill/pdf_maker_skill/tool.py`
  - `skill/pdf_maker_skill/config.jsonl`
  - `skill/pdf_maker_skill/requirements.txt`
  - `skill/pdf_maker_skill/script/constants.py`
  - `skill/pdf_maker_skill/script/file_utils.py`
  - `skill/pdf_maker_skill/script/content_parser.py`
  - `skill/pdf_maker_skill/script/pdf_builder.py`
  - `skill/pdf_maker_skill/script/pdf_service.py`
  - `skill/pdf_maker_skill/script/test_assets.py`
  - `skill/pdf_maker_skill/script/run_basic_tests.py`
- 只读检查：`python -m py_compile pdf_maker_skill/use_manual.py pdf_maker_skill/tool.py pdf_maker_skill/script/constants.py pdf_maker_skill/script/file_utils.py pdf_maker_skill/script/content_parser.py pdf_maker_skill/script/pdf_builder.py pdf_maker_skill/script/pdf_service.py pdf_maker_skill/script/test_assets.py pdf_maker_skill/script/run_basic_tests.py`，结果通过。

## 规范符合性
1. **目录结构符合 skill_standard**
   - 目标目录包含 `use_manual.py`、`tool.py`、`script/`，并额外提供 `config.jsonl`、`requirements.txt`，结构符合规范。
2. **use_manual 元数据符合要求**
   - `name = "pdf_maker_skill"`，为 ASCII 英文命名；
   - `description` 为英文简述；
   - `return_prompt()` 返回进入 Skill 的英文说明，符合规范。
3. **tool.py 为薄入口**
   - `tool.py` 仅暴露单一公开入口 `generate_pdf`，主要职责是参数接收与转调 `script/pdf_service.py` 中的实现；
   - OpenAI tool schema 与 `FUNCTION_REGISTRY` 注册完整，符合“薄封装”要求；
   - 未发现将大段业务逻辑堆积在 `tool.py` 的情况。
4. **实现拆分合理**
   - 校验与结果组装位于 `script/pdf_service.py`；
   - 文件/路径辅助逻辑位于 `script/file_utils.py`；
   - HTML/Markdown 解析位于 `script/content_parser.py`；
   - PDF 构建位于 `script/pdf_builder.py`；
   - 测试辅助与自测脚本位于 `script/test_assets.py`、`script/run_basic_tests.py`。
5. **工具描述与公开接口**
   - `TOOLS` 描述使用英文，单一对外函数名 `generate_pdf` 清晰；
   - 输入 schema 与产品计划基本一致，满足需求中的清晰入参约束。

## 安全与稳健性
### 已做得较好的点
1. **输出文件名与子目录做了基本净化**
   - `safe_filename()` 会去除路径分隔符并限制字符集，降低非法文件名/路径注入风险；
   - `safe_subdir()` 会过滤空段、`.`、`..`，并在最终写入前结合 `is_within(SKILL_DIR, output_dir)` 做目录边界校验。
2. **图片输入存在性校验明确**
   - `normalize_existing_image_path()` 会验证路径存在且为文件，对不存在图片返回友好错误，符合需求。
3. **异常兜底返回结构化结果**
   - `generate_pdf_result()` 捕获异常后返回结构化错误对象，避免将 traceback 直接暴露给上层调用。
4. **未发现明显高危问题**
   - 未发现凭据硬编码；
   - 未发现 `eval` / `exec` / shell 拼接执行；
   - 未发现主动外网访问逻辑；
   - 未发现对仓库外任意写入的显式设计。

### 须关注项
1. **高：`content_parser.py` 依赖 `bs4`，但 `requirements.txt` 未声明 `beautifulsoup4`**
   - 代码中存在 `from bs4 import BeautifulSoup, NavigableString, Tag`；
   - 但 `requirements.txt` 仅声明：`reportlab`、`markdown`、`Pillow`；
   - 这会导致在干净环境中调用 `html` 或 `markdown` 路径时出现运行时导入错误，属于依赖完整性缺口，与 `dev_completion.md` 中“runtime dependencies used by the current implementation 已声明完整”表述不一致。
   - 影响：阻碍稳定部署，且会直接影响核心能力中的 HTML/Markdown 处理链路。
   - 建议：补充 `beautifulsoup4` 到依赖清单，并在最终报告/开发说明中同步修正依赖说明。
2. **中：图片输入路径未限制在允许业务目录内，存在读取任意本地文件型图片的能力边界偏宽问题**
   - `normalize_existing_image_path()` 对图片路径的策略是“存在即可”，未限制到 Skill 目录、工作区特定目录或白名单目录；
   - 从功能角度这是便捷设计，但从最小权限视角看，若上层调用者可提供任意本地绝对路径，则 Skill 可读取本机任意可访问图片文件并将其打包进 PDF。
   - 当前未见进一步的数据外传逻辑，因此不构成明显漏洞，但属于权限边界偏宽，建议在最终文档中明确该行为，或后续按产品要求增加目录白名单策略。
3. **低：错误信息直出异常文本，可能泄露本地路径细节**
   - 对于图片不存在等情况，返回文本如 `Image file not found: ...`；
   - 若传入绝对路径，错误结果可能向调用侧暴露本地路径结构；
   - 风险较低，但可在后续版本中做更温和的用户态错误文案与内部日志分离。

## 可维护性
1. **整体可维护性较好**
   - 模块边界清晰，职责拆分与规范一致；
   - 公开入口单一，易于后续扩展。
2. **实现与已知限制基本一致**
   - `pdf_builder.py` 中多图一图一页策略与 `dev_completion.md`、`acceptance_report.md` 记述一致；
   - HTML 路径为“basic subset”思路，与计划和开发说明一致。
3. **存在一处文档/实现不一致**
   - `dev_completion.md` 声称当前实现所用运行时依赖已完整声明，但源码实际还依赖 `bs4`；
   - 建议产品在终稿中如实标注此项审计发现，避免对外形成“依赖已完整”的误导表述。
4. **配置文件尚未与实现显式联动**
   - `config.jsonl` 中有默认页大小/方向/边距/输出目录，但当前已审代码未看到显式读取该配置的逻辑；
   - 这不构成安全问题，但建议在最终说明中避免夸大“配置可生效”的表述，或后续补齐配置读取机制。

## 结论
**结论：须关注（当前不建议按“依赖完整”口径直接发布最终结论）**

说明：
- 从结构规范、薄入口设计、路径基本净化、异常兜底、无明显高危危险调用等角度看，整体实现质量尚可；
- 但存在一个较明确的上线关注项：`beautifulsoup4` 运行时依赖缺失，与开发说明不一致，且影响 HTML/Markdown 核心能力的可部署性；
- 因测试阶段已通过，说明当前测试环境中可能已预装 `bs4`，但这不足以证明 Skill 依赖声明完整。

## 建议是否阻塞
- **建议产品在终稿中标记为“须关注”并转述：存在依赖声明缺口，需补齐 `beautifulsoup4` 后再作为可复用 Skill 对外稳定交付。**
- 若当前发布环境已确认内置 `bs4` 且短期仅限该环境使用，可视为**非安全阻塞、但交付质量需显式说明**。