# -*- coding: utf-8 -*-
# =============================================================================
# Web 服务：FastAPI 提供聊天流式接口、会话与个人信息管理、图片上传与语音转录
# =============================================================================

import sys
import os
import logging
import subprocess
import uvicorn
from fastapi import FastAPI, Request, UploadFile, File, Form, Query
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse, StreamingResponse, Response, FileResponse
from pydantic import BaseModel
from typing import List, Dict, Any, Optional, Tuple
import shutil
import time
import json
import threading
import queue
import uuid
import tempfile
from urllib.parse import quote

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_WEB_DIR = os.path.dirname(os.path.abspath(__file__))
if _WEB_DIR not in sys.path:
    sys.path.insert(0, _WEB_DIR)
from Run import run_master_agent, write_to_knowledge_base
from token_consume import token_tracker
from token_consume.session_token_store import get_session_token_stats
from web_session.topics import (
    append_assistant_for_topic,
    append_user_for_topic,
    delete_topic_store,
    resolve_web_session_topic_id,
    topic_openai_history,
)
from profile.profile_manager import load_profile, save_profile
from Tool.audio_utils import transcribe_audio
from Config.config import get_export_config, save_overrides, load_overrides
from Config.api_key_config import get_api_key_config, save_api_key_config, save_feishu_config, get_feishu_config, add_preset_from_request
from feishu.chat_manager import delete_feishu_thread_for_web_session_id
from mascot_settings_store import (
    load_mascot_settings,
    save_mascot_settings,
    effective_mascot_config,
    update_character_model,
    append_character_with_model,
)
from skill.function.file_url import normalize_file_url, resolve_project_file_abs
from mascot_zip_upload import (
    MAX_ZIP_BYTES,
    safe_extract_zip,
    find_all_model3_json,
    static_file_to_url,
    try_read_canvas_from_model3,
    safe_write_folder_files,
)

# 日志：使用项目统一日志模块，便于查错与按文件/控制台输出
try:
    from Logs.logs import setup_logging, init_app_logging
    init_app_logging()
    logger = setup_logging("web.server")
except Exception:
    logger = logging.getLogger("web.server")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        _h = logging.StreamHandler(sys.stdout)
        _h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s - %(message)s"))
        logger.addHandler(_h)

app = FastAPI()
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(BASE_DIR)
STATIC_DIR = os.path.join(BASE_DIR, "static")
# 看板娘资源在项目根 mascot/static，URL 仍为 /static/mascot/...（须先于 /static 挂载）
MASCOT_STATIC_DIR = os.path.join(_PROJECT_ROOT, "mascot", "static")
CAPTURED_CONTENT_DIR = os.path.join(_PROJECT_ROOT, "captured_content")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
AVATARS_DIR = os.path.join(STATIC_DIR, "avatars")
app.mount("/static/mascot", StaticFiles(directory=MASCOT_STATIC_DIR), name="mascot_static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
# 与 skill.function.file_url.PUBLIC_URL_PATH_RULES 一致：对外 path /captured_content/ → 项目根 captured_content/
os.makedirs(CAPTURED_CONTENT_DIR, exist_ok=True)
app.mount("/captured_content", StaticFiles(directory=CAPTURED_CONTENT_DIR), name="captured_content")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

SESSIONS_FILE = os.path.join(BASE_DIR, "sessions.json")
sessions = {}


def _is_feishu_session_id(session_id: str) -> bool:
    """飞书子会话：session_id 形如 feishu_{chat_id}_{thread_id}。"""
    return bool(session_id and str(session_id).startswith("feishu_"))


# 飞书 bot 子进程：启用时由服务端启动，关闭时终止
_feishu_process: Optional[subprocess.Popen] = None

def load_sessions():
    """从 sessions.json 加载会话列表到内存。"""
    global sessions
    if os.path.exists(SESSIONS_FILE):
        try:
            with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
                sessions = json.load(f)
        except Exception as e:
            logger.warning("加载会话列表失败: %s", e)
            sessions = {}

def save_sessions():
    """将会话字典写回 sessions.json。"""
    try:
        with open(SESSIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(sessions, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning("保存会话列表失败: %s", e)

def update_session(session_id: str, content: str, role: str):
    """追加一条消息到指定会话，若无则新建会话并取内容前 15 字为标题。"""
    timestamp = int(time.time())
    if session_id not in sessions:
        title = content[:15] + ("..." if len(content) > 15 else "")
        src = "feishu" if _is_feishu_session_id(session_id) else "web"
        sessions[session_id] = {
            "id": session_id,
            "title": title,
            "created_at": timestamp,
            "updated_at": timestamp,
            "messages": [],
            "source": src,
        }
    elif "source" not in sessions[session_id]:
        sessions[session_id]["source"] = "feishu" if _is_feishu_session_id(session_id) else "web"

    sessions[session_id]["updated_at"] = timestamp
    sessions[session_id]["messages"].append({
        "role": role,
        "content": content,
        "timestamp": timestamp
    })
    save_sessions()


load_sessions()


def _start_feishu_bot() -> bool:
    """若配置为启用且 App ID/Secret 已填，则启动飞书 bot 子进程；返回是否已启动。"""
    global _feishu_process
    if _feishu_process is not None and _feishu_process.poll() is None:
        return True
    cfg = get_feishu_config()
    if not cfg.get("enabled") or not (cfg.get("app_id") and cfg.get("app_secret")):
        return False
    try:
        _feishu_process = subprocess.Popen(
            [sys.executable, "-m", "feishu.chat"],
            cwd=_PROJECT_ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        logger.info("飞书 bot 已启动 (PID=%s)", _feishu_process.pid)
        return True
    except Exception as e:
        logger.exception("启动飞书 bot 失败: %s", e)
        return False


def _stop_feishu_bot() -> None:
    """终止飞书 bot 子进程。"""
    global _feishu_process
    if _feishu_process is None:
        return
    try:
        _feishu_process.terminate()
        _feishu_process.wait(timeout=5)
    except Exception:
        try:
            _feishu_process.kill()
        except Exception:
            pass
    _feishu_process = None
    logger.info("飞书 bot 已停止")


class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    message: str
    history: List[Dict[str, Any]]
    session_id: str
    use_plan_mode: bool = False
    mode: str = "pro"  # "fast" | "pro" | "plan"
    plan_user_reply: Optional[str] = None  # Plan 模式下对 ask_user 的回复，续传同一轮思考

class ProfileModel(BaseModel):
    name: str
    grade: str
    major: str
    student_id: str
    password: str


@app.on_event("startup")
def _on_startup():
    """Web 服务启动时，若飞书已启用则自动启动 bot。"""
    if get_feishu_config().get("enabled"):
        _start_feishu_bot()


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)

@app.get("/")
async def read_root(request: Request):
    """返回首页模板。"""
    return templates.TemplateResponse(name="index.html", request=request)


@app.get("/api/project_folder_tree")
async def api_project_folder_tree(max_depth: int = Query(48, ge=1, le=64)):
    """返回项目根下仅文件夹的树结构（不含文件名），供工具设置里选择 CMD 允许目录。"""
    try:
        from Tool.run_cmd import scan_project_folder_tree

        return scan_project_folder_tree(max_depth=max_depth)
    except Exception as e:
        logging.getLogger(__name__).exception("project_folder_tree")
        return JSONResponse(status_code=500, content={"success": False, "error": str(e)})


@app.get("/api/config")
async def get_config():
    """返回当前可配置项（含 Web 端覆盖后的值）。"""
    cfg = get_export_config()
    # 前端需要 ALLOWED_CMD_DIRS 为字符串（逗号分隔）便于编辑
    if "ALLOWED_CMD_DIRS" in cfg and isinstance(cfg["ALLOWED_CMD_DIRS"], list):
        cfg["ALLOWED_CMD_DIRS"] = ", ".join(cfg["ALLOWED_CMD_DIRS"])
    return cfg


@app.post("/api/config")
async def update_config(request: Request):
    """保存配置覆盖；请求体为 JSON 对象，键与 Config 中一致。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})
    # ALLOWED_CMD_DIRS 前端可能传逗号分隔字符串，转为 list
    if "ALLOWED_CMD_DIRS" in body and isinstance(body["ALLOWED_CMD_DIRS"], str):
        body["ALLOWED_CMD_DIRS"] = [s.strip() for s in body["ALLOWED_CMD_DIRS"].split(",") if s.strip()]
    current = get_export_config()
    if "ALLOWED_CMD_DIRS" in current and isinstance(current["ALLOWED_CMD_DIRS"], list):
        current["ALLOWED_CMD_DIRS"] = ", ".join(current["ALLOWED_CMD_DIRS"])
    for k, v in body.items():
        if k in current or k == "ALLOWED_CMD_DIRS":
            current[k] = v
    # 转回 list 再保存
    if "ALLOWED_CMD_DIRS" in current and isinstance(current["ALLOWED_CMD_DIRS"], str):
        current["ALLOWED_CMD_DIRS"] = [s.strip() for s in current["ALLOWED_CMD_DIRS"].split(",") if s.strip()]
    save_overrides(current)
    load_overrides()
    return {"status": "success"}


@app.get("/api/api_key_config")
async def get_api_key_config_route():
    """返回 API 配置（main/fast/simple/presets/feishu），api_key 脱敏；needs_config 表示是否未完成配置。"""
    return get_api_key_config(masked=True)


@app.get("/api/feishu_config")
async def get_feishu_config_route():
    """返回飞书配置（独立版块），app_secret 脱敏。"""
    full = get_api_key_config(masked=True)
    return {"feishu": full.get("feishu", {})}


@app.post("/api/feishu_config")
async def post_feishu_config_route(request: Request):
    """保存飞书配置；启用时自动启动 bot，关闭时停止 bot。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})
    enabled = body.get("enabled", False)
    save_feishu_config({
        "enabled": enabled,
        "app_id": body.get("app_id", ""),
        "app_secret": body.get("app_secret", ""),
        "agent_chat_url": body.get("agent_chat_url", ""),
        "history_message_count": body.get("history_message_count"),
    })
    bot_started = False
    bot_stopped = False
    if enabled:
        bot_started = _start_feishu_bot()
    else:
        _stop_feishu_bot()
        bot_stopped = True
    full = get_api_key_config(masked=True)
    return {
        "feishu": full.get("feishu", {}),
        "bot_started": bot_started,
        "bot_stopped": bot_stopped,
    }


@app.get("/api/mascot_settings")
async def api_get_mascot_settings():
    """多角色看板娘配置：activeId + characters[]（含 modelUrl、width、height、behavior）。"""
    return load_mascot_settings()


@app.post("/api/mascot_settings")
async def api_post_mascot_settings(request: Request):
    """保存看板娘多角色配置；校验失败返回 400。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})
    if not save_mascot_settings(body):
        return JSONResponse(status_code=400, content={"error": "配置无效：至少保留一个有效角色，且 modelUrl 必填"})
    return {"status": "success", **load_mascot_settings()}


@app.get("/api/mascot_effective_config")
async def api_mascot_effective_config():
    """当前使用角色的 Live2D 配置（与 static/mascot/config.json 同形），供前端加载模型。"""
    return effective_mascot_config()


async def _read_multipart_folder_files(files: List[UploadFile]) -> List[Tuple[str, bytes]]:
    """读取文件夹上传的多文件，总大小不超过 MAX_ZIP_BYTES。"""
    out: List[Tuple[str, bytes]] = []
    total = 0
    for uf in files:
        name = (uf.filename or "").replace("\\", "/")
        if not name:
            continue
        body = await uf.read()
        total += len(body)
        if total > MAX_ZIP_BYTES:
            raise ValueError("上传总体积过大")
        out.append((name, body))
    if not out:
        raise ValueError("未收到任何文件")
    return out


@app.post("/api/mascot/upload_model")
async def api_mascot_upload_model(
    file: UploadFile = File(...),
    character_id: str = Form(...),
):
    """
    上传 Live2D 模型 ZIP（内含正常文件夹结构），解压到 static/mascot/models/upload_*/ ，
    自动查找 *.model3.json 并写入指定角色的 modelUrl（可选更新画布尺寸）。
    """
    cid = (character_id or "").strip()
    if not cid:
        return JSONResponse(status_code=400, content={"error": "缺少 character_id"})
    st = load_mascot_settings()
    if not any((c.get("id") == cid) for c in (st.get("characters") or [])):
        return JSONResponse(status_code=400, content={"error": "角色不存在"})

    fn = (file.filename or "").lower()
    if not fn.endswith(".zip"):
        return JSONResponse(status_code=400, content={"error": "请上传 .zip 文件"})

    try:
        body = await file.read()
    except Exception as e:
        logger.exception("读取上传文件失败")
        return JSONResponse(status_code=400, content={"error": str(e)})

    if len(body) > MAX_ZIP_BYTES:
        return JSONResponse(status_code=400, content={"error": "文件过大"})

    tmp_path = None
    dest = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp:
            tmp.write(body)
            tmp_path = tmp.name

        extract_name = f"upload_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        dest = os.path.join(MASCOT_STATIC_DIR, "models", extract_name)
        os.makedirs(dest, exist_ok=True)
        safe_extract_zip(tmp_path, dest)
    except ValueError as e:
        if dest and os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": str(e)})
    except Exception as e:
        logger.exception("看板娘 ZIP 解压失败")
        if dest and os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": str(e)})
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    all_paths = find_all_model3_json(dest)
    if not all_paths:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": "未在压缩包内找到 .model3.json"})

    try:
        urls = [static_file_to_url(MASCOT_STATIC_DIR, p) for p in all_paths]
    except ValueError as e:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": str(e)})

    rel_url = urls[0]
    model_path = all_paths[0]
    cw, ch = try_read_canvas_from_model3(model_path)
    if not update_character_model(cid, rel_url, width=cw, height=ch, model_candidates=urls):
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": "保存角色配置失败"})

    return {"status": "success", "modelUrl": rel_url, "character_id": cid, **load_mascot_settings()}


@app.post("/api/mascot/upload_model_folder")
async def api_mascot_upload_model_folder(
    character_id: str = Form(...),
    files: List[UploadFile] = File(...),
):
    """上传本地文件夹（多文件，路径由浏览器 webkitRelativePath 提供），解析 *.model3.json 并写入当前角色。"""
    cid = (character_id or "").strip()
    if not cid:
        return JSONResponse(status_code=400, content={"error": "缺少 character_id"})
    st = load_mascot_settings()
    if not any((c.get("id") == cid) for c in (st.get("characters") or [])):
        return JSONResponse(status_code=400, content={"error": "角色不存在"})

    dest = None
    try:
        items = await _read_multipart_folder_files(files)
        extract_name = f"upload_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        dest = os.path.join(MASCOT_STATIC_DIR, "models", extract_name)
        os.makedirs(dest, exist_ok=True)
        safe_write_folder_files(dest, items)
    except ValueError as e:
        if dest and os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": str(e)})
    except Exception as e:
        logger.exception("看板娘文件夹上传失败")
        if dest and os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": str(e)})

    all_paths = find_all_model3_json(dest)
    if not all_paths:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": "未在文件夹内找到 .model3.json"})

    try:
        urls = [static_file_to_url(MASCOT_STATIC_DIR, p) for p in all_paths]
    except ValueError as e:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": str(e)})

    rel_url = urls[0]
    cw, ch = try_read_canvas_from_model3(all_paths[0])
    if not update_character_model(cid, rel_url, width=cw, height=ch, model_candidates=urls):
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": "保存角色配置失败"})

    return {"status": "success", "modelUrl": rel_url, "character_id": cid, **load_mascot_settings()}


@app.post("/api/mascot/create_character_from_folder")
async def api_create_character_from_folder(
    name: str = Form(...),
    files: List[UploadFile] = File(...),
):
    """新增角色：名称 + 本地模型文件夹上传，解压后写入候选模型列表。"""
    nm = (name or "").strip()
    if not nm:
        return JSONResponse(status_code=400, content={"error": "名称不能为空"})

    dest = None
    try:
        items = await _read_multipart_folder_files(files)
        extract_name = f"upload_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        dest = os.path.join(MASCOT_STATIC_DIR, "models", extract_name)
        os.makedirs(dest, exist_ok=True)
        safe_write_folder_files(dest, items)
    except ValueError as e:
        if dest and os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": str(e)})
    except Exception as e:
        logger.exception("新增角色文件夹上传失败")
        if dest and os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": str(e)})

    all_paths = find_all_model3_json(dest)
    if not all_paths:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": "未在文件夹内找到 .model3.json"})

    try:
        urls = [static_file_to_url(MASCOT_STATIC_DIR, p) for p in all_paths]
    except ValueError as e:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=400, content={"error": str(e)})

    rel_url = urls[0]
    cw, ch = try_read_canvas_from_model3(all_paths[0])
    new_id = append_character_with_model(nm, rel_url, urls, width=cw, height=ch)
    if not new_id:
        shutil.rmtree(dest, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": "保存新角色失败"})

    return {"status": "success", "character_id": new_id, **load_mascot_settings()}


@app.get("/api/skills")
async def api_list_skills():
    """列出磁盘上的全部 Skill 及网页端开关、用户参数、config.jsonl 模板。"""
    from pathlib import Path

    from skill.registry import discover, read_folder_config_jsonl
    from skill.settings_store import load_skill_settings

    entry_tools, skills_map, _ = discover()
    state = load_skill_settings().get("skills", {})
    items = []
    for t in entry_tools:
        sid = (t.get("function") or {}).get("name", "")
        if not sid:
            continue
        conf = skills_map.get(sid) or {}
        folder = Path(conf.get("folder_path", ""))
        tmpl = read_folder_config_jsonl(folder) if folder.is_dir() else {}
        st = state.get(sid, {})
        if not isinstance(st, dict):
            st = {}
        uc = st.get("user_config") if isinstance(st.get("user_config"), dict) else {}
        items.append(
            {
                "id": sid,
                "folder": conf.get("display_name", sid),
                "description": (t.get("function") or {}).get("description", ""),
                "enabled": st.get("enabled", True),
                "config_template": tmpl,
                "user_config": dict(uc or {}),
            }
        )
    return {"skills": items}


@app.post("/api/skills")
async def api_save_skill(request: Request):
    """保存单个 Skill 的启用状态与用户配置（写入 web/data/skill_settings.json）。"""
    from skill.registry import discover
    from skill.settings_store import update_skill_entry

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})
    sid = (body.get("skill_id") or "").strip()
    if not sid:
        return JSONResponse(status_code=400, content={"error": "缺少 skill_id"})
    entry_tools, _, _ = discover()
    valid = {(t.get("function") or {}).get("name") for t in entry_tools}
    if sid not in valid:
        return JSONResponse(status_code=400, content={"error": "未知 Skill"})
    enabled = bool(body.get("enabled", True))
    uc = body.get("user_config")
    if uc is not None and not isinstance(uc, dict):
        return JSONResponse(status_code=400, content={"error": "user_config 须为 JSON 对象"})
    user_config = dict(uc or {})
    update_skill_entry(sid, enabled, user_config)
    return {"status": "success", "skill_id": sid, "enabled": enabled, "user_config": user_config}


MAX_SKILL_PENDING_TOTAL_BYTES = 5 * 1024 * 1024  # 5MB 总上限


def _safe_skill_pending_filename(name: str) -> str:
    base = os.path.basename((name or "").replace("\\", "/"))
    if not base or base in (".", ".."):
        return ""
    if ".." in base or base.startswith("/"):
        return ""
    return base


@app.post("/api/skill_constructor/pending")
async def api_skill_constructor_pending(
    description: str = Form(""),
    files: Optional[List[UploadFile]] = File(None),
):
    """
    Web「Skill」页：保存新建 Skill 需求与附件到 skill/run_skill_constructor/pending/<id>/，
    供用户在对话中让主助手调用 Skill 入口「run_skill_constructor」后，再 function call「submit_skill_build_to_product」；或使用子助手 skill_constructor。
    """
    desc = (description or "").strip()
    upload_list = list(files) if files else []
    if not desc and not upload_list:
        return JSONResponse(
            status_code=400,
            content={"error": "请填写需求说明或上传至少一个附件"},
        )

    req_id = uuid.uuid4().hex[:12]
    rel_dir = os.path.join("skill", "run_skill_constructor", "pending", req_id)
    abs_dir = os.path.join(_PROJECT_ROOT, rel_dir.replace("/", os.sep))
    os.makedirs(abs_dir, exist_ok=True)

    saved_names: List[str] = []
    used_names: Dict[str, int] = {}
    total = 0
    try:
        for uf in upload_list:
            raw_name = _safe_skill_pending_filename(uf.filename or "")
            if not raw_name:
                raw_name = f"upload_{len(saved_names)}.bin"
            stem, ext = os.path.splitext(raw_name)
            if raw_name in used_names:
                used_names[raw_name] += 1
                raw_name = f"{stem}_{used_names[raw_name]}{ext}"
            else:
                used_names[raw_name] = 0
            dest_path = os.path.join(abs_dir, raw_name)
            body = await uf.read()
            total += len(body)
            if total > MAX_SKILL_PENDING_TOTAL_BYTES:
                shutil.rmtree(abs_dir, ignore_errors=True)
                return JSONResponse(
                    status_code=400,
                    content={"error": f"附件总大小超过 {MAX_SKILL_PENDING_TOTAL_BYTES // (1024*1024)}MB"},
                )
            with open(dest_path, "wb") as f:
                f.write(body)
            saved_names.append(raw_name)
    except Exception as e:
        logger.exception("skill_constructor pending 保存失败")
        shutil.rmtree(abs_dir, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": str(e)})

    rel_posix = rel_dir.replace("\\", "/")
    lines = [
        "# Skill 构建需求（来自网页设置）",
        "",
        "## 用户说明",
        "",
        desc if desc else "（未填写文字说明，见下方附件）",
        "",
    ]
    if saved_names:
        lines.append("## 附件列表")
        lines.append("")
        for n in saved_names:
            lines.append(f"- `{n}`")
        lines.append("")
    req_md = os.path.join(abs_dir, "requirement.md")
    try:
        with open(req_md, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except OSError as e:
        shutil.rmtree(abs_dir, ignore_errors=True)
        return JSONResponse(status_code=500, content={"error": str(e)})

    chat_message = (
        "请帮我新建（或扩展）一个 Skill 插件。需求说明与附件已放在项目目录下（相对项目根）："
        f"{rel_posix} 。\n请先阅读该目录中的 requirement.md 与附件，然后调用 Skill 入口 **run_skill_constructor**，再使用 **submit_skill_build_to_product**（或子助手 skill_constructor 的同名工具），"
        "将本目录填入 requirement_paths 完成构建；"
        "调用时请把该路径作为 requirement_paths 传入。"
    )

    return {
        "status": "success",
        "request_id": req_id,
        "relative_dir": rel_posix,
        "chat_message": chat_message,
    }


@app.post("/api/fetch_models")
async def fetch_models_endpoint(request: Request):
    """根据 base_url 和 api_key 调用 OpenAI 兼容的 /models 端点，返回可用模型列表。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})
    base_url = (body.get("base_url") or "").strip()
    api_key = (body.get("api_key") or "").strip()
    if not api_key:
        return JSONResponse(status_code=400, content={"error": "API Key 不能为空"})

    # 如果 api_key 是占位符（脱敏值），尝试从当前配置中获取真实 key
    from Config.api_key_config import _is_placeholder_key, _load_raw
    if _is_placeholder_key(api_key):
        block_name = (body.get("block") or "main").strip()
        raw = _load_raw()
        real_key = (raw.get(block_name, {}).get("api_key") or "").strip()
        if real_key:
            api_key = real_key
        else:
            return JSONResponse(status_code=400, content={"error": "API Key 未配置，请先填写"})

    import httpx as _httpx
    try:
        # 构建 models 端点 URL
        if base_url:
            models_url = base_url.rstrip("/")
            # 如果 base_url 以 /v1 结尾，追加 /models；否则尝试 /v1/models
            if models_url.endswith("/v1"):
                models_url += "/models"
            elif "/v1" in models_url:
                # 如 https://api.example.com/v1/chat -> 取到 /v1 部分
                idx = models_url.rfind("/v1")
                models_url = models_url[:idx + 3] + "/models"
            else:
                models_url += "/v1/models"
        else:
            models_url = "https://api.openai.com/v1/models"

        async with _httpx.AsyncClient(timeout=_httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0)) as client:
            resp = await client.get(
                models_url,
                headers={"Authorization": f"Bearer {api_key}"},
            )
        if resp.status_code != 200:
            return JSONResponse(status_code=resp.status_code, content={
                "error": f"获取模型列表失败 (HTTP {resp.status_code})",
                "detail": resp.text[:500]
            })
        data = resp.json()
        models = []
        if isinstance(data, dict) and "data" in data:
            for m in data["data"]:
                if isinstance(m, dict) and m.get("id"):
                    models.append({
                        "id": m["id"],
                        "owned_by": m.get("owned_by", ""),
                        "created": m.get("created", 0),
                    })
        # 按 id 排序
        models.sort(key=lambda x: x["id"])
        return {"models": models, "total": len(models)}
    except _httpx.ConnectError:
        return JSONResponse(status_code=502, content={"error": "无法连接到 API 服务器，请检查 Base URL 是否正确"})
    except _httpx.TimeoutException:
        return JSONResponse(status_code=504, content={"error": "连接 API 服务器超时"})
    except Exception as e:
        logger.exception("fetch_models 失败: %s", e)
        return JSONResponse(status_code=500, content={"error": f"获取模型列表失败: {str(e)}"})


@app.post("/api/api_key_config")
async def post_api_key_config(request: Request):
    """保存 API 配置；main/fast/simple 的 model 必填；可选 add_preset_from_main 用于将当前 main 另存为预设。"""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Invalid JSON"})
    add_preset = body.pop("add_preset_from_main", None)
    if isinstance(add_preset, dict) and add_preset.get("name") is not None:
        name = (add_preset.get("name") or "").strip()
        if not name:
            return JSONResponse(status_code=400, content={"error": "预设名称不能为空"})
        body["presets"] = add_preset_from_request(
            name,
            body.get("main") or {},
            body.get("fast") or {},
            body.get("simple") or {},
        )
    for block_name in ("main", "fast", "simple"):
        block = body.get(block_name) or {}
        model = (block.get("model") or "").strip()
        if not model:
            return JSONResponse(
                status_code=400,
                content={"error": f"{block_name} 的 model 不能为空"},
            )
    save_api_key_config(body)
    # 直接返回最新配置，前端用此数据更新表单，避免再请求 GET，消除延迟
    out = get_api_key_config(masked=True)
    out["status"] = "success"
    return out


@app.get("/api/token_runs")
async def api_token_runs(
    session_id: str = Query("", description="对话会话 ID（网页或飞书），与历史会话一致"),
    limit: int = Query(50, ge=1, le=200),
):
    """当前对话会话下若干轮次的 Token 用量摘要（不含逐步明细）；持久化在 token_consume/data/。"""
    sid = (session_id or "").strip()
    if not sid:
        return {"runs": []}
    return {"runs": token_tracker.get_web_runs_summaries(sid, limit)}


@app.get("/api/token_runs/{run_id}")
async def api_token_run_detail(run_id: str):
    """单次轮次的完整 Token 明细（每步 caller / 模型 / 类型 / 分项 tokens）。"""
    detail = token_tracker.get_web_run(run_id)
    if not detail:
        return JSONResponse(status_code=404, content={"error": "not found"})
    return detail


@app.get("/api/profile")
async def get_profile():
    return load_profile()

@app.post("/api/profile")
async def update_profile(profile: ProfileModel):
    data = profile.dict()
    current = load_profile()
    for key in data:
        current[key] = data[key]
    if save_profile(current):
        return {"status": "success"}
    return JSONResponse(status_code=500, content={"status": "error"})


@app.post("/api/avatar/upload")
async def upload_avatar(file: UploadFile = File(...), avatar_type: str = Form("user")):
    """上传用户或助手头像，保存到 avatars 文件夹并更新 profile。avatar_type 为 user 或 assistant。"""
    if avatar_type not in ("user", "assistant"):
        return JSONResponse(status_code=400, content={"error": "avatar_type 必须为 user 或 assistant"})
    try:
        os.makedirs(AVATARS_DIR, exist_ok=True)
        ext = os.path.splitext(file.filename or "img")[1] or ".jpg"
        if ext.lower() not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            ext = ".jpg"
        filename = f"{avatar_type}_avatar{ext}"
        file_path = os.path.join(AVATARS_DIR, filename)
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        rel_url = f"/static/avatars/{filename}"
        profile = load_profile()
        profile["user_avatar" if avatar_type == "user" else "assistant_avatar"] = rel_url
        save_profile(profile)
        return {"url": rel_url, "status": "success"}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

@app.get("/api/sessions")
async def get_sessions():
    # 按 updated_at 降序返回会话列表；source 供侧栏分为网页 / 飞书两组；
    # token_total / token_run_count 来自 token_consume 按会话持久化，飞书与网页共用同一套。
    session_list = []
    for sid, data in sessions.items():
        src = data.get("source")
        if not src:
            src = "feishu" if _is_feishu_session_id(str(sid)) else "web"
        try:
            tok = get_session_token_stats(str(sid))
        except Exception:
            logger.exception("get_session_token_stats")
            tok = {"total_tokens": 0, "run_count": 0}
        session_list.append({
            "id": sid,
            "title": data.get("title", "New Chat"),
            "updated_at": data.get("updated_at", 0),
            "source": src,
            "token_total": int(tok.get("total_tokens") or 0),
            "token_run_count": int(tok.get("run_count") or 0),
        })
    return sorted(session_list, key=lambda x: x["updated_at"], reverse=True)

@app.get("/api/sessions/{session_id}")
async def get_session_history(session_id: str):
    if session_id in sessions:
        return sessions[session_id]
    return JSONResponse(status_code=404, content={"error": "Session not found"})


class LastMessageExtras(BaseModel):
    """最新一轮对话的思考过程与推荐问题，仅保存在最后一条助手消息上"""
    thinking: List[Dict[str, Any]] = []
    recommended_questions: List[str] = []


@app.post("/api/sessions/{session_id}/last-message-extras")
async def save_last_message_extras(session_id: str, body: LastMessageExtras):
    """将当前会话最后一条助手消息的思考过程与推荐问题写入会话，便于刷新/切换对话后保留展示"""
    if session_id not in sessions:
        return JSONResponse(status_code=404, content={"error": "Session not found"})
    msgs = sessions[session_id]["messages"]
    if not msgs or msgs[-1].get("role") != "assistant":
        return JSONResponse(status_code=400, content={"error": "Last message is not assistant"})
    msgs[-1]["thinking"] = body.thinking or []
    msgs[-1]["recommended_questions"] = body.recommended_questions or []
    save_sessions()
    return {"status": "success"}

@app.delete("/api/sessions")
async def clear_all_sessions():
    """清空全部历史对话。"""
    global sessions
    for sid in list(sessions.keys()):
        delete_topic_store(sid)
        if _is_feishu_session_id(str(sid)):
            delete_feishu_thread_for_web_session_id(str(sid))
    sessions = {}
    save_sessions()
    try:
        token_tracker.clear_all_chat_session_runs()
    except Exception:
        logger.exception("clear_all_chat_session_runs")
    return {"status": "success"}

@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    if session_id in sessions:
        del sessions[session_id]
        delete_topic_store(session_id)
        if _is_feishu_session_id(session_id):
            delete_feishu_thread_for_web_session_id(session_id)
        save_sessions()
        try:
            token_tracker.delete_chat_session_runs(session_id)
        except Exception:
            logger.exception("delete_chat_session_runs")
        return {"status": "success"}
    return JSONResponse(status_code=404, content={"error": "Session not found"})

@app.post("/api/chat")
async def chat_stream_endpoint(req: ChatRequest):
    """流式聊天：后台线程跑主 Agent，通过 SSE 推送意图/技能/工具等事件及最终回复。"""
    is_feishu = _is_feishu_session_id(req.session_id or "")
    # 飞书：run_master_agent 仅用请求体 history（飞书本地 thread 检索），不以 sessions 合并
    agent_history: List[Dict[str, Any]] = list(req.history or [])
    web_topic_id: Optional[str] = None
    is_plan_resume = False

    plan_pending_ask = None
    if req.session_id and req.plan_user_reply is not None:
        if req.session_id in sessions:
            plan_pending_ask = sessions[req.session_id].pop("plan_pending_ask", None)
            if plan_pending_ask is not None:
                is_plan_resume = True
                save_sessions()

    sid = (req.session_id or "").strip()
    if not is_feishu and sid:
        if is_plan_resume and plan_pending_ask:
            web_topic_id = (
                plan_pending_ask.get("web_topic_id")
                or (sessions.get(sid) or {}).get("current_topic_id")
                or "1"
            )
            agent_history = topic_openai_history(sid, web_topic_id)
        elif not is_plan_resume:
            web_topic_id, _ = resolve_web_session_topic_id(req.message, sid)
            agent_history = topic_openai_history(sid, web_topic_id)

    if is_feishu:
        logger.debug("飞书 /api/chat：使用请求体 history 条数=%s（非 sessions 合并）", len(agent_history))
    elif sid:
        logger.debug(
            "Web /api/chat：话题 topic_id=%s，注入 Master 的 history 条数=%s",
            web_topic_id,
            len(agent_history),
        )

    event_queue = queue.Queue()
    if req.session_id and plan_pending_ask is None:
        update_session(req.session_id, req.message, "user")

    if not is_feishu and sid and web_topic_id is not None and sid in sessions:
        sessions[sid]["current_topic_id"] = web_topic_id
        save_sessions()

    def on_event(event_type, *args):
        """将主 Agent 回调事件放入队列，供 SSE 流发送。"""
        if event_type == "recommended_questions":
            logger.debug("收到 recommended_questions 事件, args 长度=%s", len(args))
        clean_args = []
        for a in args:
            try:
                # 基础类型直接通过
                if isinstance(a, (str, int, float, bool, type(None))):
                    clean_args.append(a)
                elif isinstance(a, (dict, list)):
                    # 检查是否可 JSON 序列化
                    json.dumps(a)
                    clean_args.append(a)
                else:
                    clean_args.append(str(a))
            except:
                clean_args.append(str(a))
        
        if (
            event_type == "plan_ask_user"
            and web_topic_id is not None
            and len(clean_args) >= 2
            and isinstance(clean_args[1], dict)
        ):
            clean_args[1]["web_topic_id"] = web_topic_id
        event_queue.put({"type": event_type, "args": clean_args})
        if event_type == "plan_ask_user" and req.session_id and len(clean_args) >= 2:
            if req.session_id not in sessions:
                sessions[req.session_id] = {
                    "id": req.session_id,
                    "title": "",
                    "messages": [],
                    "created_at": 0,
                    "updated_at": 0,
                    "source": "feishu" if is_feishu else "web",
                }
            sessions[req.session_id]["plan_pending_ask"] = clean_args[1]
            sessions[req.session_id]["updated_at"] = int(time.time())
            save_sessions()
        if event_type == "recommended_questions":
            n_rec = len(clean_args[0]) if clean_args and isinstance(clean_args[0], list) else 0
            logger.info("SSE 推送推荐问题, 数量=%s", n_rec)

    def on_plan_state_update(plan_dict):
        """Plan 模式每步结束后将计划状态写入 session，便于长任务断点续跑或前端展示。"""
        if req.session_id and plan_dict:
            if req.session_id not in sessions:
                return
            sessions[req.session_id]["plan_state"] = plan_dict
            sessions[req.session_id]["updated_at"] = int(time.time())
            save_sessions()

    def run_agent_thread():
        ws = (req.session_id or "").strip() or "sess"
        token_run_id = f"{ws[:48]}_{uuid.uuid4().hex[:10]}"
        token_tracker.start_session(token_run_id)
        user_preview = (req.message or "")[:200]
        try:
            response_text = run_master_agent(
                user_input=req.message,
                history=agent_history,
                max_iterations=10,
                on_event=on_event,
                on_plan_state_update=on_plan_state_update,
                use_plan_mode=req.use_plan_mode,
                mode=req.mode,
                plan_user_reply=req.plan_user_reply if plan_pending_ask else None,
                plan_pending_ask=plan_pending_ask,
            )

            rsid = (req.session_id or "").strip()
            if not is_feishu and rsid and web_topic_id is not None:
                if is_plan_resume:
                    if (response_text or "").strip():
                        append_assistant_for_topic(rsid, web_topic_id, response_text)
                else:
                    append_user_for_topic(rsid, web_topic_id, req.message)
                    if (response_text or "").strip():
                        append_assistant_for_topic(rsid, web_topic_id, response_text)

            # 将会话更新为助手回复内容（续传时也更新为最终回复或占位提示）
            if req.session_id:
                update_session(req.session_id, response_text, "assistant")
            event_queue.put({"type": "final_response", "content": response_text})
            try:
                write_to_knowledge_base(req.message, response_text)
            except:
                pass
        except Exception as e:
            logger.exception("主 Agent 执行异常: %s", e)
            event_queue.put({"type": "error", "content": str(e)})
        finally:
            try:
                token_tracker.finalize_web_run(
                    token_run_id,
                    web_session_id=(req.session_id or ""),
                    mode=(req.mode or "pro"),
                    user_preview=user_preview,
                )
            except Exception:
                logger.exception("finalize_web_run")
            token_tracker.end_session(print_summary=False)
            event_queue.put(None)
    t = threading.Thread(target=run_agent_thread)
    t.start()

    def event_generator():
        """从队列取事件，按 SSE 格式推送给前端。"""
        while True:
            event = event_queue.get()
            if event is None:
                break
            if event.get("type") == "recommended_questions":
                n = len(event.get("args", [[]])[0]) if event.get("args") else 0
                logger.debug("SSE 推送推荐问题给前端, 数量=%s", n)
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")

DOC_EXTENSIONS = {".txt", ".csv", ".docx", ".md", ".json"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"}

@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...)):
    """上传文件：写入 web/static/temp_*。返回 download_file_path 为相对项目根的完整路径，供 /api/download?file_path= 使用。"""
    try:
        timestamp = int(time.time())
        safe_name = "".join([c for c in file.filename if c.isalnum() or c in "._-"])
        filename = f"{timestamp}_{safe_name}"
        ext = os.path.splitext(safe_name)[1].lower()

        if ext in DOC_EXTENSIONS:
            sub_dir = "temp_docs"
        else:
            sub_dir = "temp_images"

        temp_dir = os.path.join(STATIC_DIR, sub_dir)
        os.makedirs(temp_dir, exist_ok=True)
        file_path = os.path.join(temp_dir, filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        rel_path = f"/static/{sub_dir}/{filename}"
        abs_path = os.path.abspath(file_path)
        proj_root = os.path.normpath(_PROJECT_ROOT)
        download_file_path = os.path.relpath(abs_path, proj_root).replace("\\", "/")
        file_type = "document" if ext in DOC_EXTENSIONS else "image"
        return {
            "url": rel_path,
            "abs_path": abs_path,
            "download_file_path": download_file_path,
            "file_type": file_type,
            "filename": file.filename,
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

PROJECT_ROOT = os.path.normpath(os.path.dirname(BASE_DIR))


def _resolve_download_path(file_path: str):
    """委托 skill.function.file_url.resolve_project_file_abs，与飞书附件解析一致。"""
    return resolve_project_file_abs(file_path, PROJECT_ROOT)


@app.get("/api/normalize_file_url")
async def api_normalize_file_url(url: str = Query("")):
    """与 skill.function.file_url.normalize_file_url 一致；非脚本端可据此得到统一 URL。"""
    return JSONResponse({"url": normalize_file_url(url or "")})


@app.get("/api/download")
@app.get("/download")
async def download_file(file_path: str):
    """下载文件。file_path 为相对项目根的路径（或项目根下的绝对路径），须真实存在。/download 为 /api/download 别名（兼容模型误写）。"""
    if not file_path or not file_path.strip():
        return JSONResponse(status_code=400, content={"error": "file_path 为空"})
    abs_path = _resolve_download_path(file_path)
    if not abs_path:
        return JSONResponse(status_code=404, content={"error": "文件不存在或路径无效"})
    filename = os.path.basename(abs_path)
    disposition = f"attachment; filename*=UTF-8''{quote(filename, safe='')}" if any(ord(c) > 127 for c in filename) else f'attachment; filename="{filename}"'
    return FileResponse(abs_path, media_type="application/octet-stream", headers={"Content-Disposition": disposition})


@app.get("/skill/{file_path:path}")
async def download_skill_path_alias(file_path: str):
    """
    兼容模型输出的路径型链接：/skill/run_skill_constructor/runs/<id>/report.md
    等价于 file_path=skill/run_skill_constructor/runs/<id>/report.md 的下载接口。
    """
    fp = (file_path or "").strip().replace("\\", "/")
    if not fp or ".." in fp.split("/"):
        return JSONResponse(status_code=400, content={"error": "路径无效"})
    rel = f"skill/{fp.lstrip('/')}"
    abs_path = _resolve_download_path(rel)
    if not abs_path:
        return JSONResponse(status_code=404, content={"error": "文件不存在或路径无效"})
    filename = os.path.basename(abs_path)
    disposition = f"attachment; filename*=UTF-8''{quote(filename, safe='')}" if any(ord(c) > 127 for c in filename) else f'attachment; filename="{filename}"'
    return FileResponse(abs_path, media_type="application/octet-stream", headers={"Content-Disposition": disposition})


@app.post("/api/transcribe")
async def transcribe_endpoint(file: UploadFile = File(...)):
    try:
        # 保存上传的文件到临时目录
        temp_dir = "temp_audio"
        os.makedirs(temp_dir, exist_ok=True)
        timestamp = int(time.time())
        safe_name = "".join([c for c in (file.filename or "audio") if c.isalnum() or c in "._-"])
        filename = f"{timestamp}_{safe_name}"
        file_path = os.path.join(temp_dir, filename)
        content = await file.read()
        with open(file_path, "wb") as buffer:
            buffer.write(content)
        text = transcribe_audio(file_path)
        try:
            os.remove(file_path)
        except:
            pass
            
        return {"text": text}
    except Exception as e:
        logger.exception("语音转写失败: %s", e)
        return JSONResponse(status_code=500, content={"error": str(e)})

if __name__ == "__main__":
    logger.info("Web 服务启动: http://localhost:8000")
    _web_main = os.path.dirname(os.path.abspath(__file__))
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True, app_dir=_web_main)
