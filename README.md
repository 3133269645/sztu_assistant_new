# SZTU 智能学生助手（浪子）

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-Internal-yellow.svg)](./LICENSE)

面向**深圳技术大学（SZTU）**场景的多智能体校园助手系统。基于大语言模型（LLM）的 Function Calling 能力，实现任务规划、多工具调度、RAG 知识库与长期记忆，为师生提供校园信息查询、教务服务、文档处理与网页浏览等一体化能力。

---

## 目录

- [功能概述](#功能概述)
- [系统架构](#系统架构)
- [项目结构](#项目结构)
- [环境与依赖](#环境与依赖)
- [配置说明](#配置说明)
- [快速开始](#快速开始)
- [已接入能力](#已接入能力)
- [知识库与 RAG](#知识库与-rag)
- [扩展开发](#扩展开发)
- [注意事项](#注意事项)

---

## 功能概述

| 能力域         | 说明 |
|----------------|------|
| **多智能体协同** | 主 Agent（浪子）负责意图识别与任务分解，按场景路由至校园信息、学生教务、网页浏览、文档助手等子 Agent。 |
| **多工具协同**   | 支持 Google 搜索、图片识别（OCR）、Python 代码执行、Shell 命令（受限目录）、pip 安装等通用工具。 |
| **RAG 知识库**   | 对话中自动沉淀有价值信息，经分类与摘要写入知识库；检索采用向量 + BM25 + RRF 混合策略，并支持查询改写。 |
| **多模态交互**   | 支持文本、语音转写（Web）、图片理解；Web 端支持会话管理、个人资料、文件上传与流式输出。 |

---

## 系统架构

```
                    ┌─────────────────────────────────────────────────────────┐
                    │                    用户输入（Web / CLI）                   │
                    └─────────────────────────────┬───────────────────────────┘
                                                  │
                    ┌─────────────────────────────▼─────────────────────────────┐
                    │  Run.py — 主循环 (run_master_agent)                        │
                    │  · 意图分类 → 知识库检索 → 构建 Prompt → 调用 LLM (tools)   │
                    └─────────────────────────────┬─────────────────────────────┘
                                                  │
         ┌────────────────────────────────────────┼────────────────────────────────────────┐
         │                                        │                                        │
         ▼                                        ▼                                        ▼
┌─────────────────┐                  ┌─────────────────────┐                  ┌─────────────────────┐
│  通用工具        │                  │  子 Agent 路由      │                  │  知识沉淀            │
│  · google_search│                  │  · campus_info      │                  │  · 分类 → 摘要       │
│  · analyze_image│                  │  · student_service  │                  │  · 写入 School /     │
│  · execute_     │                  │  · web_browse       │                  │    Personal / Other  │
│    python_code  │                  │  · doc_assistant    │                  └─────────────────────┘
│  · run_cmd      │                  └─────────────────────┘
│  · run_pip      │
└─────────────────┘
```

- **入口**：CLI 为 `Run.py` 的 `main()`；Web 为 `web/server.py` 的 FastAPI 应用，通过 `/api/chat` 调用 `run_master_agent`。
- **子 Agent**：每个子 Agent 独立 system prompt + 专用 tools，在主循环中通过 LLM 选择后以 `run_sub_agent()` 执行，可多轮 tool call 直至返回最终文本。

---

## 项目结构

```
sztu_new/
├── Run.py                      # 主程序入口：主 Agent 循环、子 Agent 调度、通用工具与知识库写入
├── Config/
│   └── config.py               # 全局配置：模型名、max_tokens、并发数、爬虫起始页、允许的 CMD 工作目录
├── Logs/
│   └── logs.py                 # 日志模块：按脚本与时间生成日志文件，队列异步写盘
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
│   ├── Query_rewrite_prompt.py # 查询改写
│   ├── Query_recommend.py      # 推荐追问
│   └── Browser_agent_prompt.py # 浏览器子 Agent 决策提示词
├── Tool/
│   ├── tools_description.py   # 主模型可见的工具 Schema（通用工具 + 各子 Agent 入口）
│   ├── Google_search.py       # Google 自定义搜索
│   ├── image_ocr.py           # 图片识别（OCR/多模态）
│   ├── python_code.py         # Python 代码执行
│   ├── run_cmd.py             # 受限目录下 Shell 命令执行
│   ├── run_pip.py             # pip install / pip list
│   ├── search_knowledge_base.py  # 知识库索引、混合检索、查询改写
│   ├── content_summarizer.py  # 对话摘要与知识提炼
│   └── audio_utils.py         # 语音转文字（Web 上传后调用）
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
│   ├── web_browse/            # 网页浏览：浏览器操控、截图、内容提取
│   │   ├── __init__.py
│   │   ├── prompt.py
│   │   ├── tools.py
│   │   └── browser_agent.py   # Selenium + 视觉模型决策（点击/输入/滚动/截图）
│   └── doc_assistant/         # 文档助手：在工作区内读/写/列文档
│       ├── __init__.py
│       ├── prompt.py
│       ├── tools.py
│       └── doc_tools.py       # read_document、write_document、list_documents（由 tools 引用）
├── data/                      # 知识库与离线数据（运行时可生成）
│   ├── School.txt             # 校园类知识
│   ├── Personal.txt           # 个人类知识
│   ├── Other.txt              # 其他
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
| 浏览器自动化 | `selenium`, `webdriver-manager` |
| 知识库检索   | `numpy`, `jieba`, `rank-bm25` |
| 爬虫/解析    | `requests`, `beautifulsoup4` |
| Google 搜索  | `google-api-python-client` |

---

## 配置说明

在项目根目录创建 `.env` 文件（勿提交至版本库）：

```env
# 主模型 API（对话、分类、摘要等），可配置 base_url 指向兼容 OpenAI 的推理服务
OPENAI_API_KEY=sk-xxxxxx

# 可选：视觉/Embedding 等若使用不同 Key
OPENAI_API_KEY_2=sk-xxxxxx

# Google 自定义搜索（Tool/Google_search.py）
GOOGLE_API_KEY=xxxxxx
GOOGLE_CSE_ID=xxxxxx
```

- `Config/config.py` 中可修改：`model_name`、`max_tokens`、`MAX_WORKERS`、`JIAODIAN_START_PAGE`、`ALLOWED_CMD_DIRS`（`run_cmd` 与文档助手工作区）。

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
执行 `pip install -r requirements.txt`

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
| 通用工具   | `run_cmd` | 在允许目录下执行 Shell | 建目录、列目录、移动/复制文件 |
| 通用工具   | `run_pip` | pip install / list | 安装缺失依赖、排查环境 |
| 子 Agent   | `campus_info` | 校内新闻、一卡通、图书馆 | “最近技大焦点新闻”“图书馆开放时间”“一卡通余额查询” |
| 子 Agent   | `student_service` | 教务成绩等（需学号密码） | “查上学期成绩”“查 GPA” |
| 子 Agent   | `web_browse` | 浏览器打开页面、操作、截图、识图 | “打开某链接并提取正文”“截一张图并识别” |
| 子 Agent   | `doc_assistant` | 工作区内文档读/写/列 | “在实习周报文件夹里新建周报”“读这个 docx 并摘要” |

---

## 知识库与 RAG

1. **写入**：每轮对话结束后，主流程根据助手回复做**分类**（School/Personal/Other）与**摘要**，追加写入 `data/School.txt`、`data/Personal.txt` 或 `data/Other.txt`。
2. **检索**：  
   - 对用户输入做**意图分类**与**查询改写**（结合历史），再在对应知识库内做**向量 + BM25** 混合检索，RRF 融合后取 top_k 注入主 Prompt。
3. **索引**：启动时调用 `load_and_index_all()` 构建/更新知识库索引（向量与 BM25）。

---

## 扩展开发

- **新增通用工具**：在 `Tool/` 下实现函数 → 在 `Tool/tools_description.py` 中增加 Schema → 在 `Run.py` 的 `TOOL_FUNCTIONS` 中注册。
- **新增子 Agent**：在 `sub_agents/` 下新建模块（`__init__.py` 暴露 `name`、`description`、`prompt`、`tools`、`function_registry`）→ 在 `Run.py` 的 `sub_agents_map` 与 `Tool/tools_description.py` 中注册子 Agent 入口。
- **调整人设与规则**：修改 `prompt/Master_prompt.py` 及各子 Agent 的 `prompt.py`。

---

## 注意事项

- **浏览器 Agent**：依赖本机 Chrome/Edge，使用 `webdriver-manager` 管理驱动；首次运行可能需下载驱动。
- **教务查分**：需真实学号与密码，仅用于本地模拟登录，请勿将 `.env` 或含密码的配置提交到仓库。
- **日志**：运行日志位于 `Logs/log/`（按脚本与时间命名），便于排查问题。
- **工作区与安全**：`run_cmd` 与 `doc_assistant` 仅允许在 `Config.config.ALLOWED_CMD_DIRS` 指定目录下操作，请勿随意扩大范围。

---

## 许可证

内部使用，详见项目 LICENSE 说明。
