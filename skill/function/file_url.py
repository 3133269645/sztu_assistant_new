# =============================================================================
# 项目内文件 URL：语法规范化、本地路径解析、飞书/网页共用（单一实现）
#
# 核心模型（持久扩展方式，非逐案打补丁）：
#   本站任意「对外暴露文件」的 URL 路径，与仓库内相对项目根的路径，由 **PUBLIC_URL_PATH_RULES**
#   唯一描述：最长 URL 前缀优先匹配 → 唯一 project_rel 前缀 + 剩余 tail。
#   归一化目标统一为 /api/download?file_path=<project_rel>（与 web 下载路由一致）。
#
# 新增一种可访问路径时：在下方规则表增一行，并在 FastAPI 侧挂载对应 StaticFiles（若需要直链），
# 无需再为每种路径写独立 if/round 函数。
# =============================================================================

from __future__ import annotations

import os
import re
from typing import Any, Callable, NamedTuple
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

import httpx

_MAX_ROUNDS = 3


class PublicUrlPathRule(NamedTuple):
    """浏览器路径前缀（以 / 开头且以 / 结尾）→ 项目根相对目录前缀（用 / 分隔，建议以 / 结尾）。"""

    url_prefix: str
    project_rel_prefix: str


def _norm_url_prefix(p: str) -> str:
    s = "/" + (p or "").strip().replace("\\", "/").strip("/") + "/"
    return re.sub(r"/{2,}", "/", s)


def _norm_rel_prefix(p: str) -> str:
    s = (p or "").strip().replace("\\", "/").strip("/") + "/"
    return re.sub(r"/{2,}", "/", s)


# 声明顺序无关；模块加载时按 url_prefix 长度降序排列（先匹配更具体的，如 /static/mascot/ 先于 /static/）
_PUBLIC_RULES_RAW: tuple[PublicUrlPathRule, ...] = (
    PublicUrlPathRule(_norm_url_prefix("/static/mascot"), _norm_rel_prefix("mascot/static")),
    PublicUrlPathRule(_norm_url_prefix("/static"), _norm_rel_prefix("web/static")),
    PublicUrlPathRule(_norm_url_prefix("/skill"), _norm_rel_prefix("skill")),
    PublicUrlPathRule(_norm_url_prefix("/captured_content"), _norm_rel_prefix("captured_content")),
)

PUBLIC_URL_PATH_RULES: tuple[PublicUrlPathRule, ...] = tuple(
    sorted(_PUBLIC_RULES_RAW, key=lambda r: len(r.url_prefix), reverse=True)
)


def pathname_to_project_rel(pathname: str) -> str | None:
    """
    将 URL 的 path 段（含前导 /）映射为项目相对路径；不匹配任何规则则 None。
    另支持畸形 URL 的 path 内嵌「web/static/…」片段（历史兼容）。
    """
    path = _safe_unquote(pathname or "").replace("\\", "/")
    path = re.sub(r"/{2,}", "/", path)
    if not path.startswith("/"):
        path = "/" + path.lstrip("/")

    for rule in PUBLIC_URL_PATH_RULES:
        if not path.startswith(rule.url_prefix):
            continue
        tail = path[len(rule.url_prefix) :].lstrip("/")
        if ".." in tail.split("/"):
            return None
        base = rule.project_rel_prefix.rstrip("/")
        if not tail:
            return base + "/" if base else None
        return f"{base}/{tail}".replace("//", "/")

    if "/web/static/" in path:
        i = path.find("/web/static/")
        tail = path[i + 1 :].lstrip("/")
        if tail and ".." not in tail.split("/"):
            return tail.replace("//", "/")
    return None


def public_path_url_prefixes_longest_first() -> tuple[str, ...]:
    """供飞书等扫描正文：与规则表一致的 URL path 前缀（已带尾 /）。"""
    return tuple(r.url_prefix for r in PUBLIC_URL_PATH_RULES)


def build_feishu_bare_path_url_regex_fragment() -> str:
    """非捕获组 `(?:…)`，匹配 `/static/mascot/foo` 等无 query 的站内路径；规则表增删时自动同步。"""
    parts: list[str] = []
    for r in PUBLIC_URL_PATH_RULES:
        parts.append(re.escape(r.url_prefix) + r"[^\s\)`\"'<>]+")
    if not parts:
        return ""
    return "(?:" + "|".join(parts) + ")"


def _rel_prefixes_for_heuristic() -> frozenset[str]:
    s: set[str] = set()
    for r in PUBLIC_URL_PATH_RULES:
        p = r.project_rel_prefix.rstrip("/")
        if p:
            s.add(p + "/")
            s.add(p)
    return frozenset(s)


_REL_PREFIXES = _rel_prefixes_for_heuristic()


def _safe_unquote(s: str) -> str:
    try:
        return unquote((s or "").replace("+", " "))
    except Exception:
        return s or ""


def resolve_project_file_abs(file_path: str, proj_root: str) -> str | None:
    """
    将相对项目根的路径解析为存在的绝对路径；禁止 ..；与 web.server / 飞书一致。
    """
    proj_root = os.path.normpath(proj_root)
    raw = _safe_unquote((file_path or "").strip()).replace("\\", "/").lstrip("/")
    if not raw or ".." in raw.split("/"):
        return None
    if os.path.isabs(raw) or (len(raw) > 1 and raw[1] == ":"):
        abs_path = os.path.normpath(raw)
    else:
        abs_path = os.path.normpath(os.path.join(proj_root, raw))
    try:
        if os.path.commonpath([abs_path, proj_root]) != proj_root:
            return None
    except ValueError:
        return None
    if os.path.isfile(abs_path):
        return abs_path
    return None


def _looks_like_project_relative_path(s: str) -> bool:
    if not s or len(s) < 2:
        return False
    raw = s.strip().replace("\\", "/")
    if ".." in raw.split("/"):
        return False
    low = raw.lower().lstrip("/")
    for pfx in _REL_PREFIXES:
        pl = pfx.lower().rstrip("/")
        if low == pl or low.startswith(pl + "/"):
            return True
    if low.startswith("web/") or low.startswith("static/"):
        return True
    if "/static/" in raw or "/web/static/" in raw:
        return True
    if "temp_images" in raw or "temp_docs" in raw or "/avatars/" in raw:
        return True
    if re.search(
        r"\.(?:png|jpe?g|gif|webp|svg|bmp|ico|tiff?|heic|avif|apng|pdf|docx?|txt|md|json|csv|zip)$",
        raw,
        re.I,
    ):
        return True
    return False


def _candidate_paths_from_query(q: str) -> list[str]:
    qs = parse_qs(q or "", keep_blank_values=False)
    preferred = "file_path filepath path fp file src url local_path localpath filePath".split()
    seen: set[str] = set()
    out: list[str] = []

    def push(v: str) -> None:
        dec = _safe_unquote(v.strip())
        if not dec or dec in seen:
            return
        if not _looks_like_project_relative_path(dec):
            return
        seen.add(dec)
        out.append(dec)

    for pk in preferred:
        for k, vs in qs.items():
            if (k or "").lower().replace("-", "_") != pk.lower().replace("-", "_"):
                continue
            for v in vs:
                push(v)

    for _k, vs in qs.items():
        for v in vs:
            push(v)

    return out


def _paths_from_pathname(pathname: str) -> list[str]:
    rel = pathname_to_project_rel(pathname or "")
    return [rel] if rel else []


def _download_query_file_path(q: str) -> str | None:
    qs = parse_qs(q or "", keep_blank_values=False)
    fp = (qs.get("file_path") or qs.get("filepath") or [None])[0]
    if fp:
        return fp
    for cand in _candidate_paths_from_query(q):
        return cand
    return None


def _is_download_route_path(pathname: str) -> bool:
    p = (pathname or "").replace("\\", "/").rstrip("/")
    if not p:
        return False
    segs = [x for x in p.split("/") if x]
    if len(segs) >= 2 and segs[-2] == "api" and segs[-1] == "download":
        return True
    return segs == ["download"]


def _normalize_netloc_for_local_agent(netloc: str) -> tuple[str, str]:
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


def is_same_origin_as_agent(pu: Any, agent_origin: str) -> bool:
    ag = urlparse(agent_origin)
    if pu.scheme not in ("http", "https") or not pu.netloc:
        return False
    a_h, a_p = _normalize_netloc_for_local_agent(pu.netloc)
    b_h, b_p = _normalize_netloc_for_local_agent(ag.netloc)
    return (a_h, a_p) == (b_h, b_p)


def _round_map_public_path_to_download(url: str) -> str | None:
    """凡命中 PUBLIC_URL_PATH_RULES 的 http(s) path，一律改写为统一下载 URL。"""
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https"):
        return None
    if _is_download_route_path(p.path or ""):
        return None
    rel = pathname_to_project_rel(p.path or "")
    if not rel:
        return None
    q = urlencode({"file_path": rel})
    return urlunparse((p.scheme, p.netloc, "/api/download", "", q, ""))


def _round_strip_fragment_and_slashes(url: str) -> str | None:
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https"):
        return None
    path = re.sub(r"/{2,}", "/", (p.path or "").replace("\\", "/"))
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    fixed = urlunparse((p.scheme, p.netloc, path, p.params, p.query, ""))
    return fixed if fixed != url.strip() else None


def _round_normalize_download_query(url: str) -> str | None:
    p = urlparse(url.strip())
    if p.scheme not in ("http", "https") or not _is_download_route_path(p.path or ""):
        return None
    qs = parse_qs(p.query or "", keep_blank_values=False)
    fp = (qs.get("file_path") or qs.get("filepath") or [None])[0]
    if not fp:
        return None
    try:
        decoded = unquote(str(fp).replace("+", " "))
    except Exception:
        decoded = str(fp)
    if ".." in decoded.replace("\\", "/").split("/"):
        return None
    q = urlencode({"file_path": decoded})
    return urlunparse((p.scheme, p.netloc, p.path or "", "", q, ""))


_SYNTAX_FIXES: tuple[Callable[[str], str | None], ...] = (
    _round_map_public_path_to_download,
    _round_strip_fragment_and_slashes,
    _round_normalize_download_query,
)


def normalize_file_url(url: str) -> str:
    """
    统一入口：对可识别的本站/项目文件相关 http(s) URL 做语法归一化，返回字符串 URL。
    与网页端 normalizeFileUrl 同序（最多 3 轮 × 各修正器）；不做 HTTP 探测。
    """
    s = (url or "").strip().strip("<>")
    if not s.startswith(("http://", "https://")):
        return s
    for _ in range(_MAX_ROUNDS):
        prev = s
        for fix in _SYNTAX_FIXES:
            cand = fix(s)
            if cand:
                s = cand
        if s == prev:
            break
    return s


syntax_normalize_file_url = normalize_file_url


def url_to_local_abs_path(url: str, origin: str, proj_root: str) -> str | None:
    """将本站 http(s) 或同源绝对路径 URL 解析为本地存在的绝对路径。"""
    u = url.strip().strip("<>")
    if u.startswith("/"):
        pu = urlparse(origin + u)
    else:
        pu = urlparse(u)
    path = (pu.path or "").replace("\\", "/")
    q = pu.query or ""

    if pu.scheme in ("http", "https") and is_same_origin_as_agent(pu, origin):
        for cand in _candidate_paths_from_query(q):
            r = resolve_project_file_abs(cand, proj_root)
            if r:
                return r
        mapped = pathname_to_project_rel(path)
        if mapped:
            r = resolve_project_file_abs(mapped, proj_root)
            if r:
                return r
        for cand in _paths_from_pathname(path):
            r = resolve_project_file_abs(cand, proj_root)
            if r:
                return r
        if _is_download_route_path(path):
            fp = _download_query_file_path(q)
            if fp:
                r = resolve_project_file_abs(_safe_unquote(fp), proj_root)
                if r:
                    return r
    return None


def ref_to_local_project_file(ref: str, origin: str, proj_root: str) -> str | None:
    """
    ref：http(s)、以 / 开头的站内路径、或相对项目根的路径字符串。
    """
    ref = ref.strip().strip("<>").replace("\\", "/")
    if not ref:
        return None
    if ref.startswith("http://") or ref.startswith("https://"):
        u = syntax_normalize_file_url(ref)
        return url_to_local_abs_path(u, origin, proj_root)
    if ref.startswith("/"):
        u = syntax_normalize_file_url(origin.rstrip("/") + ref)
        return url_to_local_abs_path(u, origin, proj_root)
    return resolve_project_file_abs(ref, proj_root)


def extra_norms_for_local_file(resolved_abs_path: str, origin: str, proj_root: str) -> list[str]:
    """飞书正文剔除：同一文件的多种 URL 形态（由规则表反演 path 别名 + 下载路由变体）。"""
    proj_root = os.path.normpath(proj_root)
    try:
        rel = os.path.relpath(os.path.normpath(resolved_abs_path), proj_root)
    except ValueError:
        return []
    rel = rel.replace("\\", "/")
    if rel.startswith("..") or not rel or rel == ".":
        return []
    ag = urlparse((origin or "").strip() or "http://127.0.0.1")
    scheme = ag.scheme or "http"
    port = ag.port
    q_keys = "file_path filepath path fp file src url local_path localpath filePath".split()

    def nl(host: str) -> str:
        if port and not (scheme == "http" and port == 80) and not (scheme == "https" and port == 443):
            return f"{host}:{port}"
        return host

    hosts: list[str] = []
    for h in (ag.hostname or "", "127.0.0.1", "localhost"):
        hl = (h or "").strip().lower().strip("[]")
        if hl and hl not in hosts:
            hosts.append(hl)
    out: list[str] = []
    routes = ("/api/download", "/download")
    for h in hosts:
        for route in routes:
            for key in q_keys:
                q = urlencode({key: rel})
                u = urlunparse((scheme, nl(h), route, "", q, ""))
                if u not in out:
                    out.append(u)
    for route in routes:
        for key in q_keys:
            rel_u = route + "?" + urlencode({key: rel})
            if rel_u not in out:
                out.append(rel_u)

    rel_low = rel.replace("\\", "/")
    for rule in PUBLIC_URL_PATH_RULES:
        base = rule.project_rel_prefix.rstrip("/")
        if rel_low == base or rel_low.startswith(base + "/"):
            tail = rel_low[len(base) :].lstrip("/") if rel_low != base else ""
            up = rule.url_prefix.rstrip("/") + ("/" + tail if tail else "/")
            up = re.sub(r"/{2,}", "/", up)
            for h in hosts:
                u = urlunparse((scheme, nl(h), up, "", "", ""))
                if u not in out:
                    out.append(u)
            if up not in out:
                out.append(up)

    return out


def equivalent_download_url_variants(ref: str, agent_origin: str) -> list[str]:
    u = ref.strip().strip("<>")
    if not u.startswith("http://") and not u.startswith("https://"):
        return [ref]
    pu = urlparse(u)
    if pu.scheme not in ("http", "https") or not pu.netloc:
        return [ref]
    pathname = (pu.path or "").replace("\\", "/")
    if not _is_download_route_path(pathname):
        return [ref]
    fp = _download_query_file_path(pu.query)
    if not fp:
        return [ref]
    try:
        decoded_fp = unquote(str(fp).replace("+", " "))
    except Exception:
        return [ref]
    q_norm = urlencode({"file_path": decoded_fp})
    scheme = pu.scheme
    port = pu.port
    ag = urlparse((agent_origin or "").strip() or "http://127.0.0.1")

    def _nl(host: str) -> str:
        if port and not (scheme == "http" and port == 80) and not (scheme == "https" and port == 443):
            return f"{host}:{port}"
        return host

    hosts: list[str] = []
    for h in (pu.hostname or "", ag.hostname or ""):
        hl = (h or "").strip().lower().strip("[]")
        if hl and hl not in hosts:
            hosts.append(hl)
    for h in ("127.0.0.1", "localhost"):
        if h not in hosts:
            hosts.append(h)

    out: list[str] = []
    for h in hosts:
        for route in ("/api/download", "/download"):
            nu = urlunparse((scheme, _nl(h), route, "", q_norm, ""))
            if nu not in out:
                out.append(nu)
    for route in ("/api/download", "/download"):
        rel = route + "?" + q_norm
        if rel not in out:
            out.append(rel)
    if ref not in out:
        out.insert(0, ref)
    return list(dict.fromkeys(out))


def probe_file_url(url: str, timeout: float = 8.0) -> dict[str, Any]:
    raw = (url or "").strip().strip("<>")
    out: dict[str, Any] = {
        "ok": False,
        "status_code": None,
        "method": "",
        "final_url": raw,
        "error": "",
    }
    if not raw.startswith("http://") and not raw.startswith("https://"):
        out["error"] = "非 http(s) URL"
        return out
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout) as client:
            try:
                r = client.head(raw)
                out["method"] = "HEAD"
                out["status_code"] = r.status_code
                out["final_url"] = str(r.url)
                if r.status_code < 400:
                    out["ok"] = True
                    return out
            except httpx.HTTPError:
                pass
            r = client.get(raw)
            out["method"] = "GET"
            out["status_code"] = r.status_code
            out["final_url"] = str(r.url)
            if r.status_code < 400:
                out["ok"] = True
            else:
                out["error"] = f"HTTP {r.status_code}"
    except Exception as e:
        out["error"] = str(e)
    return out


def normalize_file_url_with_probe(
    url: str,
    *,
    max_rounds: int = _MAX_ROUNDS,
    timeout: float = 8.0,
) -> tuple[str, dict[str, Any]]:
    raw = (url or "").strip().strip("<>")
    working = raw
    last: dict[str, Any] = {}
    for _ in range(max(1, min(max_rounds, _MAX_ROUNDS))):
        last = probe_file_url(working, timeout=timeout)
        if last.get("ok"):
            return working, last
        prev = working
        for fix in _SYNTAX_FIXES:
            cand = fix(working)
            if cand:
                working = cand
        if working == prev:
            break
    last = probe_file_url(working, timeout=timeout)
    if last.get("ok"):
        return working, last
    return raw, last


def test_file_url_cli(url: str) -> None:
    print("URL:", url)
    print("normalize_file_url:", normalize_file_url(url))
    print("probe 原始:", probe_file_url(url))
    fixed, last = normalize_file_url_with_probe(url)
    print("normalize+probe 结果:", fixed)
    print("probe 最终:", last)


if __name__ == "__main__":
    import sys

    u = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if u:
        test_file_url_cli(u)
    else:
        print("用法: python -m skill.function.file_url <url>")
