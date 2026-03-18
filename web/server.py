# =============================================================================
# Web 服务：FastAPI 提供聊天流式接口、会话与个人信息管理、图片上传与语音转录
# =============================================================================

import sys
import os
import logging
import uvicorn
from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse, StreamingResponse, Response, FileResponse
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import shutil
import time
import json
import threading
import queue
from urllib.parse import unquote, quote

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from Run import run_master_agent, write_to_knowledge_base
from profile.profile_manager import load_profile, save_profile
from Tool.audio_utils import transcribe_audio
from Config.config import get_export_config, save_overrides, load_overrides
from Config.api_key_config import get_api_key_config, save_api_key_config, add_preset_from_request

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
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
AVATARS_DIR = os.path.join(STATIC_DIR, "avatars")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

SESSIONS_FILE = os.path.join(BASE_DIR, "sessions.json")
sessions = {}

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
        sessions[session_id] = {
            "id": session_id,
            "title": title,
            "created_at": timestamp,
            "updated_at": timestamp,
            "messages": []
        }
    
    sessions[session_id]["updated_at"] = timestamp
    sessions[session_id]["messages"].append({
        "role": role,
        "content": content,
        "timestamp": timestamp
    })
    save_sessions()


load_sessions()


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

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)

@app.get("/")
async def read_root(request: Request):
    """返回首页模板。"""
    return templates.TemplateResponse("index.html", {"request": request})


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
    """返回 API 配置（main/fast/simple/presets），api_key 脱敏；needs_config 表示是否未完成配置。"""
    return get_api_key_config(masked=True)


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
    # 按 updated_at 降序返回会话列表
    session_list = []
    for sid, data in sessions.items():
        session_list.append({
            "id": sid,
            "title": data.get("title", "New Chat"),
            "updated_at": data.get("updated_at", 0)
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
    sessions = {}
    save_sessions()
    return {"status": "success"}

@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    if session_id in sessions:
        del sessions[session_id]
        save_sessions()
        return {"status": "success"}
    return JSONResponse(status_code=404, content={"error": "Session not found"})

@app.post("/api/chat")
async def chat_stream_endpoint(req: ChatRequest):
    """流式聊天：后台线程跑主 Agent，通过 SSE 推送意图/技能/工具等事件及最终回复。"""
    event_queue = queue.Queue()
    plan_pending_ask = None
    if req.session_id and req.plan_user_reply is not None:
        if req.session_id in sessions:
            plan_pending_ask = sessions[req.session_id].pop("plan_pending_ask", None)
            if plan_pending_ask is not None:
                save_sessions()
    if req.session_id and plan_pending_ask is None:
        update_session(req.session_id, req.message, "user")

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
        
        event_queue.put({"type": event_type, "args": clean_args})
        if event_type == "plan_ask_user" and req.session_id and len(clean_args) >= 2:
            if req.session_id not in sessions:
                sessions[req.session_id] = {"id": req.session_id, "title": "", "messages": [], "created_at": 0, "updated_at": 0}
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
        try:
            response_text = run_master_agent(
                user_input=req.message,
                history=req.history,
                max_iterations=10,
                on_event=on_event,
                on_plan_state_update=on_plan_state_update,
                use_plan_mode=req.use_plan_mode,
                mode=req.mode,
                plan_user_reply=req.plan_user_reply if plan_pending_ask else None,
                plan_pending_ask=plan_pending_ask,
            )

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
    """上传文件：图片存入 temp_images/，文档存入 temp_docs/，其余存入 temp_images/。"""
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
        file_type = "document" if ext in DOC_EXTENSIONS else "image"
        return {"url": rel_path, "abs_path": abs_path, "file_type": file_type, "filename": file.filename}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})

# 文件操作根目录：server 跑在哪个目录，就以该目录为根，所有下载/文件只能在此目录下
APP_ROOT = BASE_DIR

@app.get("/api/download")
async def download_file(file_path: str):
    """下载文件。file_path 为相对 APP_ROOT（即 web/）的路径或仅文件名，仅允许在 web/ 下。"""
    if not file_path or not file_path.strip():
        return JSONResponse(status_code=400, content={"error": "file_path 为空"})
    file_path = unquote(file_path.strip()).replace("\\", "/").lstrip("/")
    if ".." in file_path:
        return JSONResponse(status_code=403, content={"error": "禁止访问根目录外"})
    root = os.path.normpath(APP_ROOT)
    if "/" in file_path:
        abs_path = os.path.normpath(os.path.join(root, file_path))
    else:
        abs_path = None
        for sub in ("static/temp_docs", "static/temp_images"):
            p = os.path.normpath(os.path.join(root, sub, file_path))
            if os.path.isfile(p) and p.startswith(root):
                abs_path = p
                break
        if abs_path is None:
            abs_path = os.path.normpath(os.path.join(root, "static/temp_docs", file_path))
    if not abs_path.startswith(root) or not os.path.isfile(abs_path):
        return JSONResponse(status_code=404, content={"error": "文件不存在"})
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
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True, app_dir="web")
