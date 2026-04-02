# =============================================================================
# 产品者 — OpenAI tools 定义
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List


def get_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "read_skill_standard",
                "description": "读取项目 skill/skill_standard.md 中的 Skill 编写规范全文。",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_skill_standard",
                "description": "覆盖写入 skill/skill_standard.md。规范须长期稳定，仅在明显更优架构/更高级规范确有必要时更新。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "content": {"type": "string", "description": "完整 Markdown 正文"},
                    },
                    "required": ["content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_existing_skills",
                "description": "列出 skill/ 下已有业务 Skill（含 use_manual+tool），用于判断能否复用；不含 function、run_skill_constructor。",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_skill_cmd",
                "description": (
                    "在 skill/ 工作区执行一条命令（列目录、读代码等），用于了解现有 Skill 架构与是否可复用；"
                    "勿用其写入本会话 runs 下产物。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "单条命令，如 dir /b、type 子目录\\use_manual.py"},
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_artifact",
                "description": "写入当前会话 runs 目录下的白名单文件（skill_plan.md 或 final_skill_report.md）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {
                            "type": "string",
                            "enum": ["skill_plan.md", "final_skill_report.md"],
                            "description": "允许的文件名",
                        },
                        "content": {"type": "string", "description": "Markdown 正文"},
                    },
                    "required": ["filename", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_run_artifact",
                "description": "读取当前会话 runs 目录下已有产物（只读，用于写终稿时参考）。",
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
                                "code_audit_report.md",
                            ],
                        },
                    },
                    "required": ["filename"],
                },
            },
        },
    ]
