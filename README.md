# SZTU 智能学生助手（浪子）

面向深圳技术大学（SZTU）的多智能体校园助手。基于 LLM 的 Function Calling，实现任务规划、多工具调度、RAG 知识库与长期记忆，提供校园信息、教务、文档处理、网页浏览等能力。

## 功能概述

| 能力         | 说明 |
|--------------|------|
| 多智能体协同 | 主 Agent（浪子）做意图识别与任务分解，按场景路由到校园信息、学生教务、文档助手等子 Agent；网页浏览由 **Skill · browser_automation**（Playwright，含视觉闭环）承担。 |
| 多工具       | Google 搜索、图片识别、Python 执行、Shell（项目根下）、pip 安装、工作区目录树等。 |
| RAG 知识库   | 对话内容经分类与摘要写入知识库；检索为向量召回候选后对候选 BM25 重排。 |
| 多模态       | 文本、语音转写、图片理解；Web 支持会话、个人资料、文件上传、流式输出与停止生成。 |

## 系统架构

- **入口**：CLI 用 `Run.py`；Web 用 `web/server.py`，通过 `/api/chat` 调用主 Agent。
- **主循环**：意图分类 → 知识库检索 → 构建 Prompt → LLM 选择工具或子 Agent。
- **通用工具**：google_search、analyze_image、execute_python_code、run_cmd、run_pip、get_workspace_folder_tree（目录树）等；**知识库检索**由 `rag` 模块提供（search_knowledge_base 等）。
- **子 Agent**：campus_info、student_service、doc_assistant、diagram_agent、skill_constructor；各自有独立 prompt 与 tools，可多轮调用直至返回文本。
- **Skill**（`skill/`）：如 **browser_automation**（原子操作 + `visual_browser_run` 视觉闭环等），由 Master 按需启用。

---

## 项目结构

```
sztu_new/
├── Run.py                      # 主程序入口：主 Agent 循环、子 Agent 调度、通用工具与知识库写入
├── Config/
│   ├── config.py               # 全局配置：模型名、max_tokens、并发数、爬虫起始页等
│   ├── api_key_config.py       # API 配置读写（main/fast/simple 及预设）、构建 OpenAI 客户端
│   └── api_key.json            # API 密钥与模型配置（勿提交至版本库）
├── Logs/
│   ├── __init__.py
│   ├── logs.py                 # 日志模块：setup_logging、init_app_logging；按模块与日期写 Logs/log/
│   └── log/                    # 日志目录：app_YYYYMMDD.log（全局）、各模块_YYYYMMDD.log
├── General_functions/
│   └── utils.py                # 通用函数：format_history、extract_json_from_text、build_time_info、build_profile_info 等
├── profile/
│   ├── profile_manager.py      # 用户个人信息管理（读写 user_profile.json）
│   └── user_profile.json       # 用户资料持久化（姓名、年级、专业、学号、密码、头像等）
├── prompt/
│   ├── Master_prompt.py        # 主 Agent 系统提示词（身份、行为准则、工具与工作区说明）
│   ├── user_input_intention_classify.py   # 用户意图分类
│   ├── Knowledge_base_factor_selection_prompt.py  # 知识库分类（School/Personal/Other）
│   ├── Knowledge_base_summary_prompt.py  # 知识库摘要
│   ├── Query_recommend.py      # 推荐追问
│   ├── Plan_generate_prompt.py # 计划生成与重规划
│   └── Browser_agent_prompt.py # Vision-loop JSON prompt (used by browser_automation `visual_browser_run`)
├── Tool/
│   ├── tools_description.py   # 主模型可见的工具 Schema（通用工具 + 各子 Agent 入口）
│   ├── Google_search.py       # Google 自定义搜索
│   ├── image_ocr.py           # 图片识别（OCR/多模态）
│   ├── python_code.py         # Python 代码执行
│   ├── run_cmd.py             # 项目根下 Shell 执行（含 get_workspace_folder_tree、Windows 兼容）
│   ├── run_pip.py             # pip install / pip list
│   ├── content_summarizer.py  # 对话摘要与知识提炼
│   └── audio_utils.py         # 语音转文字（Web 上传后调用）
├── skill/                     # Master 可调 Skill（discover 注册）：如 browser_automation（Playwright + 视觉工具）
├── rag/                       # 知识库 RAG：存储、分块、检索与 Re-ranking
│   ├── knowledge_store.py     # JSONL 存储、Question/Answer/Keywords 解析
│   ├── knowledge_chunker.py   # 语义分块与元数据
│   └── search_knowledge_base.py  # Chroma 向量召回 + 候选上 BM25 重排
├── sub_agents/
│   ├── campus_info/           # 校园公共信息：技大焦点新闻、一卡通、图书馆
│   │   ├── __init__.py        # 子 Agent 注册（name、description、prompt、tools、function_registry）
│   │   ├── prompt.py
│   │   ├── tools.py
│   │   ├── scripty_jiaodian.py    # 技大焦点新闻爬虫与检索
│   │   ├── scripty_school_card.py # 校园一卡通相关
│   │   └── search_library.py     # 图书馆检索
│   ├── student_service/       # 学生教务：成绩查询（需登录）
│   │   ├── __init__.py
│   │   ├── prompt.py
│   │   ├── tools.py
│   │   └── scripty_jiaowu_system.py  # 教务系统登录与成绩抓取
│   └── doc_assistant/         # 文档助手：在工作区内读/写/列文档
│       ├── __init__.py
│       ├── prompt.py
│       ├── tools.py
│       └── doc_tools.py       # read_document、write_document、list_documents（由 tools 引用）
├── data/                      # 知识库与离线数据（运行时可生成）
│   ├── knowledge.jsonl        # RAG 知识库结构化存储（Question/Answer/Keywords）
│   ├── chroma/                # 向量库持久化目录（由 Chroma 自动创建）
│   ├── School.txt             # 校园类知识（可选，兼容旧版）
│   ├── Personal.txt           # 个人类知识（可选）
│   ├── Other.txt              # 其他（可选）
│   └── text_技大焦点/         # 技大焦点新闻爬取结果
├── web/                       # Web 服务
│   ├── server.py              # FastAPI：聊天流式接口、会话、个人资料、上传、语音转写
│   ├── sessions.json          # 会话持久化
│   ├── templates/
│   │   └── index.html         # 单页前端：侧栏、聊天区、输入（文本/图片/语音/文件）
│   ├── static/
│   │   ├── style.css
│   │   ├── script.js
│   │   ├── avatars/           # 用户/助手头像
│   │   ├── temp_docs/         # 上传文档临时目录
│   │   └── temp_images/       # 上传图片临时目录
│   └── data/                  # Web 运行时可选的知识库副本（若与根目录 data 分离）
├── .env                       # 环境变量（不提交）：OPENAI_API_KEY、GOOGLE_API_KEY、GOOGLE_CSE_ID 等
└── README.md                  # 本文件
```

---

## 环境与依赖

- **Python**：3.10+
- **主要依赖**（可按需整理为 `requirements.txt`）：

| 用途         | 包名 |
|--------------|------|
| LLM / 多模态 | `openai` |
| Web 服务     | `fastapi`, `uvicorn` |
| 环境变量     | `python-dotenv` |
| browser_automation | `playwright`（`pip install playwright` + `playwright install`） |
| 知识库检索   | `numpy`, `jieba`, `rank-bm25` |
| 爬虫/解析    | `requests`, `beautifulsoup4` |
| Google 搜索  | `google-api-python-client` |

---

## 配置说明

**环境变量**（可选）：在项目根目录创建 `.env` 文件（勿提交至版本库），用于部分默认 API 或 Google 搜索：

```env
OPENAI_API_KEY=sk-xxxxxx
GOOGLE_API_KEY=xxxxxx
GOOGLE_CSE_ID=xxxxxx
```

**API 与模型配置**：通过 Web 端「设置」或直接编辑 `Config/api_key.json` 配置主模式（main）、Fast 模式（fast）、简单任务（simple）的 model、api_key、base_url；可添加多组预设并切换。未配置时运行会提示在设置中完成 API 配置。

- `Config/config.py` 中可修改：`MAX_WORKERS`、`JIAODIAN_START_PAGE`、`ALLOWED_CMD_DIRS`、知识库 RAG 相关等。`run_cmd` 与文档助手的工作区为项目根及其子目录。

---

## 快速开始

### 1. 安装依赖

```bash
# 建议使用虚拟环境
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
# source venv/bin/activate
pip install -r requirements.txt
```

### 2. 配置环境变量

按 [配置说明](#配置说明) 在根目录创建并填写 `.env`。

### 3. 运行方式

**方式 A：命令行（CLI）**

```bash
# 在项目根目录执行；启动前会增量更新技大焦点数据
python Run.py
```

按提示输入问题，输入 `exit` 退出。

**方式 B：Web 服务**

```bash
# 在项目根目录执行（需能导入 Run、profile、Tool 等）
python web/server.py
```

浏览器访问：`http://localhost:8000`。  
（若从 `web/` 目录启动，则需保证父目录在 `sys.path` 或使用 `python -m` 从根目录运行。）

---

## 已接入能力

| 类型       | 名称 | 说明 | 典型场景 |
|------------|------|------|----------|
| 通用工具   | `google_search` | Google 自定义搜索 | 校外资讯、背景知识、新闻 |
| 通用工具   | `analyze_image` | 图片识别与描述 | 用户上传图片、网页截图内容提取 |
| 通用工具   | `execute_python_code` | 执行 Python 代码 | 计算、简单数据处理 |
| 通用工具   | `run_cmd` | 允许目录内通用终端（列目录、文件操作、脚本、pip/conda/python 等） | 建目录、查环境、整理文件 |
| 通用工具   | `get_workspace_folder_tree` | 获取工作区目录树（仅文件夹） | 找文件前先看整体结构，再进具体目录查 |
| 通用工具   | `run_pip` | pip install / list | 安装缺失依赖、排查环境 |
| 子 Agent   | `campus_info` | 校内新闻、一卡通、图书馆 | “最近技大焦点新闻”“图书馆开放时间”“一卡通余额查询” |
| 子 Agent   | `student_service` | 教务成绩等（需学号密码） | “查上学期成绩”“查 GPA” |
| Skill（需在设置中启用） | `browser_automation` | Playwright、`visual_browser_run`、`page_interactive_snapshot` 等 | 打开链接取正文、模糊目标下自动点选页面 |
| 子 Agent   | `doc_assistant` | 工作区内文档读/写/列（路径以项目根解析；找文件先目录树再进目录查） | “在实习周报文件夹里新建周报”“读这个 docx 并摘要” |

---

## 知识库与 RAG

1. **写入**：每轮对话结束后，主流程根据助手回复做**分类**（School/Personal/Other）与**摘要**，解析为 Question/Answer/Keywords 后写入 `data/knowledge.jsonl`，并增量更新向量索引（Chroma 与内存 BM25）。
2. **检索**：对用户输入做**意图分类**后，用**原问句**在对应类别内做**向量（Chroma）召回**若干候选，再仅对候选做 **BM25 重排**，取 top_k 注入主 Prompt。
3. **索引**：首次检索或写入前构建索引；从 Chroma 持久化或从 JSONL + 旧版 `.txt` 加载/构建；若存在 `data/School.txt` 等旧文件且 Chroma 为空，会自动迁移一次到 Chroma。
4. **配置**：`Config.config` / Web 覆盖项含 `CHROMA_PERSIST_DIR`、`RECALL_TOP_K`（向量召回条数）、`KNOWLEDGE_TOP_K`（重排后注入条数）。

---

## 扩展开发

- **新增通用工具**：在 `Tool/` 下实现函数 → 在 `Tool/tools_description.py` 中增加 Schema → 在 `Run.py` 的 `TOOL_FUNCTIONS` 中注册。
- **新增子 Agent**：在 `sub_agents/` 下新建模块（`__init__.py` 暴露 `name`、`description`、`prompt`、`tools`、`function_registry`）→ 在 `Run.py` 的 `sub_agents_map` 与 `Tool/tools_description.py` 中注册子 Agent 入口。
- **新增 Skill**：在 `skill/<目录>/` 下提供 `use_manual.py` 与 `tool.py`（及实现目录 `script/`）；`skill.registry.discover()` 按文件路径加载 `tool.py`，若使用 `from script import …`，需将本 Skill 目录加入 `sys.path`（见 `skill/browser_automation/tool.py` 示例）。**目录名与 `use_manual.name` 建议使用英文**，以便与 Master 工具名一致。
- **调整人设与规则**：修改 `prompt/Master_prompt.py` 及各子 Agent 的 `prompt.py`。

---

## 注意事项

- **浏览器 Agent**：依赖本机 Chrome/Edge，使用 `webdriver-manager` 管理驱动；首次运行可能需下载驱动。
- **教务查分**：需真实学号与密码，仅用于本地模拟登录，请勿将 `.env` 或含密码的配置提交到仓库。
- **日志**：运行日志位于 `Logs/log/`。主入口启动时会调用 `init_app_logging()`，所有模块的日志会输出到控制台并写入 `app_YYYYMMDD.log`；部分模块另有按模块名与日期命名的独立日志文件。格式为 `%(asctime)s [%(levelname)s] %(name)s:%(lineno)d - %(message)s`，便于后期查错。
- **工作区与找文件**：`run_cmd` 与 `doc_assistant` 的工作区为项目根及子目录。找文件时先调 `get_workspace_folder_tree` 看目录结构，再进具体目录用 `run_cmd`/`list_documents`。回复或 Plan 步骤结果中涉及找到/生成的文件时，须写明完整路径，便于后续步骤或用户使用。

---

## 许可证

内部使用，详见项目 LICENSE 说明。
