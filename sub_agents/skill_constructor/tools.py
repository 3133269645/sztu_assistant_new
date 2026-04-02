# =============================================================================
# Skill 构建子 Agent — 工具定义与注册表
# =============================================================================

from __future__ import annotations

from sub_agents.skill_constructor.skill_tools import (
    submit_skill_build_to_product,
    run_skill_constructor_pipeline,
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "submit_skill_build_to_product",
            "description": (
                "【产品者唯一入口】提交 Skill 构建任务；内部完成 产品→开发→测试→代码审计→终稿，"
                "写入 skill/run_skill_constructor/runs/<id>/。task 写清能力、入口、配置；"
                "若需求已在仓库内某路径，把相对项目根路径填入 requirement_paths。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {
                        "type": "string",
                        "description": "Skill 构建需求说明（必填）。可包含对已有文件的引用说明。",
                    },
                    "requirement_paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选。相对项目根的文件或目录路径列表。",
                    },
                },
                "required": ["task"],
            },
        },
    },
]

FUNCTION_REGISTRY = {
    "submit_skill_build_to_product": submit_skill_build_to_product,
    "run_skill_constructor_pipeline": run_skill_constructor_pipeline,
}
