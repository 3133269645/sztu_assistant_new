# =============================================================================
# 通用 CMD 工具：在限定目录下执行 shell 命令，支持创建文件等操作，带权限分离
# =============================================================================

import os
import re
import subprocess
import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# 项目根目录（Run.py 所在目录），用于解析相对路径
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 危险命令黑名单：仅拦截系统级操作。允许在允许目录内使用 cd、dir/ls、del、mkdir、rd 等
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
    """从配置读取允许的目录列表，并解析为绝对路径。"""
    try:
        from Config.config import ALLOWED_CMD_DIRS
        dirs = list(ALLOWED_CMD_DIRS)
    except Exception:
        dirs = ["data", "static/temp_docs", "static/temp_images", "captured_content"]
    allowed_abs = []
    for d in dirs:
        d = (d or "").strip()
        if not d:
            continue
        if os.path.isabs(d):
            allowed_abs.append(os.path.normpath(d))
        else:
            allowed_abs.append(os.path.normpath(os.path.join(PROJECT_ROOT, d)))
    return allowed_abs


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


def run_cmd(
    command: str,
    work_dir: Optional[str] = None,
    timeout_seconds: int = 30,
    shell: bool = True,
) -> Dict[str, Any]:
    """
    在指定工作目录下执行一条 shell/CMD 命令，仅允许在配置的目录及其子目录下执行。

    - command: 要执行的命令字符串（如 "echo hello", "mkdir sub", "type a.txt"）。
    - work_dir: 工作目录，必须位于 Config.config.ALLOWED_CMD_DIRS 所对应目录之下；
                若为 None，则使用第一个允许的目录作为工作目录。
    - timeout_seconds: 命令超时时间（秒）。
    - shell: 是否通过 shell 执行（Windows 下建议 True）。

    返回格式: {"success": bool, "stdout": str, "stderr": str, "returncode": int, "error": str?}
    """
    command = (command or "").strip()
    if not command:
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": "命令不能为空"}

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

    if not os.path.isdir(work_dir_abs):
        try:
            os.makedirs(work_dir_abs, exist_ok=True)
        except Exception as e:
            return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": f"无法创建工作目录: {e}"}

    logger.info("run_cmd 执行: command=%s, work_dir=%s", command[:100], work_dir_abs)
    try:
        result = subprocess.run(
            command,
            shell=shell,
            cwd=work_dir_abs,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            encoding="utf-8",
            errors="replace",
        )
        return {
            "success": result.returncode == 0,
            "stdout": (result.stdout or "").strip(),
            "stderr": (result.stderr or "").strip(),
            "returncode": result.returncode,
        }
    except subprocess.TimeoutExpired:
        logger.warning("run_cmd 超时: %s", command[:80])
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": f"命令执行超时（{timeout_seconds} 秒）"}
    except Exception as e:
        logger.exception("run_cmd 执行异常: %s", e)
        return {"success": False, "stdout": "", "stderr": "", "returncode": -1, "error": str(e)}


def get_allowed_dirs_for_agent() -> List[str]:
    """供 Agent 或前端查询当前允许的工作目录列表（相对或绝对路径）。"""
    return _get_allowed_base_dirs()
