# SZTU Agent Demo

一个面向深圳技术大学（SZTU）场景的多工具智能助手 Demo，助手昵称 **“浪子”**。

系统基于 LLM（Large Language Model）的 Function Calling 能力驱动，能够自主规划任务、调度多种工具（包括浏览器、搜索引擎、爬虫、Python代码执行器等），并具备 **RAG（检索增强生成）** 和 **长期记忆** 能力。

---

## 🌟 核心特性

*   **多工具协同**：支持 Google 搜索、新闻爬取、教务系统查分、图书馆检索、Python 代码执行、图片识别等。
*   **智能浏览器 Agent**：内置 `Browser Agent`，能够自主操控浏览器（点击、输入、滚动、截图），解决无法通过 API 获取数据的动态网页场景。
*   **RAG 知识库**：
    *   **自动沉淀**：对话过程中自动提取有价值信息，经过去口语化、结构化总结后存入知识库。
    *   **混合检索**：采用 Vector (Embedding) + Keyword (BM25) + RRF (Reciprocal Rank Fusion) 混合检索算法，保证召回率。
    *   **查询改写**：内置 `Query Rewrite` 模块，根据对话历史自动补全指代、优化查询语句。
*   **意图识别与路由**：精准识别用户意图（School/Personal/Other），路由到不同的知识库或处理流程。
*   **多模态交互**：支持文本输入、语音转文字（Web UI）、图片内容理解。

---

## 📂 目录结构

```
Config/             # 配置文件（模型参数、API Key配置等）
Tool/               # 工具集（核心能力模块）
├── browser_agent.py        # 浏览器自动化 Agent
├── content_summarizer.py   # 对话总结与知识提炼
├── search_knowledge_base.py# 知识库索引与检索核心
├── tools_description.py    # 工具 Schema 定义（提供给 LLM）
└── ... (其他工具: Google搜索, OCR, 爬虫等)
data/               # 本地数据存储
├── School.txt / Personal.txt / Other.txt  # 知识库文件
└── ... (离线爬取的文本数据)
prompt/             # 提示词工程 (Prompt Engineering)
├── Master_prompt.py        # 主 Agent 设定
├── Knowledge_base_*.py     # 知识库相关 Prompt (分类、总结)
├── Query_rewrite_prompt.py # 查询改写 Prompt
└── ...
Logs/               # 运行日志
Run.py              # 命令行启动入口 (Main Loop)
web_ui.py           # Streamlit Web 界面入口
api.py              # FastAPI 后端接口 (可选)
requirements.txt    # 项目依赖
```

---

## 🛠️ 已接入能力

| 工具名 | 核心功能 | 典型场景 |
| :--- | :--- | :--- |
| `run_browser_agent` | **浏览器自主操控**<br>能够访问任意网页，执行点击/截图/提取任务 | “去教务处官网截一张最新通知的图” |
| `google_search` | **联网搜索**<br>利用 Google 搜索获取校外/通用信息 | “深圳有哪些大学生创业比赛？” |
| `search_jiaodian_news` | **校内新闻检索**<br>检索“技大焦点”历史新闻库 | “最近学校运动会是谁拿了冠军？” |
| `search_library_data` | **图书馆检索**<br>查询馆藏书籍与推荐主题 | “帮我找几本关于深度学习的书” |
| `search_jiaowu_score` | **教务查分**<br>模拟登录教务系统获取成绩单 | “查一下我上学期的 GPA” |
| `analyze_image` | **视觉理解**<br>识别并描述图片内容 | (上传图片) “这张海报上写了什么时间？” |
| `execute_python_code` | **代码解释器**<br>执行 Python 代码进行计算或处理 | “计算一下这组数据的标准差” |

---

## 🚀 快速开始

### 1. 环境准备

确保安装 Python 3.10+，并安装依赖：

```bash
pip install -r requirements.txt
```

*(主要依赖包括：`openai`, `selenium`, `streamlit`, `rank_bm25`, `jieba`, `numpy`, `webdriver_manager` 等)*

### 2. 配置 API Key

在项目根目录创建 `.env` 文件：

```env
# 核心模型服务 (推荐 DeepSeek 或 OpenAI)
OPENAI_API_KEY=sk-xxxxxx
# Google Search API (用于联网搜索)
GOOGLE_API_KEY=xxxxxx
GOOGLE_CSE_ID=xxxxxx
# (可选) 独立的 Vision 模型 Key
OPENAI_API_KEY_2=sk-xxxxxx
```

### 3. 运行方式

#### 方式 A：命令行模式 (CLI)

最纯粹的交互体验，适合调试。

```bash
python Run.py
```

#### 方式 B：Web 界面 (Streamlit)

提供类似 ChatGPT 的图形化界面，支持语音和文件上传。

```bash
streamlit run web_ui.py
```

---

## 🧠 知识库工作流

系统具备自动学习和检索能力，流程如下：

1.  **查询优化 (Query Rewrite)**:
    *   用户输入：“它几点关门？”
    *   改写后：“深圳技术大学图书馆几点关门？”（补全主语，消除指代）
2.  **混合检索 (Hybrid Search)**:
    *   同时进行向量检索 (Embedding) 和关键词检索 (BM25)。
    *   使用 RRF 算法融合排序，提取最相关的知识片段。
3.  **回答生成 (Generation)**:
    *   LLM 结合检索到的知识和工具结果生成回答。
4.  **知识沉淀 (Knowledge Distillation)**:
    *   对话结束后，系统自动评估内容价值。
    *   调用 `summarize_dialogue` 将对话转化为结构化 Q&A。
    *   存入 `data/School.txt` (或其他分类)，供下次召回。

---

## ⚠️ 注意事项

*   **Browser Agent**: 需要本机安装 Chrome/Edge 浏览器。首次运行会自动下载对应驱动。
*   **教务查分**: 涉及模拟登录，需要提供真实的学号密码（仅在本地运行，不会上传第三方）。
*   **日志**: 详细的运行日志保存在 `Logs/` 目录下，用于排查问题。

---

## 📝 扩展开发

*   **添加新工具**: 在 `Tool/` 下创建新脚本 -> 在 `Tool/tools_description.py` 定义 Schema -> 在 `Run.py` 注册映射。
*   **调整人设**: 修改 `prompt/Master_prompt.py` 中的提示词。
