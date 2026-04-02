# =============================================================================
# 网页端看板娘：多角色配置（Live2D 文案、间隔、模型 URL 等）
# 存储：mascot/data/mascot_settings.json；首次缺失时从 mascot/static/config.json 种子化
# =============================================================================

from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any, Dict, List, Optional

_VERSION = 1
_DEFAULT_CHAR_ID = "default"


def _web_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _project_root() -> str:
    """web/ 的上一级，即仓库根目录。"""
    return os.path.dirname(_web_dir())


def _settings_path() -> str:
    return os.path.normpath(os.path.join(_project_root(), "mascot", "data", "mascot_settings.json"))


def _static_config_path() -> str:
    return os.path.normpath(os.path.join(_project_root(), "mascot", "static", "config.json"))


def _read_json(path: str) -> Optional[Dict[str, Any]]:
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _default_character_from_static() -> Dict[str, Any]:
    raw = _read_json(_static_config_path()) or {}
    behavior = raw.get("behavior")
    if not isinstance(behavior, dict):
        behavior = {}
    name = "默认看板娘"
    og = behavior.get("openingGreeting")
    if isinstance(og, str) and og.strip():
        name = og.strip()[:24]
    mu = str(raw.get("modelUrl") or "").strip() or (
        "/static/mascot/models/haru_greeter/runtime/haru_greeter_t05.model3.json"
    )
    return {
        "id": _DEFAULT_CHAR_ID,
        "name": name,
        "modelUrl": mu,
        "modelCandidates": [mu],
        "width": int(raw.get("width") or 210),
        "height": int(raw.get("height") or 246),
        "behavior": behavior,
    }


def _normalize_behavior(b: Any) -> Dict[str, Any]:
    if not isinstance(b, dict):
        b = {}
    base = _default_character_from_static()["behavior"]
    out = dict(base)
    for k, v in b.items():
        out[k] = v
    # 数组字段必须是 list of str
    for key in ("greetLines", "featureTips"):
        if key in out:
            if isinstance(out[key], str):
                lines = [x.strip() for x in out[key].splitlines() if x.strip()]
                out[key] = lines
            elif isinstance(out[key], list):
                out[key] = [str(x) for x in out[key] if str(x).strip()]
            else:
                out[key] = base.get(key, [])
    return out


def _normalize_character(c: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(c, dict):
        return None
    cid = str(c.get("id") or "").strip()
    if not cid or not re.match(r"^[a-zA-Z0-9_-]{1,64}$", cid):
        return None
    name = str(c.get("name") or "").strip() or cid
    model_url = str(c.get("modelUrl") or "").strip()
    if not model_url:
        return None
    try:
        w = int(c.get("width", 210))
        h = int(c.get("height", 246))
    except (TypeError, ValueError):
        w, h = 210, 246
    w = max(80, min(800, w))
    h = max(80, min(1200, h))
    cands_in = c.get("modelCandidates")
    cands: List[str] = []
    if isinstance(cands_in, list):
        for u in cands_in[:48]:
            s = str(u).strip()
            if s.startswith("/") and len(s) <= 2048:
                cands.append(s)
    cands = list(dict.fromkeys(cands))
    if not cands:
        cands = [model_url[:2048]]
    elif model_url[:2048] not in cands:
        cands.insert(0, model_url[:2048])
    return {
        "id": cid,
        "name": name[:80],
        "modelUrl": model_url[:2048],
        "modelCandidates": cands,
        "width": w,
        "height": h,
        "behavior": _normalize_behavior(c.get("behavior")),
    }


def _normalize_payload(data: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(data, dict):
        return None
    chars_in = data.get("characters")
    if not isinstance(chars_in, list) or len(chars_in) < 1:
        return None
    characters: List[Dict[str, Any]] = []
    seen: set = set()
    for item in chars_in:
        ch = _normalize_character(item)
        if ch is None:
            continue
        if ch["id"] in seen:
            continue
        seen.add(ch["id"])
        characters.append(ch)
    if not characters:
        return None
    active = str(data.get("activeId") or "").strip()
    if active not in {c["id"] for c in characters}:
        active = characters[0]["id"]
    return {"version": _VERSION, "activeId": active, "characters": characters}


def load_mascot_settings() -> Dict[str, Any]:
    path = _settings_path()
    raw = _read_json(path)
    if raw is None:
        seed = _default_character_from_static()
        return {"version": _VERSION, "activeId": seed["id"], "characters": [seed]}
    normalized = _normalize_payload(raw)
    if normalized is None:
        seed = _default_character_from_static()
        return {"version": _VERSION, "activeId": seed["id"], "characters": [seed]}
    return normalized


def save_mascot_settings(data: Dict[str, Any]) -> bool:
    normalized = _normalize_payload(data)
    if normalized is None:
        return False
    path = _settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False, indent=2)
    return True


def effective_mascot_config() -> Dict[str, Any]:
    """与 static/mascot/config.json 同形，供前端 Live2D 直接消费。"""
    st = load_mascot_settings()
    active_id = st.get("activeId")
    characters = st.get("characters") or []
    char = None
    for c in characters:
        if isinstance(c, dict) and c.get("id") == active_id:
            char = c
            break
    if char is None and characters:
        char = characters[0]
    if char is None:
        char = _default_character_from_static()
    behavior = char.get("behavior") if isinstance(char.get("behavior"), dict) else {}
    return {
        "version": _VERSION,
        "modelUrl": str(char.get("modelUrl") or ""),
        "width": int(char.get("width") or 210),
        "height": int(char.get("height") or 246),
        "behavior": _normalize_behavior(behavior),
    }


def update_character_model(
    character_id: str,
    model_url: str,
    width: Optional[int] = None,
    height: Optional[int] = None,
    model_candidates: Optional[List[str]] = None,
) -> bool:
    """更新指定角色的 modelUrl；可选画布宽高、候选模型 URL 列表（上传 ZIP/文件夹后写入）。"""
    data = load_mascot_settings()
    chars = data.get("characters") or []
    for c in chars:
        if c.get("id") != character_id:
            continue
        c["modelUrl"] = model_url
        if model_candidates is not None:
            norm = _normalize_character({**c, "modelUrl": model_url, "modelCandidates": model_candidates})
            if norm:
                c["modelCandidates"] = norm["modelCandidates"]
        if width is not None:
            try:
                c["width"] = max(80, min(800, int(width)))
            except (TypeError, ValueError):
                pass
        if height is not None:
            try:
                c["height"] = max(80, min(1200, int(height)))
            except (TypeError, ValueError):
                pass
        return save_mascot_settings(data)
    return False


def append_character_with_model(
    name: str,
    model_url: str,
    model_candidates: List[str],
    width: Optional[int] = None,
    height: Optional[int] = None,
) -> Optional[str]:
    """追加新角色（含 modelCandidates），返回新角色 id；校验失败返回 None。"""
    nm = (name or "").strip()
    if not nm:
        return None
    data = load_mascot_settings()
    chars = list(data.get("characters") or [])
    seed = _default_character_from_static()
    wid = int(width) if width is not None else int(seed.get("width") or 210)
    hei = int(height) if height is not None else int(seed.get("height") or 246)
    wid = max(80, min(800, wid))
    hei = max(80, min(1200, hei))
    cid = f"char_{uuid.uuid4().hex[:16]}"
    raw: Dict[str, Any] = {
        "id": cid,
        "name": nm[:80],
        "modelUrl": model_url,
        "modelCandidates": model_candidates,
        "width": wid,
        "height": hei,
        "behavior": _normalize_behavior(seed.get("behavior")),
    }
    norm = _normalize_character(raw)
    if not norm:
        return None
    chars.append(norm)
    data["characters"] = chars
    if not save_mascot_settings(data):
        return None
    return cid
