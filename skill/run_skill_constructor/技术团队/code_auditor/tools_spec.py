# =============================================================================
# 代码审计者 — OpenAI tools 定义
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List


def get_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "run_skill_cmd",
                "description": "在 skill/ 下执行只读或检查类命令（py_compile、python -c 导入、搜索关键字等）；禁止写入业务代码。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string"},
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_run_artifact",
                "description": "读取 runs 中的需求、计划、开发说明、验收报告等。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "enum": [
                                "requirement.md",
                                "skill_plan.md",
                                "dev_completion.md",
                                "acceptance_report.md",
                                "tuning.md",
                            ],
                        },
                    },
                    "required": ["filename"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "读取 skill/ 下某相对路径文件以审查实现。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "relative_path": {"type": "string"},
                    },
                    "required": ["relative_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_code_audit",
                "description": "写入 code_audit_report.md（审计范围、发现项、严重级别、结论）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string"},
                    },
                    "required": ["content"],
                },
            },
        },
    ]
