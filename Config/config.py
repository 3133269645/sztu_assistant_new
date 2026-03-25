# =============================================================================
# 全局配置：模型名称、并发数、爬虫起始页等
# =============================================================================

# 通用工具并发执行时的最大线程数
MAX_WORKERS = 10

# 大模型与生成长度
model_name = "gpt-5.1"
max_tokens = 8000

# 简单定性任务专用模型（意图识别、问题改写、知识库分类/摘要、推荐问题、计划生成/重规划/摘要等，不涉及工具调用）
model_name_simple = "gpt-4o"

# Fast 模式专用模型
model_name_fast = "gpt-4o"

# 技大焦点新闻增量爬虫的起始页码
JIAODIAN_START_PAGE = 111

# CMD 工具允许的工作目录（仅允许在这些目录及其子目录下执行命令）
# 可配置为项目内目录或用户指定的沙箱目录（在 web 目录下运行时用 static/...），例如 ["workspace", "data", "static/temp_docs"]
ALLOWED_CMD_DIRS = [
    "data",
    "static/temp_docs",
    "static/temp_images",
    "captured_content",
]

# 知识库 RAG：向量库持久化、召回数量与最终返回条数
CHROMA_PERSIST_DIR = "data/chroma"
# 向量召回条数；开启 BM25 时亦为 BM25 重排的候选池大小（仅对这些片段算 BM25，非全库）
RECALL_TOP_K = 12
KNOWLEDGE_TOP_K = 3  # BM25 重排后注入对话的条数（Web 可配，宜 ≤ RECALL_TOP_K）
# BM25 分数低于此值的片段不返回（可在 config_overrides.json 覆盖）
KNOWLEDGE_MIN_SCORE = 0.5

# -----------------------------------------------------------------------------
# 运行时覆盖：从 web/data/config_overrides.json 加载，供 Web 端设置页修改
# -----------------------------------------------------------------------------
import json
import os

_CONFIG_OVERRIDE_KEYS = {
    "MAX_WORKERS": int,
    "model_name": str,
    "max_tokens": int,
    "model_name_simple": str,
    "model_name_fast": str,
    "JIAODIAN_START_PAGE": int,
    "ALLOWED_CMD_DIRS": list,  # 存为 list，前端传 list 或逗号分隔字符串
    "CHROMA_PERSIST_DIR": str,
    "RECALL_TOP_K": int,
    "KNOWLEDGE_TOP_K": int,  # BM25 重排后注入对话的条数（Web 可配）
    "KNOWLEDGE_MIN_SCORE": float,
}

def _get_overrides_path():
    return os.path.join(os.path.dirname(__file__), "..", "web", "data", "config_overrides.json")


def load_overrides():
    """从 config_overrides.json 读取并覆盖当前模块的配置项。"""
    path = _get_overrides_path()
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    g = globals()
    for k, v in data.items():
        if k not in _CONFIG_OVERRIDE_KEYS:
            continue
        typ = _CONFIG_OVERRIDE_KEYS[k]
        if typ is list and isinstance(v, str):
            v = [s.strip() for s in v.split(",") if s.strip()]
        elif typ is int and v is not None:
            v = int(v)
        elif typ is float and v is not None:
            v = float(v)
        elif typ is bool and v is not None:
            v = bool(v) if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
        if k in g:
            g[k] = v


def get_export_config():
    """返回当前配置的字典，供 API 读取。"""
    load_overrides()
    g = globals()
    return {k: g.get(k) for k in _CONFIG_OVERRIDE_KEYS if k in g}


def save_overrides(data: dict):
    """将覆盖项写入 config_overrides.json。仅写入 _CONFIG_OVERRIDE_KEYS 中的键。"""
    path = _get_overrides_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    filtered = {k: data[k] for k in _CONFIG_OVERRIDE_KEYS if k in data}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(filtered, f, ensure_ascii=False, indent=2)
    load_overrides()


# 模块加载时应用一次覆盖
load_overrides()
