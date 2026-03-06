# =============================================================================
# Pip 工具：在当前 Python 环境中执行 pip install / pip list，供 Master 在报错时自我修正依赖
# 执行结果会真实影响当前运行环境（安装的包对所有后续代码生效）
# =============================================================================

import subprocess
import sys
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)


def run_pip(
    action: str = "install",
    package: str = "",
    requirement_file: str = "",
    timeout_seconds: int = 120,
) -> Dict[str, Any]:
    """
    在当前 Python 环境中执行 pip 命令，用于安装缺失依赖或查看已安装包。
    会真实影响当前环境，安装后同一进程内后续的 execute_python_code 或子 Agent 可立即使用新包。

    - action: "install" 或 "list"。install 时需提供 package 或 requirement_file。
    - package: 要安装的包名，如 "requests"、"numpy"。
    - requirement_file: 可选，requirements.txt 路径，用于 pip install -r。
    - timeout_seconds: 超时时间，默认 120。

    返回: {"success": bool, "stdout": str, "stderr": str, "error": str?}
    """
    action = (action or "install").strip().lower()
    if action not in ("install", "list"):
        return {"success": False, "stdout": "", "stderr": "", "error": "action 仅支持 install 或 list"}

    if action == "install":
        if requirement_file and requirement_file.strip():
            cmd = [sys.executable, "-m", "pip", "install", "-r", requirement_file.strip()]
        elif package and package.strip():
            # 限制为包名，避免注入；简单过滤空格与非法字符
            pkg = package.strip().split()[0]
            if ";" in pkg or "&" in pkg or "|" in pkg or "\n" in pkg:
                return {"success": False, "stdout": "", "stderr": "", "error": "包名含非法字符"}
            cmd = [sys.executable, "-m", "pip", "install", pkg]
        else:
            return {"success": False, "stdout": "", "stderr": "", "error": "install 时需提供 package 或 requirement_file"}
    else:
        cmd = [sys.executable, "-m", "pip", "list"]

    logger.info("run_pip: %s", cmd)
    try:
        result = subprocess.run(
            cmd,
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
        }
    except subprocess.TimeoutExpired:
        return {"success": False, "stdout": "", "stderr": "", "error": f"pip 执行超时（{timeout_seconds} 秒）"}
    except Exception as e:
        logger.exception("run_pip 异常: %s", e)
        return {"success": False, "stdout": "", "stderr": "", "error": str(e)}
