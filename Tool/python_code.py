import sys
import io
import os
from contextlib import redirect_stdout, redirect_stderr
import traceback

# 极其基础的安全检查（仅作为 Demo 防护，生产环境严禁使用 exec）
# 允许 math, datetime 等常用库，但禁止 os, subprocess 等系统级操作
FORBIDDEN_KEYWORDS = ["import os", "from os", "import subprocess", "subprocess.", "remove(", "rmdir(", "shutil"]

def execute_python_code(code_input: str, force_run: bool = False) -> str:
    """
    执行 Python 代码。
    注意：这是演示环境，生产环境请务必使用沙箱隔离。
    """
    code = code_input.strip()

    # 1. 简单判断是否为文件路径
    if os.path.exists(code_input) and os.path.isfile(code_input):
        try:
            with open(code_input, 'r', encoding='utf-8') as f:
                code = f.read()
        except Exception as e:
            return f"读取文件失败: {e}"

    # 2. 基础安全检查 (仅作演示)
    if not force_run:
        found_keywords = [keyword for keyword in FORBIDDEN_KEYWORDS if keyword in code]
        if found_keywords:
            return (f"【安全拦截】检测到高风险关键词（{', '.join(found_keywords)}）。\n"
                    f"如确认无误，请明确要求'强制执行'。")

    # 3. 捕获输出并执行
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
