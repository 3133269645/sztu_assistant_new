# =============================================================================
# 开发者 — OpenAI tools 定义
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List


def get_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "run_skill_cmd",
                "description": "在 skill/ 下执行命令：创建目录、复制、用 type/type 查看、python -m py_compile 等；工作目录限制在 skill/。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "单条 shell 命令"},
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "读取相对 skill/ 路径的文件（安全校验路径）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "relative_path": {"type": "string", "description": "如 天气查询skill/use_manual.py"},
                    },
                    "required": ["relative_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "写入相对 skill/ 路径的文件（可创建目录）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "relative_path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["relative_path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_artifact",
                "description": "写入会话 runs 目录下的 dev_completion.md（开发完成说明与文件清单）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string", "description": "Markdown：实现说明、主要文件路径、自测步骤"},
                    },
                    "required": ["content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_run_artifact",
                "description": "读取 runs 中的需求、计划、调优反馈等。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "enum": ["requirement.md", "skill_plan.md", "tuning.md"],
                        },
                    },
                    "required": ["filename"],
                },
            },
        },
    ]
