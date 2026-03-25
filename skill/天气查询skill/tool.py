# =============================================================================
# 本 Skill 的工具定义与可执行注册表（进入 Skill 后替换 Master 的 tools）
# =============================================================================

import json
from pathlib import Path

# 与 use_manual.py 中 name 一致，供网页端 user_config 合并
SKILL_ID = "skill_weather_demo"


def _load_config() -> dict:
    p = Path(__file__).resolve().parent / "config.jsonl"
    if not p.is_file():
        return {}
    out = {}
    try:
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                if isinstance(row, dict):
                    out.update(row)
    except Exception:
        pass
    return out


def _effective_config() -> dict:
    base = _load_config()
    try:
        from skill.settings_store import get_skill_user_config

        user = get_skill_user_config(SKILL_ID)
        if user:
            merged = {**base}
            for k, v in user.items():
                if v is not None and str(v).strip() != "":
                    merged[k] = v
            return merged
    except Exception:
        pass
    return base


def query_weather(city: str) -> dict:
    """
    演示用天气查询：config.jsonl 与网页 Skill 设置中的用户参数合并后作为默认值。
    """
    cfg = _effective_config()
    c = (city or "").strip() or str(cfg.get("default_city") or "深圳")
    try:
        temp = int(cfg.get("demo_temp_c", 22))
    except (TypeError, ValueError):
        temp = 22
    return {
        "city": c,
        "condition": str(cfg.get("demo_condition", "晴")),
        "temp_c": temp,
        "humidity": str(cfg.get("demo_humidity", "65%")),
        "source": "demo_static",
        "config_note": cfg.get("note", ""),
    }


tool_description = [
    {
        "type": "function",
        "function": {
            "name": "query_weather",
            "description": "查询指定城市的演示天气数据（静态示例，用于调试 Skill 与工具注册）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名，如 深圳、北京；可留空则使用配置默认城市。",
                    },
                },
                "required": [],
            },
        },
    },
]

FUNCTION_REGISTRY = {
    "query_weather": query_weather,
}
