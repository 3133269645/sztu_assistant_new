# =============================================================================
# 测试者 — OpenAI tools 定义
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List


def get_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "run_skill_cmd",
                "description": "在 skill/ 下执行测试相关命令（py_compile、python -c 导入模块、运行小型自检脚本等）。",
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
                "description": "读取 runs 中的需求、计划、开发完成说明等。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "enum": ["requirement.md", "skill_plan.md", "dev_completion.md"],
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
                "description": "读取 skill/ 下某相对路径文件以核对实现。",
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
                "name": "write_acceptance",
                "description": "验收通过时写入 acceptance_report.md（测试步骤、结果、结论）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string"},
                    },
                    "required": ["content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_tuning",
                "description": "验收不通过时写入 tuning.md（具体问题与对开发者的修改建议）。",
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
