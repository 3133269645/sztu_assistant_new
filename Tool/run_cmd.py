# =============================================================================
# 通用 CMD 工具：在允许目录下执行 shell（文件读写、环境探测、脚本等）；路径与安全校验见实现
# =============================================================================

import os
import re
import sys
import subprocess
import logging
from typing import Dict, List, Any, Optional

from General_functions.utils import get_project_root

logger = logging.getLogger(__name__)

PROJECT_ROOT = get_project_root()

# 扫描目录树时忽略的文件夹名（与 get_workspace_folder_tree 一致）
SKIP_PROJECT_TREE_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".idea",
    ".pytest_cache",
    ".mypy_cache",
    ".npm",
    ".cursor",
}

# 危险命令黑名单：仅拦截系统级操作。允许在允许目录内读写文件、dir/ls、mkdir、copy/move 等
FORBIDDEN_PATTERNS = [
    r"\bformat\s+",           # format 磁盘
    r"\bchkdsk\s+/[fp]",      # chkdsk 修复
    r"\bdiskpart\b",          # diskpart
    r"\breg\s+(add|delete)",  # 注册表
    r"\bnet\s+user\s+",       # 用户管理
    r"\bnet\s+localgroup\s+", # 用户组
    r"\bshutdown\s+",         # 关机
    r"\bwmic\s+",             # wmic 系统命令
]


def _get_allowed_base_dirs() -> List[str]:
    """
    根据 Config.ALLOWED_CMD_DIRS（Web 工具设置）解析为绝对路径列表；须位于项目根下。
    若配置为空或全部无效，则回退为仅项目根目录。
    """
    try:
        import Config.config as cfg

        cfg.load_overrides()
        raw = getattr(cfg, "ALLOWED_CMD_DIRS", None)
    except Exception:
        raw = []
    if raw is None:
        raw = []
    if isinstance(raw, str):
        raw = [s.strip() for s in raw.split(",") if s.strip()]
    pr = os.path.normpath(PROJECT_ROOT)
    out: List[str] = []
    for item in raw:
        item = (item or "").strip().replace("\\", "/")
        if item in (".", "", "./"):
            out.append(pr)
            continue
        if not item:
            continue
        abs_p = os.path.normpath(item if os.path.isabs(item) else os.path.join(pr, item))
        if not _is_path_under(abs_p, pr):
            logger.warning("ALLOWED_CMD_DIRS 不在项目根下，已忽略: %s", item)
            continue
        if os.path.isdir(abs_p):
            out.append(abs_p)
        else:
            logger.warning("ALLOWED_CMD_DIRS 路径不存在，已忽略: %s -> %s", item, abs_p)
    if not out:
        out = [pr]
    seen = set()
    deduped: List[str] = []
    for p in out:
        k = os.path.normcase(os.path.normpath(p))
        if k not in seen:
            seen.add(k)
            deduped.append(p)
    return deduped


def _is_path_under(path: str, base_dir: str) -> bool:
    """判断 path 解析后的绝对路径是否在 base_dir 之下（禁止 .. 逃逸）。"""
    if not path or not base_dir:
        return False
    base_norm = os.path.normpath(base_dir)
    abs_path = os.path.normpath(os.path.abspath(path))
    try:
        common = os.path.commonpath([abs_path, base_norm])
        return common == base_norm
    except ValueError:
        return False


def _extract_file_paths_from_command(command: str, work_dir_abs: str) -> List[str]:
    """
    从 shell 命令中提取可能参与读写的文件路径（重定向、type/cat/copy/move 等），
    用于校验不逃逸出 work_dir。返回需校验的路径列表（已按空格/引号粗略拆分）。
    """
    paths: List[str] = []
    # 重定向: > file, >> file, < file（支持 >"path with space"）
    for m in re.finditer(r'(?:^|\s)(>>?|<?)\s*["\']?([^\s"\']+)["\']?', command):
        paths.append(m.group(2).strip())
    # type/cat/copy/move/cp/mv 后的参数（简单按空格分，取下一个 token）
    for pattern, n_args in [
        (r'\btype\s+([^\s&|;]+)', 1),
        (r'\bcat\s+([^\s&|;]+)', 1),
        (r'\bcopy\s+([^\s&|;]+)\s+([^\s&|;]+)', 2),
        (r'\bmove\s+([^\s&|;]+)\s+([^\s&|;]+)', 2),
        (r'\bcp\s+([^\s&|;]+)\s+([^\s&|;]+)', 2),
        (r'\bmv\s+([^\s&|;]+)\s+([^\s&|;]+)', 2),
    ]:
        for m in re.finditer(pattern, command, re.IGNORECASE):
            for i in range(1, n_args + 1):
                try:
                    paths.append(m.group(i).strip().strip('"\''))
                except IndexError:
                    pass
    # cd 的目标路径（支持 "cd xxx" 与 "cd /d xxx"），用于校验不逃逸
    for m in re.finditer(r'\bcd\s+(?:/d\s+)?["\']?([^\s&|;"\']+)["\']?', command, re.IGNORECASE):
        paths.append(m.group(1).strip().strip('"\''))
    # 去重，并解析相对 work_dir 的路径；排除形如选项的参数（/x、-x）避免将 dir /s 等误判为路径
    result = []
    for p in paths:
        p = p.strip().strip('"\'')
        if not p or p in ('con', 'nul', 'prn'):
            continue
        if p.startswith("/") or p.startswith("-"):
            continue
        resolved = os.path.normpath(os.path.join(work_dir_abs, p))
        result.append(resolved)
    return result


def _decompose_cd_chain(
    command: str,
    work_dir_abs: str,
    allowed_dirs: List[str],
) -> tuple:
    """
    若 command 以 'cd path && rest' 或 'cd path & rest' 开头，则分解为等效的 (最终 work_dir_abs, 剩余 command)。
    支持多级 cd（如 cd a && cd b && dir /b）。返回 (final_work_dir_abs, final_command)；
    若路径逃逸则返回 (None, None)。
    """
    rest = command.strip()
    current = work_dir_abs
    while rest:
        # 匹配 cd path && rest 或 cd path & rest（Windows 下 cd /d path 也支持）
        m = re.match(
            r"^\s*cd\s+(?:/d\s+)?[\"\']?([^\s&|;\"\']+)[\"\']?\s+[&]+\s+(.+)$",
            rest,
            re.IGNORECASE | re.DOTALL,
        )
        if not m:
            break
        path_part = m.group(1).strip().strip("'\"")
        rest = m.group(2).strip()
        if path_part in ("", "."):
            continue
        new_abs = os.path.normpath(os.path.join(current, path_part))
        if not _is_path_under_allowed(new_abs, allowed_dirs):
            logger.warning("run_cmd 分解 cd 时路径逃逸: %s -> %s", path_part, new_abs)
            return (None, None)
        current = new_abs
    return (current, rest)


def _validate_command_paths(command: str, work_dir_abs: str) -> Optional[str]:
    """若命令中涉及的文件路径有逃逸出 work_dir 的则返回错误原因，否则返回 None。"""
    paths = _extract_file_paths_from_command(command, work_dir_abs)
    for p in paths:
        if not _is_path_under(p, work_dir_abs):
            return f"命令中涉及的文件路径不允许超出当前工作目录: {p}"
    return None


def _is_path_under_allowed(path: str, allowed_dirs: List[str]) -> bool:
    """判断 path 的规范绝对路径是否位于任一允许目录之下。"""
    if not path or not path.strip():
        return False
    abs_path = os.path.normpath(os.path.abspath(path))
    for base in allowed_dirs:
        base_norm = os.path.normpath(base)
        try:
            common = os.path.commonpath([abs_path, base_norm])
            if common == base_norm or abs_path == base_norm:
                return True
        except ValueError:
            continue
    return False


def _is_command_forbidden(command: str) -> Optional[str]:
    """若命令命中黑名单则返回命中原因，否则返回 None。"""
    cmd_lower = command.strip().lower()
    for pattern in FORBIDDEN_PATTERNS:
        if re.search(pattern, cmd_lower, re.IGNORECASE):
            return f"命令命中安全黑名单: {pattern.strip()}"
    return None


def _decode_subprocess_bytes(data: bytes) -> tuple[str, str]:
    """
    解码子进程捕获的原始字节。
    Windows：Python 子进程管道常为 UTF-8；cmd.exe 内置命令多为 GBK/cp936。
    顺序：utf-8 严格 → gbk 严格 → utf-8 replace → gbk replace，避免 UTF-8 中文被误用 GBK 解码成乱码。
    非 Windows：固定 utf-8。
    """
    if not data:
        return "", "empty"
    if sys.platform != "win32":
        return data.decode("utf-8", errors="replace").strip(), "utf-8"
    for enc, err in (
        ("utf-8", "strict"),
        ("gbk", "strict"),
        ("utf-8", "replace"),
        ("gbk", "replace"),
    ):
        try:
            return data.decode(enc, errors=err).strip(), enc + ("" if err == "strict" else "+replace")
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace").strip(), "latin-1"


def _translate_command_for_windows(command: str) -> str:
    """在 Windows 下将常见 Linux 命令转为 CMD 等价命令，避免「不是内部或外部命令」报错。
    同时确保 dir 不会只显示文件：若含有 /a-d（仅文件），改为 /a（显示全部，含文件夹）。
    """
    if sys.platform != "win32":
        return command
    parts = command.strip().split(maxsplit=1)
    if not parts:
        return command
    exe = parts[0].lower()
    args = parts[1].strip() if len(parts) > 1 else ""
    if exe == "ls":
        out = f"dir {args}".strip() or "dir"
    elif exe == "cp":
        out = f"copy {args}".strip()
    elif exe == "mv":
        out = f"move {args}".strip()
    elif exe == "rm":
        out = f"del {args}".strip()
    elif exe == "cat":
        out = f"type {args}".strip()
    else:
        out = f"{exe} {args}".strip() if args else exe
    # 若为 dir 且参数中含 /a-d（只显示文件、不显示目录），改为 /a 以同时显示文件夹
    if out.lower().startswith("dir") and re.search(r"/a-d\b", out, re.IGNORECASE):
        out = re.sub(r"/a-d\b", "/a", out, flags=re.IGNORECASE)
    return out


def run_cmd(
    command: str,
    work_dir: Optional[str] = None,
    timeout_seconds: int = 30,
    shell: bool = True,
) -> Dict[str, Any]:
    """
    在指定工作目录下执行一条 shell/CMD 命令（通用终端：文件操作、环境探测、脚本等）。
    work_dir 须在配置的允许目录内；涉及文件路径时会校验不超出工作目录（禁止 .. 逃逸）。
    支持通过 shell 读写、编辑任意类型文件（如 .py、.json、.txt 等），与「文档」工具不同，此处为通用文件与命令能力。

    - command: 要执行的命令（如 echo hello、mkdir sub、type a.txt、cd static && dir /b、copy a b、move a b）。支持用 && 或 & 串联多条（如 cd 子目录 && dir /b），其中 cd 的目标路径会被校验，不得超出工作目录。
    - work_dir: 工作目录，必须位于 Config.config.ALLOWED_CMD_DIRS 所对应目录之下；若为 None 则使用第一个允许目录。
    - timeout_seconds: 命令超时时间（秒）。
    - shell: 是否通过 shell 执行（Windows 下建议 True）。

    返回格式: {"success": bool, "stdout": str, "stderr": str, "returncode": int, "error": str?}
    """
    command = (command or "").strip()
    if not command:
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": "命令不能为空"}

    # 先做 Windows 命令转换，后续路径校验和执行都用转换后的命令
    command = _translate_command_for_windows(command)

    forbidden_reason = _is_command_forbidden(command)
    if forbidden_reason:
        logger.warning("run_cmd 安全拦截: %s", forbidden_reason)
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": forbidden_reason}

    allowed_dirs = _get_allowed_base_dirs()
    if not allowed_dirs:
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": "未配置允许的目录 (ALLOWED_CMD_DIRS)"}

    if work_dir is None or (isinstance(work_dir, str) and not work_dir.strip()):
        work_dir = allowed_dirs[0]
    else:
        work_dir = work_dir.strip()

    work_dir_abs = os.path.normpath(os.path.abspath(os.path.join(PROJECT_ROOT, work_dir) if not os.path.isabs(work_dir) else work_dir))
    if not _is_path_under_allowed(work_dir_abs, allowed_dirs):
        logger.warning("run_cmd 工作目录不在允许列表内: %s", work_dir_abs)
        return {
            "success": False,
            "stdout": "",
            "stderr": "",
            "returncode": -1,
            "error": f"工作目录不在允许范围内。允许的目录为: {allowed_dirs}",
        }

    # 分解 "cd path && ..." 为等效的 work_dir + 剩余命令，便于直接设置 cwd 执行
    work_dir_abs, command = _decompose_cd_chain(command, work_dir_abs, allowed_dirs)
    if work_dir_abs is None:
        return {
            "success": False,
            "stdout": "",
            "stderr": "",
            "returncode": -1,
            "error": "命令中 cd 的目标路径不允许超出工作区",
        }
    # 分解后的剩余命令再做一次 Windows 别名转换（如 cd x && ls -> 剩余为 ls -> dir）
    command = _translate_command_for_windows(command)
    if not (command or "").strip():
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": "命令在分解 cd 后无剩余可执行内容"}

    if not os.path.isdir(work_dir_abs):
        try:
            os.makedirs(work_dir_abs, exist_ok=True)
        except Exception as e:
            return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": f"无法创建工作目录: {e}"}

    path_error = _validate_command_paths(command, work_dir_abs)
    if path_error:
        logger.warning("run_cmd 路径校验不通过: %s", path_error)
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": path_error}

    logger.info("run_cmd 执行: command=%s, work_dir=%s", command[:100], work_dir_abs)

    run_env = os.environ.copy()
    if sys.platform == "win32":
        # 使 Python 子进程尽量以 UTF-8 写 stdout，与 _decode_subprocess_bytes 优先 UTF-8 一致
        run_env.setdefault("PYTHONUTF8", "1")
        run_env.setdefault("PYTHONIOENCODING", "utf-8")

    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=work_dir_abs,
            capture_output=True,
            text=False,
            timeout=timeout_seconds,
            env=run_env,
        )
        stdout_bytes = result.stdout or b""
        stderr_bytes = result.stderr or b""
        stdout_str, enc_out = _decode_subprocess_bytes(stdout_bytes)
        stderr_str, enc_err = _decode_subprocess_bytes(stderr_bytes)
        if sys.platform == "win32":
            logger.debug("run_cmd 解码: stdout=%s stderr=%s", enc_out, enc_err)
        return {
            "success": result.returncode == 0,
            "stdout": stdout_str,
            "stderr": stderr_str,
            "returncode": result.returncode,
        }
    except subprocess.TimeoutExpired:
        logger.warning("run_cmd 超时: %s", command[:80])
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": f"命令执行超时（{timeout_seconds} 秒）"}
    except Exception as e:
        logger.exception("run_cmd 执行异常: %s", e)
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": str(e)}


def get_workspace_folder_tree() -> Dict[str, Any]:
    """
    动态扫描工作区（项目根）下所有文件夹，返回仅包含目录的树形简介（Markdown），不含文件。
    供查找文件前先获取整体结构，再针对具体目录使用 run_cmd / list_documents。
    """
    root = PROJECT_ROOT
    lines: List[str] = []

    def add_dir(dir_path: str, prefix: str) -> None:
        try:
            entries = sorted(os.listdir(dir_path))
        except (PermissionError, OSError):
            return
        dirs_only = [
            e
            for e in entries
            if os.path.isdir(os.path.join(dir_path, e)) and e not in SKIP_PROJECT_TREE_DIRS
        ]
        for i, name in enumerate(dirs_only):
            is_last = i == len(dirs_only) - 1
            connector = "└── " if is_last else "├── "
            lines.append(prefix + connector + name + "/")
            subpath = os.path.join(dir_path, name)
            ext = "    " if is_last else "│   "
            add_dir(subpath, prefix + ext)

    base_name = os.path.basename(root) or "workspace"
    lines.append(base_name + "/")
    add_dir(root, "")
    tree_md = "\n".join(lines)
    base_msg = (
        "仅包含文件夹，不含具体文件名；你可据此自行决定如何用 run_cmd / list_documents 下钻。"
        "涉及产出文件时，在回复中给出**相对项目根的正确完整路径**（或经本站的合法下载 URL），勿写磁盘绝对路径。"
        "若后续 run_cmd 报工作目录不允许，再换路径或请用户在「工具设置」中调整允许目录。"
    )
    return {
        "success": True,
        "tree": tree_md,
        "message": base_msg,
    }


def scan_project_folder_tree(max_depth: int = 48) -> Dict[str, Any]:
    """
    扫描项目根下仅文件夹的树结构（不含文件名），供 Web 工具设置等展示。
    返回嵌套 dict：name, rel_path（posix，根为 ""）, children。
    """
    root = os.path.normpath(PROJECT_ROOT)
    base_name = os.path.basename(root) or "project"

    def walk(rel: str, depth: int) -> Dict[str, Any]:
        abs_path = os.path.join(root, rel) if rel else root
        name = base_name if not rel else os.path.basename(abs_path)
        node: Dict[str, Any] = {
            "name": name,
            "rel_path": rel.replace("\\", "/") if rel else "",
            "children": [],
        }
        if depth >= max_depth:
            return node
        try:
            entries = sorted(os.listdir(abs_path))
        except (OSError, PermissionError):
            return node
        for e in entries:
            if e in SKIP_PROJECT_TREE_DIRS:
                continue
            sub_abs = os.path.join(abs_path, e)
            if not os.path.isdir(sub_abs):
                continue
            sub_rel = f"{rel}/{e}".replace("\\", "/") if rel else e
            node["children"].append(walk(sub_rel, depth + 1))
        return node

    return {"success": True, "root_name": base_name, "tree": walk("", 0)}


def get_allowed_cmd_dirs_relative() -> List[str]:
    """当前 ALLOWED_CMD_DIRS 对应的相对项目根路径；项目根为 \".\"。"""
    bases = _get_allowed_base_dirs()
    pr = os.path.normpath(PROJECT_ROOT)
    out: List[str] = []
    for b in bases:
        b = os.path.normpath(b)
        if b == pr:
            out.append(".")
        else:
            try:
                out.append(os.path.relpath(b, pr).replace("\\", "/"))
            except ValueError:
                continue
    seen = set()
    deduped: List[str] = []
    for r in out:
        if r not in seen:
            seen.add(r)
            deduped.append(r)
    return deduped


def get_allowed_workspace_hint_text() -> str:
    """注入 Master 系统提示「允许的工作区」段落：不列举具体文件夹名，避免限制模型自主规划。"""
    pr_name = os.path.basename(os.path.normpath(PROJECT_ROOT)) or "project"
    return (
        f"项目根为「{pr_name}」。`run_cmd` 是你在允许范围内的通用终端：探环境、装查依赖、读写与整理文件均可按需使用；"
        "服务端对「允许目录」有配置，**仅当**工具明确报越界时再换工作目录或请用户调整「工具设置」。"
        "需要鸟瞰文件夹结构时可调用 get_workspace_folder_tree。产出文件时给出相对项目根的**正确完整路径**（或完整下载 URL），勿只写文件名。"
    )


def get_allowed_dirs_for_agent() -> List[str]:
    """供 Agent 或前端查询当前允许的工作目录列表（绝对路径，由 ALLOWED_CMD_DIRS 解析）。"""
    return _get_allowed_base_dirs()


def path_is_under_allowed_cmd_dirs(path_abs: str) -> bool:
    """判断绝对路径是否落在当前 ALLOWED_CMD_DIRS 的任一允许根之下（供 doc_assistant 等与 run_cmd 对齐）。"""
    if not path_abs or not str(path_abs).strip():
        return False
    ap = os.path.normpath(os.path.abspath(path_abs))
    return _is_path_under_allowed(ap, _get_allowed_base_dirs())
