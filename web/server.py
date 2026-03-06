# =============================================================================
# Web 服务：FastAPI 提供聊天流式接口、会话与个人信息管理、图片上传与语音转录
# =============================================================================

import sys
import os
import uvicorn
from fastapi import FastAPI, Request, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import JSONResponse, StreamingResponse, Response, FileResponse
from pydantic import BaseModel
from typing import List, Dict, Any
import shutil
import time
import json
import threading
import queue

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from Run import run_master_agent, write_to_knowledge_base
from profile.profile_manager import load_profile, save_profile
from Tool.audio_utils import transcribe_audio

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
            print(f"Error loading sessions: {e}")
            sessions = {}

def save_sessions():
    """将会话字典写回 sessions.json。"""
    try:
        with open(SESSIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(sessions, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving sessions: {e}")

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
    # Return list sorted by updated_at desc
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
    if req.session_id:
        update_session(req.session_id, req.message, "user")
    
    def on_event(event_type, *args):
        """将主 Agent 回调事件放入队列，供 SSE 流发送。"""
        if event_type == "recommended_questions":
            print(f"[问题推荐-Server] 收到 recommended_questions 事件, args 长度={len(args)}, 内容={args}")
        clean_args = []
        for a in args:
            try:
                # Basic types pass through
                if isinstance(a, (str, int, float, bool, type(None))):
                    clean_args.append(a)
                elif isinstance(a, (dict, list)):
                    # Check if json serializable
                    json.dumps(a)
                    clean_args.append(a)
                else:
                    clean_args.append(str(a))
            except:
                clean_args.append(str(a))
        
        event_queue.put({"type": event_type, "args": clean_args})
        if event_type == "recommended_questions":
            print(f"[问题推荐-Server] 已放入 SSE 队列: type=recommended_questions, 推荐数量={len(clean_args[0]) if clean_args and isinstance(clean_args[0], list) else 0}")

    def run_agent_thread():
        try:
            response_text = run_master_agent(
                user_input=req.message,
                history=req.history,
                max_iterations=10,
                on_event=on_event
            )
            
            # Update session with assistant response
            if req.session_id:
                update_session(req.session_id, response_text, "assistant")
            event_queue.put({"type": "final_response", "content": response_text})
            try:
                write_to_knowledge_base(req.message, response_text)
            except:
                pass
        except Exception as e:
            import traceback
            traceback.print_exc()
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
                print(f"[问题推荐-Server] SSE 正在推送 recommended_questions 给前端, 推荐数量={n}")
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

PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, ".."))

@app.get("/api/download")
async def download_file(file_path: str):
    """下载指定路径的文件，仅允许项目目录下的文件以防止路径遍历。"""
    abs_path = os.path.abspath(file_path)
    if not abs_path.startswith(PROJECT_ROOT):
        return JSONResponse(status_code=403, content={"error": "禁止访问项目目录外的文件"})
    if not os.path.isfile(abs_path):
        return JSONResponse(status_code=404, content={"error": "文件不存在"})
    filename = os.path.basename(abs_path)
    return FileResponse(abs_path, filename=filename, media_type="application/octet-stream")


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
        print(f"Error: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})

if __name__ == "__main__":
    print("Starting server at http://localhost:8000")
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True, app_dir="web")
