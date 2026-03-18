# =============================================================================
# 通用 CMD 工具：在限定目录下执行 shell 命令，支持读写/编辑文件（含 py、json、txt 等），权限仅限当前工作区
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
    """返回项目根目录，允许在项目内的任何位置执行命令（用户要求放宽权限）。"""
    return [PROJECT_ROOT]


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
    在指定工作目录下执行一条 shell/CMD 命令。**权限仅限当前运行目录**（即 work_dir 必须在配置的允许目录内）。
    支持通过 shell 读写、编辑任意类型文件（如 .py、.json、.txt 等），与「文档」不同，此处为通用文件操作；
    所有涉及文件的路径均会被校验，不得超出当前工作目录（禁止 .. 逃逸）。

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

    # Windows 下 cmd 输出多为系统 OEM 编码（如 GBK），用 utf-8 会乱码；Linux 用 utf-8
    use_encoding = "gbk" if sys.platform == "win32" else "utf-8"
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=work_dir_abs,
            capture_output=True,
            text=False,
            timeout=timeout_seconds,
        )
        stdout_bytes = result.stdout or b""
        stderr_bytes = result.stderr or b""
        try:
            stdout_str = stdout_bytes.decode(use_encoding)
        except UnicodeDecodeError:
            stdout_str = stdout_bytes.decode(use_encoding, errors="replace")
        try:
            stderr_str = stderr_bytes.decode(use_encoding)
        except UnicodeDecodeError:
            stderr_str = stderr_bytes.decode(use_encoding, errors="replace")
        return {
            "success": result.returncode == 0,
            "stdout": stdout_str.strip(),
            "stderr": stderr_str.strip(),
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
    skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv"}
    lines: List[str] = []

    def add_dir(dir_path: str, prefix: str) -> None:
        try:
            entries = sorted(os.listdir(dir_path))
        except (PermissionError, OSError):
            return
        dirs_only = [
            e for e in entries
            if os.path.isdir(os.path.join(dir_path, e)) and e not in skip_dirs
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
    return {
        "success": True,
        "tree": tree_md,
        "message": "仅包含文件夹，不含具体文件名。找具体文件时：先据此定位可能目录，再进入目录用 run_cmd/list_documents 查看并判断。**重要**：当你成功找到目标文件并回复用户或步骤结果时，必须写明完整文件路径（如 web/static/temp_docs/日记模板.docx），勿只写「已找到《xx》」，以便后续步骤或用户直接使用。",
    }


def get_allowed_dirs_for_agent() -> List[str]:
    """供 Agent 或前端查询当前允许的工作目录列表（相对或绝对路径）。"""
    return _get_allowed_base_dirs()
