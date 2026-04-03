# =============================================================================
# API 配置：从 Config/api_key.json 读写 main/fast/simple 与 presets，构建 OpenAI client
# =============================================================================

import json
import os
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx
from openai import OpenAI

_API_KEY_JSON = "api_key.json"
_config_dir = os.path.dirname(os.path.abspath(__file__))
_path = os.path.join(_config_dir, _API_KEY_JSON)

# 简单内存缓存：按文件 mtime 失效；POST 保存后调用 clear_cache() 清空
_raw_cache: Optional[Dict[str, Any]] = None
_raw_mtime: Optional[float] = None


def _mtime() -> float:
    try:
        return os.path.getmtime(_path) if os.path.isfile(_path) else 0.0
    except OSError:
        return 0.0


def _normalize_history_message_count(v: Any) -> int:
    """飞书侧取最近若干条对话发给 Agent；默认 3，限制在 1～50。"""
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = 3
    return max(1, min(50, n))


def _load_raw() -> Dict[str, Any]:
    """从磁盘读取 api_key.json，解析失败或不存在时返回空结构。"""
    global _raw_cache, _raw_mtime
    m = _mtime()
    if _raw_cache is not None and _raw_mtime == m:
        return _raw_cache
    _raw_cache = None
    _raw_mtime = None
    _default = {"main": {}, "fast": {}, "simple": {}, "presets": [], "current_preset_id": None, "feishu": {}}
    if not os.path.isfile(_path):
        return dict(_default)
    try:
        with open(_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return dict(_default)
    if not isinstance(data, dict):
        return dict(_default)
    main = data.get("main") or {}
    fast = data.get("fast") or {}
    simple = data.get("simple") or {}
    presets = data.get("presets")
    if not isinstance(presets, list):
        presets = []
    # 归一化预设：每个预设为 { id, name, main, fast, simple }；兼容旧格式 { id, name, model, api_key, base_url }
    out_presets = []
    for p in presets:
        if not isinstance(p, dict):
            continue
        pid = (p.get("id") or "").strip() or f"preset_{len(out_presets)+1}"
        name = (p.get("name") or "").strip() or "未命名"
        if "main" in p and isinstance(p.get("main"), dict):
            pmain = dict(p["main"])
            pfast = dict(p.get("fast") or {})
            psimple = dict(p.get("simple") or {})
        else:
            pmain = {"model": (p.get("model") or "").strip(), "api_key": (p.get("api_key") or "").strip(), "base_url": (p.get("base_url") or "").strip()}
            pfast = {}
            psimple = {}
        out_presets.append({"id": pid, "name": name, "main": pmain, "fast": pfast, "simple": psimple})
    presets = out_presets
    current_preset_id = (data.get("current_preset_id") or "").strip() or None
    feishu = data.get("feishu")
    if not isinstance(feishu, dict):
        feishu = {}
    feishu = {
        "enabled": bool(feishu.get("enabled")),
        "app_id": (feishu.get("app_id") or "").strip(),
        "app_secret": (feishu.get("app_secret") or "").strip(),
        "agent_chat_url": (feishu.get("agent_chat_url") or "").strip() or "http://127.0.0.1:8000/api/chat",
        "history_message_count": _normalize_history_message_count(feishu.get("history_message_count")),
    }
    _raw_cache = {"main": main, "fast": fast, "simple": simple, "presets": presets, "current_preset_id": current_preset_id, "feishu": feishu}
    _raw_mtime = m
    return _raw_cache


def clear_cache() -> None:
    """POST 保存后调用，使下次 get 从磁盘重新读取。"""
    global _raw_cache, _raw_mtime
    _raw_cache = None
    _raw_mtime = None


def add_preset_from_main_block(name: str) -> List[Dict[str, Any]]:
    """
    将当前 main 块复制为一条新预设并返回更新后的 presets 列表（不写入文件）。
    供 Web 端「保存为预设」时调用；调用方将返回的列表并入 body["presets"] 后调用 save_api_key_config。
    """
    raw = _load_raw()
    main = raw.get("main") or {}
    presets = list(raw.get("presets") or [])
    preset_id = f"preset_{len(presets) + 1}"
    presets.append({
        "id": preset_id,
        "name": (name or "").strip() or "未命名",
        "model": (main.get("model") or "").strip(),
        "api_key": (main.get("api_key") or "").strip(),
        "base_url": (main.get("base_url") or "").strip(),
    })
    return presets


# 占位符：前端未修改 key 时传回的值，不覆盖已有 api_key
_MASK_PREFIX = "***"


def _is_placeholder_key(value: Any) -> bool:
    """判断是否为占位符（未修改的 key）：空、***、或脱敏格式如 xxxx***yyyy。"""
    if value is None:
        return True
    s = str(value).strip()
    if s == "":
        return True
    if s.startswith(_MASK_PREFIX) and len(s) <= 8:
        return True
    if "***" in s and len(s) <= 15:
        return True
    return False


def add_preset_from_request(
    name: str,
    main_from_request: Dict[str, Any],
    fast_from_request: Dict[str, Any],
    simple_from_request: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    用请求体中的 main/fast/simple（当前表单）生成一条新预设并返回更新后的 presets 列表。
    各块 api_key 若为占位符则用磁盘上对应块的原 api_key 填充。
    """
    import time
    raw = _load_raw()
    existing_main = raw.get("main") or {}
    existing_fast = raw.get("fast") or {}
    existing_simple = raw.get("simple") or {}
    presets = list(raw.get("presets") or [])

    def resolve_block(incoming: Dict, existing: Dict) -> Dict:
        out = {"model": (incoming.get("model") or "").strip(), "base_url": (incoming.get("base_url") or "").strip()}
        key_val = (incoming.get("api_key") or "").strip()
        if _is_placeholder_key(key_val):
            key_val = (existing.get("api_key") or "").strip()
        out["api_key"] = key_val
        return out

    preset_id = f"preset_{int(time.time() * 1000)}"
    presets.append({
        "id": preset_id,
        "name": (name or "").strip() or "未命名",
        "main": resolve_block(main_from_request or {}, existing_main),
        "fast": resolve_block(fast_from_request or {}, existing_fast),
        "simple": resolve_block(simple_from_request or {}, existing_simple),
    })
    return presets


def _mask_key(api_key: Any) -> str:
    """脱敏：返回前四位 + *** + 后四位。"""
    if not api_key:
        return ""
    s = str(api_key).strip()
    if len(s) <= 8:
        return "********"
    return s[:4] + "***" + s[-4:]


def _block_ok(block: Dict[str, Any]) -> bool:
    """main/fast/simple 任一块需 model、api_key 均非空才视为已配置。"""
    if not block or not isinstance(block, dict):
        return False
    model = (block.get("model") or "").strip()
    key = (block.get("api_key") or "").strip()
    return bool(model and key)


def get_api_key_config(masked: bool = True) -> Dict[str, Any]:
    """
    返回整份配置，供 GET /api/api_key_config 使用。
    masked=True 时对 main/fast/simple 及 presets 中的 api_key 脱敏，以及对 feishu.app_secret 脱敏。
    needs_config=True 表示 main/fast/simple 任一块缺少 model 或 api_key。
    """
    raw = _load_raw()
    main = dict(raw.get("main") or {})
    fast = dict(raw.get("fast") or {})
    simple = dict(raw.get("simple") or {})
    presets = list(raw.get("presets") or [])
    feishu = dict(raw.get("feishu") or {})

    needs_config = not (_block_ok(main) and _block_ok(fast) and _block_ok(simple))

    if masked:
        for block in (main, fast, simple):
            if block.get("api_key"):
                block["api_key"] = _mask_key(block["api_key"])
        if feishu.get("app_secret"):
            feishu["app_secret"] = _mask_key(feishu["app_secret"])
        out_presets = []
        for p in presets:
            p = dict(p) if isinstance(p, dict) else {}
            for block_name in ("main", "fast", "simple"):
                b = p.get(block_name)
                if isinstance(b, dict):
                    b = dict(b)
                    if b.get("api_key"):
                        b["api_key"] = _mask_key(b["api_key"])
                    p[block_name] = b
            out_presets.append(p)
        presets = out_presets

    current_preset_id = raw.get("current_preset_id")
    return {
        "main": main,
        "fast": fast,
        "simple": simple,
        "presets": presets,
        "current_preset_id": current_preset_id,
        "feishu": feishu,
        "needs_config": needs_config,
    }


def get_main_config() -> Dict[str, str]:
    """返回 main 块的 { model, api_key, base_url }。"""
    raw = _load_raw()
    b = raw.get("main") or {}
    return {
        "model": (b.get("model") or "").strip(),
        "api_key": (b.get("api_key") or "").strip(),
        "base_url": (b.get("base_url") or "").strip(),
    }


def get_fast_config() -> Dict[str, str]:
    """返回 fast 块的 { model, api_key, base_url }。"""
    raw = _load_raw()
    b = raw.get("fast") or {}
    return {
        "model": (b.get("model") or "").strip(),
        "api_key": (b.get("api_key") or "").strip(),
        "base_url": (b.get("base_url") or "").strip(),
    }


def get_simple_config() -> Dict[str, str]:
    """返回 simple 块的 { model, vision_model, api_key, base_url }。"""
    raw = _load_raw()
    b = raw.get("simple") or {}
    return {
        "model": (b.get("model") or "").strip(),
        "vision_model": (b.get("vision_model") or "").strip(),
        "api_key": (b.get("api_key") or "").strip(),
        "base_url": (b.get("base_url") or "").strip(),
    }


def get_feishu_config() -> Dict[str, Any]:
    """返回飞书块的配置，供 feishu 模块与 Web 使用。"""
    raw = _load_raw()
    f = raw.get("feishu") or {}
    return {
        "enabled": bool(f.get("enabled")),
        "app_id": (f.get("app_id") or "").strip(),
        "app_secret": (f.get("app_secret") or "").strip(),
        "agent_chat_url": (f.get("agent_chat_url") or "").strip() or "http://127.0.0.1:8000/api/chat",
        "history_message_count": _normalize_history_message_count(f.get("history_message_count")),
    }


def get_public_app_base_url() -> str:
    """
    用户浏览器可访问的 Web 服务根 URL（无尾斜杠），与 feishu.agent_chat_url 同源。
    用于在回复中拼完整下载链接；请在设置里将「Agent 聊天 API」指向实际访问地址（含主机与端口）。
    """
    try:
        u = (get_feishu_config().get("agent_chat_url") or "").strip() or "http://127.0.0.1:8000/api/chat"
        p = urlparse(u)
        if p.scheme and p.netloc:
            return f"{p.scheme}://{p.netloc}".rstrip("/")
    except Exception:
        pass
    return "http://127.0.0.1:8000"


def _build_client(
    api_key: str,
    base_url: str,
    *,
    read_timeout: float = 120.0,
) -> Optional[OpenAI]:
    """
    构建 OpenAI 客户端；为 HTTP 设置读超时，避免意图分类、embedding 等在接口无响应时一直卡住。
    """
    if not (api_key and api_key.strip()):
        return None
    kwargs: Dict[str, Any] = {
        "api_key": api_key.strip(),
        "timeout": httpx.Timeout(connect=20.0, read=read_timeout, write=120.0, pool=30.0),
    }
    if base_url and base_url.strip():
        kwargs["base_url"] = base_url.strip()
    return OpenAI(**kwargs)


def get_main_client() -> Optional[OpenAI]:
    """主模式用 client。"""
    c = get_main_config()
    return _build_client(c["api_key"], c["base_url"], read_timeout=600.0)


def get_fast_client() -> Optional[OpenAI]:
    """Fast 模式用 client。"""
    c = get_fast_config()
    return _build_client(c["api_key"], c["base_url"], read_timeout=180.0)


def get_simple_client() -> Optional[OpenAI]:
    """简单任务 / 知识库等用 client。"""
    c = get_simple_config()
    return _build_client(c["api_key"], c["base_url"], read_timeout=180.0)


def save_feishu_config(feishu_data: Dict[str, Any]) -> None:
    """仅更新并保存 feishu 块（用于飞书独立版块保存与启用/停用 bot）。"""
    raw = _load_raw()
    existing = raw.get("feishu") or {}
    feishu = dict(existing)
    if "enabled" in feishu_data:
        feishu["enabled"] = bool(feishu_data.get("enabled"))
    if feishu_data.get("app_id") is not None:
        feishu["app_id"] = (feishu_data.get("app_id") or "").strip()
    if feishu_data.get("agent_chat_url") is not None:
        feishu["agent_chat_url"] = (feishu_data.get("agent_chat_url") or "").strip() or "http://127.0.0.1:8000/api/chat"
    secret = (feishu_data.get("app_secret") or "").strip()
    if not _is_placeholder_key(secret) and secret:
        feishu["app_secret"] = secret
    elif existing.get("app_secret"):
        feishu["app_secret"] = (existing.get("app_secret") or "").strip()
    if "history_message_count" in feishu_data:
        feishu["history_message_count"] = _normalize_history_message_count(feishu_data.get("history_message_count"))
    else:
        feishu["history_message_count"] = _normalize_history_message_count(feishu.get("history_message_count"))
    raw["feishu"] = feishu
    payload = {
        "main": raw.get("main", {}),
        "fast": raw.get("fast", {}),
        "simple": raw.get("simple", {}),
        "presets": raw.get("presets", []),
        "current_preset_id": raw.get("current_preset_id"),
        "feishu": feishu,
    }
    os.makedirs(_config_dir, exist_ok=True)
    with open(_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    clear_cache()


def save_api_key_config(data: Dict[str, Any]) -> None:
    """
    将 main/fast/simple/presets/current_preset_id 写入 Config/api_key.json。
    若某块的 api_key 为占位符，则保留该块在磁盘上的原 api_key，不覆盖。
    预设格式为 { id, name, main, fast, simple }。
    """
    raw = _load_raw()
    main = dict(data.get("main") or {})
    fast = dict(data.get("fast") or {})
    simple = dict(data.get("simple") or {})
    presets = data.get("presets")
    if not isinstance(presets, list):
        presets = []
    current_preset_id = (data.get("current_preset_id") or "").strip() or None
    feishu_in = data.get("feishu")
    if not isinstance(feishu_in, dict):
        feishu_in = {}
    existing_feishu = raw.get("feishu") or {}

    existing_main = raw.get("main") or {}
    existing_fast = raw.get("fast") or {}
    existing_simple = raw.get("simple") or {}

    def merge_block(incoming: Dict, existing: Dict) -> Dict:
        out = dict(existing)
        out["model"] = (incoming.get("model") or "").strip() or (existing.get("model") or "")
        if "base_url" in incoming:
            out["base_url"] = (incoming.get("base_url") or "").strip()
        else:
            out["base_url"] = (existing.get("base_url") or "").strip()
        key_in = incoming.get("api_key")
        if not _is_placeholder_key(key_in) and key_in is not None:
            out["api_key"] = (key_in or "").strip()
        elif existing.get("api_key"):
            out["api_key"] = existing["api_key"]
        else:
            out["api_key"] = (key_in or "").strip()
        return out

    main = merge_block(main, existing_main)
    fast = merge_block(fast, existing_fast)
    simple = merge_block(simple, existing_simple)

    def _merge_preset_block(incoming: Dict, existing: Dict) -> Dict:
        """合并预设内单块，占位符 key 保留 existing 的值。"""
        inc = dict(incoming) if isinstance(incoming, dict) else {}
        ex = dict(existing) if isinstance(existing, dict) else {}
        model = (inc.get("model") or "").strip() or (ex.get("model") or "").strip()
        base_url = (inc.get("base_url") or "").strip() if (inc.get("base_url") is not None and inc.get("base_url") != "") else (ex.get("base_url") or "").strip()
        key_val = (inc.get("api_key") or "").strip()
        if _is_placeholder_key(key_val) and ex.get("api_key"):
            key_val = (ex.get("api_key") or "").strip()
        return {"model": model, "api_key": key_val, "base_url": base_url}

    existing_presets = {str(x.get("id", "")): x for x in (raw.get("presets") or []) if isinstance(x, dict) and x.get("id")}
    out_presets = []
    for p in presets:
        if not isinstance(p, dict):
            continue
        pid = (p.get("id") or "").strip() or f"preset_{len(out_presets)+1}"
        existing = existing_presets.get(pid) or {}
        name = (p.get("name") or "").strip() or (existing.get("name") or "未命名")
        out_main = _merge_preset_block(p.get("main"), existing.get("main") or {})
        out_fast = _merge_preset_block(p.get("fast"), existing.get("fast") or {})
        out_simple = _merge_preset_block(p.get("simple"), existing.get("simple") or {})
        out_presets.append({"id": pid, "name": name, "main": out_main, "fast": out_fast, "simple": out_simple})

    # 合并 feishu：enabled / app_id / agent_chat_url 直接覆盖；app_secret 占位符则保留原值
    out_feishu = dict(existing_feishu)
    out_feishu.setdefault("enabled", False)
    if "enabled" in feishu_in:
        out_feishu["enabled"] = bool(feishu_in.get("enabled"))
    out_feishu["app_id"] = (feishu_in.get("app_id") or "").strip() or (existing_feishu.get("app_id") or "")
    out_feishu["agent_chat_url"] = (feishu_in.get("agent_chat_url") or "").strip() or (existing_feishu.get("agent_chat_url") or "http://127.0.0.1:8000/api/chat")
    secret_in = (feishu_in.get("app_secret") or "").strip()
    if not _is_placeholder_key(secret_in) and secret_in:
        out_feishu["app_secret"] = secret_in
    elif existing_feishu.get("app_secret"):
        out_feishu["app_secret"] = (existing_feishu.get("app_secret") or "").strip()
    else:
        out_feishu["app_secret"] = secret_in
    if "history_message_count" in feishu_in:
        out_feishu["history_message_count"] = _normalize_history_message_count(feishu_in.get("history_message_count"))
    else:
        out_feishu["history_message_count"] = _normalize_history_message_count(existing_feishu.get("history_message_count"))

    payload = {
        "main": main,
        "fast": fast,
        "simple": simple,
        "presets": out_presets,
        "current_preset_id": current_preset_id,
        "feishu": out_feishu,
    }
    os.makedirs(_config_dir, exist_ok=True)
    with open(_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    clear_cache()
