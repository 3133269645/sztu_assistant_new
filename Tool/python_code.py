# =============================================================================
# Python 代码执行：支持代码字符串或文件路径，带基础关键词过滤（仅作演示防护）
# 注意：exec() 在同一进程内执行，若代码能执行 pip（如 force_run 下用 subprocess），
# 会真实影响当前环境。日常安装依赖请由 Master 在报错时调用 run_pip 工具完成。
# =============================================================================

import io
import os
from contextlib import redirect_stdout, redirect_stderr
import traceback

from General_functions.utils import resolve_and_validate_path
from Tool.run_cmd import path_is_under_allowed_cmd_dirs

# 禁止的关键词，用于演示级安全过滤；生产环境需使用沙箱
FORBIDDEN_KEYWORDS = ["import os", "from os", "import subprocess", "subprocess.", "remove(", "rmdir(", "shutil"]


def execute_python_code(code_input: str, force_run: bool = False) -> str:
    """
    执行传入的 Python 代码或指定路径下的代码文件，捕获 stdout/stderr 并返回。
    若检测到敏感关键词且未设置 force_run，则拒绝执行并提示。
    本函数在同一进程内 exec()，不执行子进程；因此若在 force_run 下通过 subprocess 执行 pip，
    会真实影响当前环境。缺依赖时建议由 Master 使用 run_pip 安装后重试。
    """
    code = code_input.strip()

    resolved = resolve_and_validate_path(code_input, "file")
    if resolved is not None:
        if not path_is_under_allowed_cmd_dirs(resolved):
            return "【路径限制】该文件不在 Web「工具设置」允许的 CMD 工作目录内，无法按路径加载执行。"
        try:
            with open(resolved, "r", encoding="utf-8") as f:
                code = f.read()
        except Exception as e:
            return f"读取文件失败: {e}"

    if not force_run:
        found_keywords = [keyword for keyword in FORBIDDEN_KEYWORDS if keyword in code]
        if found_keywords:
            return (f"【安全拦截】检测到高风险关键词（{', '.join(found_keywords)}）。\n"
                    f"如确认无误，请明确要求'强制执行'。")

    stdout_capture = io.StringIO()
    stderr_capture = io.StringIO()

    try:
        with redirect_stdout(stdout_capture), redirect_stderr(stderr_capture):
            exec_globals = {"__name__": "__main__"}
            exec(code, exec_globals)
        
        output = stdout_capture.getvalue()
        errors = stderr_capture.getvalue()
        
        result = ""
        if output:
            result += f"【输出】:\n{output}\n"
        if errors:
            result += f"【错误】:\n{errors}\n"
        
        return result.strip() if result else "执行成功，无输出。"

    except Exception:
        return f"【异常】:\n{traceback.format_exc()}"

if __name__ == "__main__":
    # 测试代码
    # 1. 正常代码
    print(execute_python_code("print('Hello World')"))
    # 2. 敏感代码，未强制
    print(execute_python_code("import os; print(os.getcwd())"))
    # 3. 敏感代码，强制执行
    print(execute_python_code("import os; print(os.getcwd())", force_run=True))
