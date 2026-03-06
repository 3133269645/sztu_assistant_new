# =============================================================================
# 全局配置：模型名称、并发数、爬虫起始页等
# =============================================================================

# 通用工具并发执行时的最大线程数
MAX_WORKERS = 10

# 大模型与生成长度
model_name = "gpt-5.1"
max_tokens = 8000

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
