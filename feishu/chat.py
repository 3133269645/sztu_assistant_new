# =============================================================================
# 飞书 (Lark) 长连接：接收消息 → 统一发给 Agent → 回复发回飞书 + 对话信息管理
# 使用 asyncio 处理每条消息，避免阻塞事件回调；Agent 调用用异步 HTTP。
# =============================================================================

import asyncio
import json
import os
import sys
import threading
import time
from datetime import datetime

import httpx
import lark_oapi as lark
from lark_oapi.api.im.v1 import *
# 获取消息资源（图片/文件）需使用 GetMessageResourceRequest，若未从 * 导出可改为：
# from lark_oapi.api.im.v1.message_resource import GetMessageResourceRequest

# 保证从项目根目录可导入
_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _root not in sys.path:
    sys.path.insert(0, _root)

# 与 Run.py 一致：先根日志再命名 logger，且须在导入 reply_assets 之前完成（reply_assets 使用同名 logger）
from Logs.logs import LOG_DIR, init_app_logging, setup_logging

init_app_logging()
logger = setup_logging("feishu")

from Config.api_key_config import get_feishu_config
from feishu.chat_manager import (
    get_downloads_dir,
    append_group_message,
    append_private_message,
    append_downloaded_file,
    append_assistant_sent_file,
    add_response_attachments_to_message,
    get_recent_history,
    get_recent_files,
    load_messages_store,
    save_messages_store,
)
from feishu.conversation_router import resolve_feishu_thread_id
from feishu.reply_assets import (
    build_feishu_attachment_plan,
    feishu_reply_text_after_uploads,
    is_feishu_chat_image_path,
    log_attachment_plan_summary,
    upload_im_file,
    upload_im_image,
)

# 下载文件统一目录（对话信息管理 1）
_DOWNLOAD_DIR = get_downloads_dir()

# 发给 Agent 的 history：最近对话条数由配置 history_message_count 控制（默认 3）；最近附件条数见下。
# message 仅传用户当前文字；对话与附件路径均并入 history，与网页端「当前问题 / 历史」分工一致。
RECENT_FILES_COUNT = 3


def _recent_messages_count() -> int:
    """从 api_key.json 飞书配置读取；与 Web 设置「历史对话消息数量」一致。"""
    return int(get_feishu_config().get("history_message_count") or 3)

# 已处理过的 event_id，实现事件去重；超过上限时清空，避免无限增长
_MAX_PROCESSED_IDS = 5000
_processed_event_ids: set = set()

# 异步事件循环（在独立线程中运行），供收到消息时投递任务
_async_loop: asyncio.AbstractEventLoop | None = None


def _get_agent_chat_url() -> str:
    cfg = get_feishu_config()
    url = (cfg.get("agent_chat_url") or "").strip()
    return url or "http://127.0.0.1:8000/api/chat"


# 飞书侧单次 Agent 流式调用：读超时放宽到 500s；连接/写入保持合理上限。
_AGENT_CHAT_TIMEOUT = httpx.Timeout(connect=30.0, read=500.0, write=120.0, pool=30.0)


async def call_agent_async(user_message: str, history: list, session_id: str) -> str:
    """异步调用 Agent：message 为本轮用户问题；history 仅为飞书本地 thread 检索 + 附件上下文。
    Web 端 sessions.json 不参与拼接；服务端对 feishu_* session 仅以本 history 调用 run_master_agent。"""
    url = _get_agent_chat_url()
    try:
        async with httpx.AsyncClient(timeout=_AGENT_CHAT_TIMEOUT) as client:
            async with client.stream(
                "POST",
                url,
                json={
                    "message": user_message,
                    "history": history,
                    "session_id": session_id,
                    "use_plan_mode": False,
                    "mode": "pro",
                },
            ) as resp:
                try:
                    resp.raise_for_status()
                except httpx.HTTPStatusError as e:
                    body = ""
                    try:
                        body = (e.response.text or "")[:500]
                    except Exception:
                        pass
                    return (
                        f"Agent 服务错误（{e.response.status_code}）"
                        + (f"：{body}" if body else "")
                    )
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    try:
                        obj = json.loads(line[6:])
                        if obj.get("type") == "final_response":
                            return (obj.get("content") or "").strip() or "（无回复内容）"
                        if obj.get("type") == "error":
                            return "处理出错：" + obj.get("content", "未知错误")
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        continue
        return "暂时无法获取回复，请稍后再试。"
    except httpx.TimeoutException:
        return "请求超时，请稍后再试。"
    except httpx.RequestError as e:
        return f"无法连接 Agent 服务（{e}）。"


def _send_reply(data: P2ImMessageReceiveV1, content: str, client: "lark.Client") -> None:
    """根据会话类型（单聊/群聊）将 Agent 回复发回飞书。"""
    msg = data.event.message
    reply_content = json.dumps({"text": content}, ensure_ascii=False)
    if msg.chat_type == "p2p":
        request = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(msg.chat_id)
                .msg_type("text")
                .content(reply_content)
                .build()
            )
            .build()
        )
        response = client.im.v1.message.create(request)
    else:
        request = (
            ReplyMessageRequest.builder()
            .message_id(msg.message_id)
            .request_body(
                ReplyMessageRequestBody.builder()
                .content(reply_content)
                .msg_type("text")
                .build()
            )
            .build()
        )
        response = client.im.v1.message.reply(request)
    if not response.success():
        logger.error(
            "send reply failed, code: %s, msg: %s, log_id: %s, chat_type=%s",
            response.code,
            response.msg,
            response.get_log_id(),
            getattr(msg, "chat_type", ""),
        )
    else:
        logger.info(
            "send reply ok chat_type=%s text_len=%s",
            getattr(msg, "chat_type", ""),
            len(content or ""),
        )


def _send_file_message(data: P2ImMessageReceiveV1, file_key: str, client: "lark.Client") -> bool:
    """发送一条 file 类型消息（content 为 file_key JSON）。成功返回 True。"""
    msg = data.event.message
    reply_content = json.dumps({"file_key": file_key}, ensure_ascii=False)
    if msg.chat_type == "p2p":
        request = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(msg.chat_id)
                .msg_type("file")
                .content(reply_content)
                .build()
            )
            .build()
        )
        response = client.im.v1.message.create(request)
    else:
        request = (
            ReplyMessageRequest.builder()
            .message_id(msg.message_id)
            .request_body(
                ReplyMessageRequestBody.builder()
                .content(reply_content)
                .msg_type("file")
                .build()
            )
            .build()
        )
        response = client.im.v1.message.reply(request)
    if not response.success():
        logger.error(
            "send file message failed code=%s msg=%s log_id=%s",
            response.code,
            response.msg,
            response.get_log_id(),
        )
        return False
    logger.info("send file message ok file_key_prefix=%s…", (file_key or "")[:24])
    return True


def _send_image_message(data: P2ImMessageReceiveV1, image_key: str, client: "lark.Client") -> bool:
    """发送 image 类型消息（content 为 image_key JSON）。成功返回 True。"""
    msg = data.event.message
    reply_content = json.dumps({"image_key": image_key}, ensure_ascii=False)
    if msg.chat_type == "p2p":
        request = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(msg.chat_id)
                .msg_type("image")
                .content(reply_content)
                .build()
            )
            .build()
        )
        response = client.im.v1.message.create(request)
    else:
        request = (
            ReplyMessageRequest.builder()
            .message_id(msg.message_id)
            .request_body(
                ReplyMessageRequestBody.builder()
                .content(reply_content)
                .msg_type("image")
                .build()
            )
            .build()
        )
        response = client.im.v1.message.reply(request)
    if not response.success():
        logger.error(
            "send image message failed code=%s msg=%s log_id=%s",
            response.code,
            response.msg,
            response.get_log_id(),
        )
        return False
    logger.info("send image message ok image_key_prefix=%s…", (image_key or "")[:24])
    return True


def _post_agent_reply_to_feishu_impl(
    data: P2ImMessageReceiveV1,
    client: "lark.Client",
    raw_reply: str,
    thread_id: str,
) -> None:
    """解析回复中的本地下载链接 → 上传飞书 → 清洗正文 → 先发 text 再发 image/file 消息；成功上传写入会话 JSON。"""
    cfg = get_feishu_config()
    app_id = (cfg.get("app_id") or "").strip()
    app_secret = (cfg.get("app_secret") or "").strip()
    agent_origin = (cfg.get("agent_chat_url") or "")[:120]
    msg = data.event.message
    chat_id = msg.chat_id
    trigger_message_id = msg.message_id or ""
    chat_type_str = "private" if getattr(msg, "chat_type", "") == "p2p" else "group"
    logger.info(
        "_post_agent_reply_to_feishu raw_len=%s agent_chat_url_prefix=%r",
        len(raw_reply or ""),
        agent_origin,
    )
    ordered_paths, path_norms = build_feishu_attachment_plan(raw_reply)
    log_attachment_plan_summary(ordered_paths)
    # path -> ("image", image_key) | ("file", file_key)
    upload_by_path: dict[str, tuple[str, str]] = {}
    for p in ordered_paths:
        if is_feishu_chat_image_path(p):
            ik = upload_im_image(p, app_id, app_secret)
            if ik:
                upload_by_path[p] = ("image", ik)
                continue
        fk = upload_im_file(p, app_id, app_secret)
        if fk:
            upload_by_path[p] = ("file", fk)
    logger.info(
        "飞书附件上传汇总 success=%s/%s keys=%s",
        len(upload_by_path),
        len(ordered_paths),
        {
            os.path.basename(k): (f"{kind}:{(v[:20] + '…') if v and len(v) > 20 else v}")
            for k, (kind, v) in upload_by_path.items()
        },
    )
    cleaned = feishu_reply_text_after_uploads(raw_reply, path_norms, ordered_paths)
    if ordered_paths and len(upload_by_path) < len(ordered_paths):
        cleaned = (cleaned + "\n\n（部分附件上传失败，请在网页端查看原链接。）").strip()
    text_out = cleaned.strip()
    if not text_out:
        text_out = "（见附件）" if upload_by_path else (raw_reply.strip() or "（无内容）")
    _send_reply(data, text_out, client)
    response_attachments: list[dict] = []
    for p in ordered_paths:
        up = upload_by_path.get(p)
        if not up:
            continue
        kind, key = up
        if kind == "image":
            if not _send_image_message(data, key, client):
                continue
            try:
                append_assistant_sent_file(
                    p,
                    key,
                    chat_type_str,
                    chat_id,
                    thread_id,
                    trigger_message_id,
                    resource_type="assistant_image",
                )
            except Exception:
                logger.exception("append_assistant_sent_file 失败 path=%s", p)
            response_attachments.append(
                {
                    "path": p,
                    "image_key": key,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
            )
        else:
            if not _send_file_message(data, key, client):
                continue
            try:
                append_assistant_sent_file(p, key, chat_type_str, chat_id, thread_id, trigger_message_id)
            except Exception:
                logger.exception("append_assistant_sent_file 失败 path=%s", p)
            response_attachments.append(
                {
                    "path": p,
                    "file_key": key,
                    "ts": datetime.utcnow().isoformat() + "Z",
                }
            )
    if response_attachments and trigger_message_id:
        try:
            add_response_attachments_to_message(
                chat_type_str, chat_id, thread_id, trigger_message_id, response_attachments
            )
        except Exception:
            logger.exception("add_response_attachments_to_message 失败 chat_id=%s", chat_id)


def _post_agent_reply_to_feishu(
    data: P2ImMessageReceiveV1,
    client: "lark.Client",
    raw_reply: str,
    thread_id: str,
) -> None:
    """入口：附件处理任一步崩溃时仍尽量把正文发到飞书（与项目 logger 同一套日志）。"""
    try:
        _post_agent_reply_to_feishu_impl(data, client, raw_reply, thread_id)
    except Exception:
        logger.exception(
            "_post_agent_reply_to_feishu 未预期异常，回退为仅发文本 raw_len=%s",
            len(raw_reply or ""),
        )
        try:
            fb = (raw_reply or "").strip()
            if len(fb) > 12000:
                fb = fb[:12000] + "\n…(已截断)"
            _send_reply(data, fb or "（助手异常，无可用正文）", client)
        except Exception:
            logger.exception("fallback _send_reply 失败")


def _get_event_id(data: P2ImMessageReceiveV1) -> str:
    """从事件体获取 event_id（飞书官方去重字段），若无则回退到 message_id。"""
    # 事件 2.0 中 event_id 常见于 header 或 event 上
    event_id = ""
    if hasattr(data, "header") and data.header is not None and hasattr(data.header, "event_id"):
        event_id = (getattr(data.header, "event_id", None) or "").strip()
    if not event_id and hasattr(data, "event") and data.event is not None and hasattr(data.event, "event_id"):
        event_id = (getattr(data.event, "event_id", None) or "").strip()
    if not event_id and hasattr(data.event, "message") and getattr(data.event.message, "message_id", None):
        event_id = (data.event.message.message_id or "").strip()
    return event_id


def _get_and_save_message_resource(
    client: "lark.Client",
    message_id: str,
    file_key: str,
    resource_type: str,
    save_dir: str = _DOWNLOAD_DIR,
) -> str | None:
    """
    按飞书官方示例：用 GetMessageResource 拉取消息中的资源（图片/文件）并保存到本地。
    resource_type 为 "image" 或 "file"。返回保存后的文件路径，失败返回 None。
    """
    os.makedirs(save_dir, exist_ok=True)
    request = (
        GetMessageResourceRequest.builder()
        .message_id(message_id)
        .file_key(file_key)
        .type(resource_type)
        .build()
    )
    response = client.im.v1.message_resource.get(request)
    if not response.success():
        logger.error(
            "message_resource.get failed, code: %s, msg: %s, log_id: %s",
            response.code,
            response.msg,
            response.get_log_id(),
        )
        return None
    file_name = getattr(response, "file_name", None) or file_key or "resource"
    save_path = os.path.join(save_dir, file_name)
    with open(save_path, "wb") as f:
        f.write(response.file.read())
    return save_path


async def _process_one_message_async(data: P2ImMessageReceiveV1, client: "lark.Client") -> None:
    """
    异步处理单条消息：拉取文件（若需要）、调用 Agent、落库、发回复。
    同步的 lark 调用通过 run_in_executor 放入线程池，不阻塞事件循环。
    """
    global _async_loop
    loop = _async_loop or asyncio.get_event_loop()
    msg = data.event.message
    chat_id = msg.chat_id
    message_id = msg.message_id
    message_type = msg.message_type
    is_p2p = getattr(msg, "chat_type", "") == "p2p"
    chat_type_str = "private" if is_p2p else "group"

    def _history_with_feishu_context(base_history: list, files: list) -> list:
        """在现有飞书消息历史后追加一条「最近附件」说明，不混入本轮 user message。"""
        out = list(base_history)
        if not files:
            return out

        def _file_ctx_line(f: dict) -> str:
            p = f.get("path", "") or ""
            ts = f.get("ts", "") or ""
            tag = "助手发出" if f.get("origin") == "assistant" else "用户发来"
            return f"- {p}（{ts}｜{tag}）"

        file_lines = [_file_ctx_line(f) for f in files]
        block = (
            "【飞书会话上下文｜最近收到的附件路径】\n"
            "（供结合用户当前问题引用；路径为机器人本机保存位置。）\n" + "\n".join(file_lines)
        )
        out.append({"role": "user", "content": block})
        return out

    def _resolve_thread_save(user_text: str) -> str:
        st = load_messages_store(chat_type_str, chat_id)
        tid, _ = resolve_feishu_thread_id(user_text, st)
        save_messages_store(chat_type_str, chat_id, st)
        return tid

    def _save_with_response(
        thread_id: str,
        content: str,
        response: str,
        extra: dict | None = None,
    ) -> None:
        if is_p2p:
            append_private_message(
                chat_id, thread_id, message_id, message_type, content, extra, response=response
            )
        else:
            append_group_message(
                chat_id, thread_id, message_id, message_type, content, extra, response=response
            )

    try:
        if message_type == "text":
            user_message = json.loads(msg.content)["text"]
            router_text = (user_message or "").strip()
            thread_id = await loop.run_in_executor(None, _resolve_thread_save, router_text)
            session_id = f"feishu_{chat_id}_{thread_id}"
            history = get_recent_history(chat_type_str, chat_id, thread_id, _recent_messages_count())
            recent_files = get_recent_files(chat_type_str, chat_id, thread_id, RECENT_FILES_COUNT)
            history_for_agent = _history_with_feishu_context(history, recent_files)
            reply = await call_agent_async(router_text, history_for_agent, session_id)
            print(f"[Agent 回复] {reply!r}")
            _save_with_response(thread_id, user_message, reply)
            await loop.run_in_executor(
                None, lambda: _post_agent_reply_to_feishu(data, client, reply, thread_id)
            )

        elif message_type in ("file", "image"):
            content_obj = json.loads(msg.content)
            resource_type = message_type
            file_key = content_obj.get("file_key") or content_obj.get("image_key") or ""
            if not file_key:
                return
            save_path = await loop.run_in_executor(
                None,
                lambda: _get_and_save_message_resource(
                    client, message_id, file_key, resource_type, _DOWNLOAD_DIR
                ),
            )
            if save_path:
                user_message = f"用户发送了一个{resource_type}，已保存至: {save_path}"
            else:
                user_message = f"[拉取失败] file_key={file_key}"
            router_text = (user_message or "").strip()
            thread_id = await loop.run_in_executor(None, _resolve_thread_save, router_text)
            if save_path:
                append_downloaded_file(
                    save_path, message_id, file_key, resource_type, chat_type_str, chat_id, thread_id
                )
            session_id = f"feishu_{chat_id}_{thread_id}"
            history = get_recent_history(chat_type_str, chat_id, thread_id, _recent_messages_count())
            files_for_ctx = get_recent_files(chat_type_str, chat_id, thread_id, RECENT_FILES_COUNT)
            history_for_agent = _history_with_feishu_context(history, files_for_ctx)
            agent_question = "" if save_path else router_text
            reply = await call_agent_async(agent_question, history_for_agent, session_id)
            print(f"[Agent 回复] {reply!r}")
            _save_with_response(
                thread_id,
                user_message,
                reply,
                extra={"file_key": file_key, "save_path": save_path} if save_path else {"file_key": file_key},
            )
            await loop.run_in_executor(
                None, lambda: _post_agent_reply_to_feishu(data, client, reply, thread_id)
            )
        else:
            user_message = msg.content or ""
            router_text = (user_message or "").strip()
            thread_id = await loop.run_in_executor(None, _resolve_thread_save, router_text)
            session_id = f"feishu_{chat_id}_{thread_id}"
            history = get_recent_history(chat_type_str, chat_id, thread_id, _recent_messages_count())
            recent_files = get_recent_files(chat_type_str, chat_id, thread_id, RECENT_FILES_COUNT)
            history_for_agent = _history_with_feishu_context(history, recent_files)
            reply = await call_agent_async(router_text, history_for_agent, session_id)
            print(f"[Agent 回复] {reply!r}")
            _save_with_response(thread_id, user_message, reply)
            await loop.run_in_executor(
                None, lambda: _post_agent_reply_to_feishu(data, client, reply, thread_id)
            )
    except Exception as e:
        logger.exception("处理消息异常: %s", e)


def _build_event_handler(client: "lark.Client"):
    global _processed_event_ids, _async_loop

    def do_p2_im_message_receive_v1(data: P2ImMessageReceiveV1) -> None:
        event_id = _get_event_id(data)
        if not event_id:
            return
        if event_id in _processed_event_ids:
            return
        _processed_event_ids.add(event_id)
        if len(_processed_event_ids) > _MAX_PROCESSED_IDS:
            _processed_event_ids.clear()

        print(f"收到消息啦！内容是: {data.event.message.content}")
        if _async_loop is not None:
            asyncio.run_coroutine_threadsafe(_process_one_message_async(data, client), _async_loop)
        else:
            # 若事件循环未就绪，退化为线程
            threading.Thread(
                target=_run_async_process,
                args=(data, client),
                daemon=True,
            ).start()

    return do_p2_im_message_receive_v1


def _run_async_process(data: P2ImMessageReceiveV1, client: "lark.Client") -> None:
    """在无全局 loop 时于新线程中临时跑一次 asyncio。"""
    asyncio.run(_process_one_message_async(data, client))


def _do_message_read_v1(data) -> None:
    """消息已读事件：用户已读某条消息时触发。"""
    print(f"[已读] message_read_v1, data: {lark.JSON.marshal(data, indent=4)}")


def _do_bot_p2p_chat_entered_v1(data: "P2ImChatAccessEventBotP2pChatEnteredV1") -> None:
    """用户进入与机器人的单聊时触发（如首次打开会话）。"""
    print(f"[单聊进入] onP2ChatAccessEventBotP2pChatEnteredV1, data: {data}")
    open_id = data.event.operator_id.open_id
    print(f"[单聊进入] chat_id: {data.event.chat_id}, open_id: {open_id}")


def _run_async_loop() -> None:
    """在独立线程中运行 asyncio 事件循环，供消息回调投递任务。"""
    global _async_loop
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _async_loop = loop
    try:
        loop.run_forever()
    finally:
        loop.close()
        _async_loop = None


def run_bot() -> None:
    """从配置读取 app_id / app_secret，创建飞书客户端并启动长连接；接收消息后统一发给 Agent，并将回复发回飞书。"""
    global _async_loop
    logger.info(
        "飞书 bot 启动，本进程日志写入 %s/feishu_%s.log（与 Run 相同机制，另含根日志 app_%s.log）",
        LOG_DIR,
        time.strftime("%Y%m%d"),
        time.strftime("%Y%m%d"),
    )
    cfg = get_feishu_config()
    app_id = (cfg.get("app_id") or "").strip()
    app_secret = (cfg.get("app_secret") or "").strip()
    if not app_id or not app_secret:
        raise RuntimeError("飞书未配置：请在助手设置中填写 App ID 与 App Secret。")

    # 先启动异步事件循环（独立线程），再启动飞书长连接（主线程）
    loop_thread = threading.Thread(target=_run_async_loop, daemon=True)
    loop_thread.start()
    # 等待 loop 就绪
    while _async_loop is None:
        time.sleep(0.05)

    client = lark.Client.builder().app_id(app_id).app_secret(app_secret).build()
    handler = _build_event_handler(client)
    event_handler = (
        lark.EventDispatcherHandler.builder("", "")
        .register_p2_im_message_receive_v1(handler)
        .register_p2_im_message_message_read_v1(_do_message_read_v1)
        .register_p2_im_chat_access_event_bot_p2p_chat_entered_v1(_do_bot_p2p_chat_entered_v1)
        .build()
    )
    ws_client = lark.ws.Client(
        app_id,
        app_secret,
        event_handler=event_handler,
        log_level=lark.LogLevel.DEBUG,
    )
    ws_client.start()


if __name__ == "__main__":
    run_bot()
