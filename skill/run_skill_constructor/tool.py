# =============================================================================
# 本 Skill 的工具定义：Master 进入后仅见「产品者」唯一接口 submit_skill_build_to_product
# （内部仍调用 runner 完整闭环；run_skill_constructor 键保留作旧会话兼容）
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# 与 use_manual.py 中 name 一致，供网页 Skill 设置合并 user_config
SKILL_ID = "run_skill_constructor"


def submit_skill_build_to_product(
    task: str,
    requirement_paths: Optional[List[str]] = None,
    *,
    on_event: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    向产品者提交构建任务：内部依次调度产品→开发→测试→代码审计→产品终稿，返回 dict。
    字段通常包括：success, run_id, run_dir, final_report_path, status（success|partial|failed）,
    error（失败时）, registered_skill_id（成功且已自动注册启用时）。
    """
    from skill.run_skill_constructor.runner import run_skill_constructor as _execute

    from General_functions.utils import get_project_root

    proj = Path(get_project_root()).resolve()
    req = None
    if requirement_paths:
        ps = [proj / p.strip() for p in requirement_paths if p and str(p).strip()]
        if len(ps) == 1:
            req = ps[0]
        elif len(ps) > 1:
            req = ps
    return _execute(
        requirement=req,
        requirement_text=(task or "").strip() or None,
        on_event=on_event,
    )


# 旧工具名兼容（续传会话、历史 tool_calls）
run_skill_constructor = submit_skill_build_to_product

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "submit_skill_build_to_product",
            "description": (
                "【产品者唯一入口】提交 Skill 构建需求；由产品在内部组织开发/测试/代码审计直至终稿，"
                "一次性返回 JSON：success、run_id、run_dir、final_report_path、status、registered_skill_id（如有）、error（如有）。"
                "新 Skill 代码仅写在 skill/ 下。必须提供 task；有网页上传目录时把相对项目根路径填入 requirement_paths。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {
                        "type": "string",
                        "description": "需求说明（中文）：合并用户原话，缺省细节由内部流水线自行补齐，不要在 task 里要求用户再选 A/B。",
                    },
                    "requirement_paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "可选。相对项目根的路径列表，如 skill/run_skill_constructor/pending/abc123/",
                    },
                },
                "required": ["task"],
            },
        },
    },
]

FUNCTION_REGISTRY = {
    "submit_skill_build_to_product": submit_skill_build_to_product,
    "run_skill_constructor": submit_skill_build_to_product,
}
