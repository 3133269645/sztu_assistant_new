# =============================================================================
# Agent 回复中的本地附件链接 → 飞书 IM 上传 + 正文去链接（最小实现）
# =============================================================================

import hashlib
import json
import logging
import mimetypes
import os
import re
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

import httpx

from Config.api_key_config import get_feishu_config

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 与 feishu.chat 共用 logger「feishu」；chat 模块会先 init_app_logging + setup_logging("feishu") 再 import 本模块
_log = logging.getLogger("feishu")
_MAX_UPLOAD_BYTES = 30 * 1024 * 1024
# 飞书「上传图片」接口单张上限 10MB，超过则改走 im/v1/files + file 消息
_MAX_IMAGE_UPLOAD_BYTES = 10 * 1024 * 1024
_FEISHU_IMAGE_SUFFIXES = frozenset(
    ".jpg .jpeg .png .webp .gif .bmp .ico .tiff .tif .heic".split()
)

_token_lock = threading.Lock()
_cached_token = ""
_cached_expires = 0.0


def _agent_origin() -> str:
    cfg = get_feishu_config()
    u = (cfg.get("agent_chat_url") or "http://127.0.0.1:8000/api/chat").strip()
    p = urlparse(u)
    if not p.netloc:
        return "http://127.0.0.1:8000"
    return f"{p.scheme}://{p.netloc}"


def _web_and_proj_roots() -> tuple[str, str]:
    web = os.path.normpath(os.path.join(_ROOT, "web"))
    return web, os.path.normpath(_ROOT)


def _resolve_download_path(file_path: str, web_root: str, proj_root: str) -> str | None:
    file_path = unquote(file_path.strip()).replace("\\", "/").lstrip("/")
    if ".." in file_path:
        return None
    if file_path.lower().startswith("web/"):
        file_path = file_path[4:].lstrip("/")
    web_root = os.path.normpath(web_root)
    proj_root = os.path.normpath(proj_root)
    if "/" in file_path:
        abs_path = os.path.normpath(os.path.join(web_root, file_path))
        if abs_path.startswith(web_root) and os.path.isfile(abs_path):
            return abs_path
        if file_path.startswith("static/temp_docs/") or file_path.startswith("static/temp_images/"):
            abs_path = os.path.normpath(os.path.join(proj_root, file_path))
            if abs_path.startswith(proj_root) and os.path.isfile(abs_path):
                return abs_path
        # 浏览器 Agent 常在项目根 cwd 下写入 captured_content/，与 web/captured_content 不同
        if file_path.startswith("captured_content/"):
            abs_path = os.path.normpath(os.path.join(proj_root, file_path))
            if abs_path.startswith(proj_root) and os.path.isfile(abs_path):
                return abs_path
        return None
    for root in (web_root, proj_root):
        for sub in ("static/temp_docs", "static/temp_images"):
            p = os.path.normpath(os.path.join(root, sub, file_path))
            if os.path.isfile(p) and (p.startswith(web_root) or p.startswith(proj_root)):
                return p
    return None


def _normalize_netloc_for_local_agent(netloc: str) -> tuple[str, str]:
    """将 127.0.0.1 / localhost / ::1 视为同一主机，便于与 agent_chat_url 对齐。"""
    if not netloc:
        return "", ""
    if netloc.startswith("["):
        end = netloc.find("]")
        host = netloc[1:end].lower() if end > 0 else netloc.lower()
        port = netloc[end + 2 :] if end > 0 and len(netloc) > end + 1 and netloc[end + 1] == ":" else ""
    elif ":" in netloc:
        host, _, port = netloc.rpartition(":")
        host = host.lower()
    else:
        host, port = netloc.lower(), ""
    h = host.strip("[]")
    if h in ("127.0.0.1", "localhost", "::1"):
        host = "__loopback__"
    return host, port


def _url_to_local_path(url: str, origin: str, web_root: str, proj_root: str) -> str | None:
    u = url.strip().strip("<>")
    if u.startswith("/"):
        pu = urlparse(origin + u)
    else:
        pu = urlparse(u)
    ag = urlparse(origin)
    if pu.scheme and pu.netloc:
        a_h, a_p = _normalize_netloc_for_local_agent(pu.netloc)
        b_h, b_p = _normalize_netloc_for_local_agent(ag.netloc)
        if (a_h, a_p) != (b_h, b_p):
            return None
    path = pu.path or ""
    q = pu.query
    if path.rstrip("/").endswith("api/download") or path == "/api/download":
        fp = (parse_qs(q).get("file_path") or [None])[0]
        if not fp:
            return None
        return _resolve_download_path(fp, web_root, proj_root)
    if path.startswith("/static/"):
        return _resolve_download_path(path.lstrip("/"), web_root, proj_root)
    if pu.scheme in ("http", "https") and pu.netloc == ag.netloc:
        return _url_to_local_path(path + ("?" + q if q else ""), origin, web_root, proj_root)
    return None


def _ref_to_local_path(ref: str, origin: str, web_root: str, proj_root: str) -> str | None:
    ref = ref.strip().strip("<>").replace("\\", "/")
    if not ref:
        return None
    if ref.startswith("http://") or ref.startswith("https://") or ref.startswith("/"):
        return _url_to_local_path(ref, origin, web_root, proj_root)
    return _resolve_download_path(ref, web_root, proj_root)


def _normalize_mermaid_ink_url(url: str) -> str:
    """mermaid.ink 要求单段 URL-safe Base64；标准 Base64 的 + / 会 404；path 中未编码的 / 会被拆段，这里拼回后再转 url-safe。"""
    u = url.strip().strip("<>")
    pu = urlparse(u)
    if (pu.hostname or "").lower() != "mermaid.ink":
        return u
    path = unquote((pu.path or "").replace("\\", "/"))
    for pref in ("/img/", "/svg/"):
        if not path.startswith(pref):
            continue
        rest = path[len(pref) :].lstrip("/")
        if not rest:
            return u
        parts = [p for p in rest.split("/") if p != ""]
        if not parts:
            return u
        segment = "/".join(parts)
        if segment.lower().startswith("pako:"):
            return u
        fixed = segment.replace("+", "-").replace("/", "_").rstrip("=")
        new_path = pref + fixed
        return urlunparse((pu.scheme, pu.netloc, new_path, pu.params, pu.query, pu.fragment))
    return u


def _pull_mermaid_ink_png(url: str, web_root: str) -> str | None:
    """仅 mermaid.ink/img：修正 URL 后下载 PNG 到 temp_images。"""
    fixed = _normalize_mermaid_ink_url(url)
    pu = urlparse(fixed)
    if (pu.hostname or "").lower() != "mermaid.ink" or not (pu.path or "").startswith("/img/"):
        return None
    web_root = os.path.normpath(web_root)
    sub = os.path.join(web_root, "static", "temp_images")
    os.makedirs(sub, exist_ok=True)
    dig = hashlib.sha256(fixed.encode("utf-8", errors="replace")).hexdigest()[:20]
    out = os.path.normpath(os.path.join(sub, f"mermaid_{dig}.png"))
    if not out.startswith(sub):
        return None
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    try:
        r = httpx.get(
            fixed,
            timeout=45.0,
            follow_redirects=True,
            headers={"User-Agent": "sztu-feishu/1"},
        )
    except Exception as e:
        _log.warning("mermaid.ink 下载异常: %s", e)
        return None
    if r.status_code != 200 or not (0 < len(r.content) <= _MAX_UPLOAD_BYTES):
        _log.info("mermaid.ink 拉取失败 status=%s len=%s", r.status_code, len(r.content))
        return None
    if not r.content.startswith(b"\x89PNG"):
        _log.info("mermaid.ink 响应非 PNG")
        return None
    try:
        with open(out, "wb") as wf:
            wf.write(r.content)
    except OSError as e:
        _log.warning("mermaid.ink 写入失败: %s", e)
        return None
    return out


def _collect_attachment_tokens_ordered(text: str) -> list[dict]:
    """按出现顺序收集：<file>…</file> 与正文中的 URL（不含已落在 file 标签内的 URL）。"""
    rx_file = re.compile(r"<file>\s*([\s\S]*?)\s*</file>", re.IGNORECASE)
    file_spans = [(m.start(), m.end()) for m in rx_file.finditer(text)]

    def inside(start: int, end: int) -> bool:
        for a, b in file_spans:
            if start >= a and end <= b:
                return True
        return False

    items: list[dict] = []
    for m in rx_file.finditer(text):
        inner = (m.group(1) or "").strip()
        if inner:
            items.append({"pos": m.start(), "kind": "file", "full": m.group(0), "ref": inner})

    for m in re.finditer(r"!?\[([^\]]*)\]\(([^)]+)\)", text):
        if inside(m.start(), m.end()):
            continue
        u = m.group(2).strip().rstrip(").,;]")
        if u:
            items.append({"pos": m.start(), "kind": "url", "full": None, "ref": u})

    for m in re.finditer(r"https?://[^\s\]`\"'<>）)]+", text):
        if inside(m.start(), m.end()):
            continue
        u = m.group(0).rstrip(").,;]")
        if u:
            items.append({"pos": m.start(), "kind": "url", "full": None, "ref": u})

    for m in re.finditer(r"(/api/download\?[^\s\)`\"'<>]+|/static/[^\s\)`\"'<>]+)", text):
        if inside(m.start(), m.end()):
            continue
        u = m.group(1)
        if u:
            items.append({"pos": m.start(), "kind": "url", "full": None, "ref": u})

    items.sort(key=lambda x: x["pos"])
    return items


def _norm_keys_for_url(u: str, origin: str) -> list[str]:
    keys = [u]
    if u.startswith("/"):
        keys.append(origin + u)
    return keys


def build_feishu_attachment_plan(raw_reply: str) -> tuple[list[str], dict[str, list[str]]]:
    """返回 (有序去重本地路径列表, path -> 正文中出现的链接变体，用于剔除)。"""
    origin = _agent_origin()
    web_root, proj_root = _web_and_proj_roots()
    ordered_paths: list[str] = []
    path_norms: dict[str, list[str]] = {}
    seen_path: set[str] = set()

    for e in _collect_attachment_tokens_ordered(raw_reply):
        ref = (e.get("ref") or "").strip()
        if not ref:
            continue
        path = _ref_to_local_path(ref, origin, web_root, proj_root)
        if not path:
            path = _pull_mermaid_ink_png(ref, web_root)
        if not path:
            ref_log = ref if len(ref) <= 240 else ref[:240] + "…"
            _log.info(
                "attachment ref 无法解析为本地文件（跳过上传） kind=%s ref=%r origin=%s web_root=%s",
                e.get("kind"),
                ref_log,
                origin,
                web_root,
            )
            continue
        try:
            sz = os.path.getsize(path)
        except OSError as ex:
            _log.warning("attachment 无法读取大小 path=%s err=%s", path, ex)
            continue
        if not (0 < sz <= _MAX_UPLOAD_BYTES):
            _log.info("attachment 跳过（大小） path=%s bytes=%s", path, sz)
            continue
        if path not in seen_path:
            seen_path.add(path)
            ordered_paths.append(path)
        norms = path_norms.setdefault(path, [])
        if e.get("kind") == "file" and e.get("full"):
            full_t = e["full"]
            if full_t not in norms:
                norms.append(full_t)
        for k in _norm_keys_for_url(ref, origin):
            if k not in norms:
                norms.append(k)
        fixed_m = _normalize_mermaid_ink_url(ref)
        if fixed_m != ref.strip().strip("<>"):
            for k in _norm_keys_for_url(fixed_m, origin):
                if k not in norms:
                    norms.append(k)
            if fixed_m not in norms:
                norms.append(fixed_m)
        if e.get("kind") == "file" and ref not in norms:
            norms.append(ref)

    return ordered_paths, path_norms


def strip_resolved_urls_from_text(text: str, norms: list[str]) -> str:
    out = text
    for u in sorted(set(norms), key=len, reverse=True):
        if not u:
            continue
        out = re.sub(r"!?\[[^\]]*\]\(" + re.escape(u) + r"\)", "", out)
        out = out.replace(u, "")
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def feishu_reply_text_after_uploads(
    raw_reply: str, path_to_norms: dict[str, list[str]], ordered_paths: list[str]
) -> str:
    norms: list[str] = []
    for p in ordered_paths:
        norms.extend(path_to_norms.get(p, []))
    out = strip_resolved_urls_from_text(raw_reply, norms)
    # 未解析或未上传的 <file>…</file>：去掉标签保留内层链接，避免飞书里残留无效标签
    rx_leftover = re.compile(r"<file>\s*([\s\S]*?)\s*</file>", re.IGNORECASE)

    def _unwrap_file(m):
        return ((m.group(1) or "").strip()) or ""

    out = rx_leftover.sub(_unwrap_file, out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def log_attachment_plan_summary(ordered_paths: list[str]) -> None:
    _log.info("attachment plan: %s file(s): %s", len(ordered_paths), ordered_paths)


def is_feishu_chat_image_path(local_path: str) -> bool:
    ext = os.path.splitext(local_path or "")[1].lower()
    return ext in _FEISHU_IMAGE_SUFFIXES


def get_tenant_access_token(app_id: str, app_secret: str) -> str | None:
    global _cached_token, _cached_expires
    now = time.time()
    with _token_lock:
        if _cached_token and now < _cached_expires - 120:
            return _cached_token
    try:
        r = httpx.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": app_id, "app_secret": app_secret},
            timeout=30.0,
        )
        _log.info("tenant_access_token HTTP status=%s", r.status_code)
        r.raise_for_status()
        body = r.json()
    except Exception as e:
        _log.exception("tenant_access_token 请求异常: %s", e)
        return None
    if body.get("code") != 0:
        _log.error("tenant_access_token 业务失败 body=%s", json.dumps(body, ensure_ascii=False)[:2000])
        return None
    t = body.get("tenant_access_token") or ""
    exp = now + float(body.get("expire", 7200))
    with _token_lock:
        _cached_token = t
        _cached_expires = exp
    _log.info("tenant_access_token 已刷新 expire=%s", body.get("expire"))
    return t or None


def upload_im_file(local_path: str, app_id: str, app_secret: str) -> str | None:
    if not app_id or not app_secret:
        _log.warning("upload_im_file 跳过：未配置 app_id/app_secret")
        return None
    token = get_tenant_access_token(app_id, app_secret)
    if not token:
        _log.error("upload_im_file 中止：未取得 tenant_access_token path=%s", local_path)
        return None
    file_name = os.path.basename(local_path) or "file"
    url = "https://open.feishu.cn/open-apis/im/v1/files"
    try:
        sz = os.path.getsize(local_path)
    except OSError as e:
        _log.error("upload_im_file 无法读取文件 path=%s err=%s", local_path, e)
        return None
    _log.info(
        "upload_im_file 开始 POST %s file_name=%s bytes=%s app_id_prefix=%s",
        url,
        file_name,
        sz,
        (app_id[:6] + "…") if len(app_id) > 6 else app_id,
    )
    try:
        with open(local_path, "rb") as f:
            resp = httpx.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                data={"file_type": "stream", "file_name": file_name},
                files={"file": (file_name, f, "application/octet-stream")},
                timeout=120.0,
            )
        _log.info("upload_im_file HTTP status=%s path=%s", resp.status_code, local_path)
        try:
            body = resp.json()
        except Exception as je:
            _log.error(
                "upload_im_file 响应非 JSON path=%s err=%s body_head=%r",
                local_path,
                je,
                (resp.text or "")[:2500],
            )
            return None
    except Exception as e:
        _log.exception("upload_im_file 请求异常 path=%s: %s", local_path, e)
        return None
    if body.get("code") != 0:
        _log.error(
            "upload_im_file 飞书业务错误 path=%s code=%s msg=%s full=%s",
            local_path,
            body.get("code"),
            body.get("msg"),
            json.dumps(body, ensure_ascii=False)[:4000],
        )
        return None
    fk = (body.get("data") or {}).get("file_key")
    if fk:
        _log.info("upload_im_file 成功 path=%s file_key_prefix=%s…", local_path, fk[:24])
    else:
        _log.error("upload_im_file 成功码但无 file_key path=%s body=%s", local_path, body)
    return fk


def upload_im_image(local_path: str, app_id: str, app_secret: str) -> str | None:
    """上传为「用于发消息」的图片，返回 image_key；失败返回 None。"""
    if not app_id or not app_secret:
        _log.warning("upload_im_image 跳过：未配置 app_id/app_secret")
        return None
    try:
        sz = os.path.getsize(local_path)
    except OSError as e:
        _log.error("upload_im_image 无法读取文件 path=%s err=%s", local_path, e)
        return None
    if not (0 < sz <= _MAX_IMAGE_UPLOAD_BYTES):
        _log.info("upload_im_image 跳过（须 ≤10MB） path=%s bytes=%s", local_path, sz)
        return None
    token = get_tenant_access_token(app_id, app_secret)
    if not token:
        _log.error("upload_im_image 中止：未取得 tenant_access_token path=%s", local_path)
        return None
    file_name = os.path.basename(local_path) or "image.png"
    mime, _ = mimetypes.guess_type(local_path)
    if not mime or not mime.startswith("image/"):
        mime = "application/octet-stream"
    url = "https://open.feishu.cn/open-apis/im/v1/images"
    _log.info(
        "upload_im_image 开始 POST %s file_name=%s bytes=%s",
        url,
        file_name,
        sz,
    )
    try:
        with open(local_path, "rb") as f:
            resp = httpx.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                data={"image_type": "message"},
                files={"image": (file_name, f, mime)},
                timeout=120.0,
            )
        _log.info("upload_im_image HTTP status=%s path=%s", resp.status_code, local_path)
        try:
            body = resp.json()
        except Exception as je:
            _log.error(
                "upload_im_image 响应非 JSON path=%s err=%s body_head=%r",
                local_path,
                je,
                (resp.text or "")[:2500],
            )
            return None
    except Exception as e:
        _log.exception("upload_im_image 请求异常 path=%s: %s", local_path, e)
        return None
    if body.get("code") != 0:
        _log.error(
            "upload_im_image 飞书业务错误 path=%s code=%s msg=%s full=%s",
            local_path,
            body.get("code"),
            body.get("msg"),
            json.dumps(body, ensure_ascii=False)[:4000],
        )
        return None
    ik = (body.get("data") or {}).get("image_key")
    if ik:
        _log.info("upload_im_image 成功 path=%s image_key_prefix=%s…", local_path, ik[:24])
    else:
        _log.error("upload_im_image 成功码但无 image_key path=%s body=%s", local_path, body)
    return ik
