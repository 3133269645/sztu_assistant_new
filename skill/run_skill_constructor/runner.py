# =============================================================================
# Skill 构建编排：产品者 → 开发者 ↔ 测试者 → 代码审计者 → 产品者终稿
#
# 产品者：需求书 requirement.md、skill_plan、final_skill_report；skill_standard 读写；
#         skill/ 内扫描与复用/新建判断（run_skill_cmd）。
# 开发者：仅在 skill/ 落地代码与配置；dev_completion.md（完成情况与文件说明）。
# 测试者：run_skill_cmd 功能测试；acceptance_report 或 tuning（与开发循环直至验收）。
# 代码审计者（技术团队 · 测试下游）：验收通过后审查 skill/ 实现，产出 code_audit_report.md。
# =============================================================================

from __future__ import annotations

import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from skill.function.agent_loop import run_tool_agent
from skill.function.constants import (
    ACCEPTANCE_MD,
    CODE_AUDIT_REPORT_MD,
    DEV_COMPLETION_MD,
    FINAL_SKILL_REPORT_MD,
    REQUIREMENT_MD,
    SKILL_PLAN_MD,
    TUNING_MD,
)
from skill.function.input_resolve import resolve_requirement_input
from skill.function.llm_client import sanitize_tool_name
from skill.function.paths import ensure_runs_root, run_dir as run_dir_for
from skill.built_skill_register import guess_skill_package_dir, register_built_skill_enabled

logger = logging.getLogger(__name__)

_MAX_USER_CHARS = 24_000


def _sanitize_registry(reg: Dict[str, Any]) -> Dict[str, Any]:
    return {sanitize_tool_name(k): v for k, v in reg.items()}


def _clip(s: str) -> str:
    s = s or ""
    if len(s) <= _MAX_USER_CHARS:
        return s
    return s[:_MAX_USER_CHARS] + "\n\n…（已截断）"


def _read_text_file(path: Path, limit: int = 12_000) -> str:
    if not path.is_file():
        return ""
    try:
        t = path.read_text(encoding="utf-8", errors="replace")
        if len(t) > limit:
            return t[:limit] + "\n\n…（已截断）"
        return t
    except OSError:
        return ""


def _build_dev_user_message(
    rd: Path,
    iteration_index: int,
    max_iter: int,
    merged_clip: str,
    *,
    stagnation_warning: bool,
) -> str:
    """每轮注入测试反馈与上一版开发说明，避免与首轮相同的静态 prompt 导致死循环。"""
    tuning = _read_text_file(rd / TUNING_MD, 10_000)
    dev_prev = _read_text_file(rd / DEV_COMPLETION_MD, 8_000)
    plan_excerpt = _read_text_file(rd / SKILL_PLAN_MD, 6_000)
    req_excerpt = _read_text_file(rd / REQUIREMENT_MD, 5_000)
    extra = ""
    if stagnation_warning:
        extra = (
            "\n\n【编排器警告】检测到本轮 tuning.md 与上一轮**内容相同**。"
            "你必须**实质性修改** skill/ 下代码或配置，并在 dev_completion.md 中写明**与上一轮的具体差异**；禁止重复相同修改。\n"
        )
    return (
        "【角色交接】以下各「---」分隔的 Markdown 块为上游交付**正文**，与 runs 内同名文件一致；"
        "默认以本消息为准，仅在核对路径或一致性时再调用 read_run_artifact / read_file。\n\n"
        f"【轮次】第 {iteration_index + 1} / {max_iter} 轮开发（仅此轮有效，勿复制首轮措辞）。\n"
        f"【会话目录】{rd}\n\n"
        "【职责】只依据 **requirement.md** 与 **skill_plan.md** 在 skill/ 下实现；"
        "先读下方「测试反馈 tuning.md」再动手；无有效反馈时仍须对照 skill_plan 自检。\n"
        f"{extra}"
        "\n---\n【requirement.md 节选】\n"
        f"{req_excerpt or '（空）'}\n"
        "\n---\n【skill_plan.md 节选】\n"
        f"{plan_excerpt or '（空）'}\n"
        "\n---\n【测试反馈 tuning.md 全文】（不通过时必读；通过验收后可能仍为空）\n"
        f"{tuning or '（尚无或为空）'}\n"
        "\n---\n【上一版 dev_completion.md】（请在本轮更新为最新实现说明）\n"
        f"{dev_prev or '（尚无）'}\n"
        "\n---\n【原始需求合并节选】\n"
        f"{merged_clip}\n"
    )


def _build_test_user_message(
    rd: Path,
    iteration_index: int,
    merged_clip: str,
) -> str:
    dev_excerpt = _read_text_file(rd / DEV_COMPLETION_MD, 10_000)
    plan_excerpt = _read_text_file(rd / SKILL_PLAN_MD, 5_000)
    req_excerpt = _read_text_file(rd / REQUIREMENT_MD, 4_000)
    prev_tuning = _read_text_file(rd / TUNING_MD, 4_000)
    return (
        "【角色交接】以下各块为需求/计划/开发说明的**内嵌正文**（与磁盘一致）；"
        "以本消息为首要依据，read 工具仅用于抽查源码或核对路径。\n\n"
        f"【第 {iteration_index + 1} 轮测试】你必须基于**本轮**实际运行命令的结果写 acceptance 或 tuning，"
        "禁止复制上一轮文字或臆造相同输出。\n"
        f"【会话目录】{rd}\n\n"
        "【通过】write_acceptance；**不通过** write_tuning，且 tuning 首行必须含 "
        f"`# 第{iteration_index + 1}轮测试` 与**本轮新发现**的问题（命令、现象、期望）。\n\n"
        "---\n【requirement.md 节选】\n"
        f"{req_excerpt or '（空）'}\n"
        "\n---\n【skill_plan.md 节选】\n"
        f"{plan_excerpt or '（空）'}\n"
        "\n---\n【dev_completion.md】\n"
        f"{dev_excerpt or '（空）'}\n"
        "\n---\n【上一轮 tuning.md 摘要】（勿重复相同结论；若为空则忽略）\n"
        f"{_clip(prev_tuning)[:2000] if prev_tuning else '（无）'}\n"
        "\n---\n【需求合并节选】\n"
        f"{merged_clip}\n"
    )


def _build_code_audit_user_message(rd: Path, merged_clip: str) -> str:
    """测试验收通过后交给代码审计；内嵌上游正文，便于模型少依赖磁盘。"""
    req_excerpt = _read_text_file(rd / REQUIREMENT_MD, 5_000)
    plan_excerpt = _read_text_file(rd / SKILL_PLAN_MD, 5_000)
    dev_excerpt = _read_text_file(rd / DEV_COMPLETION_MD, 8_000)
    acc_excerpt = _read_text_file(rd / ACCEPTANCE_MD, 6_000)
    return (
        "【角色交接】以下各块为需求/计划/开发/验收的**内嵌正文**（与 runs 内文件一致）；"
        "以本消息为首要依据，read 工具用于通读 skill/ 下源码。\n\n"
        "【职责】功能测试**已通过**（acceptance_report.md 已存在）。"
        "请对目标 Skill 在 skill/ 下的实现做**静态代码审计**，并调用 **write_code_audit** 写入 **code_audit_report.md**；"
        "**禁止**修改 skill/ 内业务代码。\n\n"
        f"【会话目录】{rd}\n\n"
        "---\n【requirement.md 节选】\n"
        f"{req_excerpt or '（空）'}\n"
        "\n---\n【skill_plan.md 节选】\n"
        f"{plan_excerpt or '（空）'}\n"
        "\n---\n【dev_completion.md 节选】\n"
        f"{dev_excerpt or '（空）'}\n"
        "\n---\n【acceptance_report.md 节选】\n"
        f"{acc_excerpt or '（空）'}\n"
        "\n---\n【需求合并节选】\n"
        f"{merged_clip}\n"
    )


def _cleanup_skill_tests_after_success(rd: Path) -> None:
    """验收通过后删除目标 Skill 下 tests/（仅当路径解析成功且位于 skill/ 下）。"""
    pkg = guess_skill_package_dir(rd)
    if pkg is None:
        logger.info("run_skill_constructor：未解析到 Skill 子目录，跳过 tests 清理")
        return
    tests_dir = pkg / "tests"
    if not tests_dir.is_dir():
        logger.info("run_skill_constructor：无 tests 目录，跳过清理: %s", tests_dir)
        return
    try:
        shutil.rmtree(tests_dir)
        logger.info("run_skill_constructor：验收通过，已删除测试目录: %s", tests_dir)
    except OSError as e:
        logger.warning("run_skill_constructor：删除 tests 失败: %s", e)


def run_skill_constructor(
    requirement: Union[str, Path, List[Path], None] = None,
    *,
    requirement_text: Optional[str] = None,
    run_id: Optional[str] = None,
    max_dev_test_iterations: int = 4,
    on_event: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    执行完整 Skill 构建流水线（角色与产物文件名见模块注释）。

    requirement: 文件/目录路径或 Path 列表；可与 requirement_text 同时使用（会合并为 requirement.md）。
    requirement_text: 直接给出的需求正文。
    on_event：可选，与 Master SSE 对齐；流水线内推送专用事件 sc_role / sc_handoff / sc_llm_round / sc_tool / sc_tool_result（与通用 skill_tool 分离，便于前端单独展示角色与 I/O）。
    返回：run_dir、final_report_path、status（success | partial | failed）。
    """
    from skill.run_skill_constructor.产品者 import prompt as product_prompt
    from skill.run_skill_constructor.产品者 import registry as product_registry
    from skill.run_skill_constructor.产品者.tools_spec import get_tools as product_tools_spec

    from skill.run_skill_constructor.技术团队.developer import prompt as dev_prompt
    from skill.run_skill_constructor.技术团队.developer import registry as dev_registry
    from skill.run_skill_constructor.技术团队.developer.tools_spec import get_tools as dev_tools_spec

    from skill.run_skill_constructor.技术团队.tester import prompt as test_prompt
    from skill.run_skill_constructor.技术团队.tester import registry as test_registry
    from skill.run_skill_constructor.技术团队.tester.tools_spec import get_tools as test_tools_spec

    from skill.run_skill_constructor.技术团队.code_auditor import prompt as audit_prompt
    from skill.run_skill_constructor.技术团队.code_auditor import registry as audit_registry
    from skill.run_skill_constructor.技术团队.code_auditor.tools_spec import get_tools as audit_tools_spec

    ensure_runs_root()
    rid = run_id or uuid.uuid4().hex[:12]
    rd = run_dir_for(rid)
    rd.mkdir(parents=True, exist_ok=True)

    parts: List[str] = []
    if requirement_text and str(requirement_text).strip():
        parts.append(str(requirement_text).strip())
    if requirement is not None:
        parts.append(resolve_requirement_input(requirement))
    merged = "\n\n---\n\n".join(p for p in parts if p)
    if not merged.strip():
        return {
            "success": False,
            "error": "需求为空，请提供 requirement 或 requirement_text",
            "run_dir": str(rd),
            "status": "failed",
            "final_report_path": "",
        }

    req_path = rd / REQUIREMENT_MD
    req_path.write_text(merged, encoding="utf-8")

    if on_event:
        try:
            on_event(
                "sc_handoff",
                "task",
                "product",
                f"run_id={rid}：需求已写入 requirement.md，交由「产品」规划",
            )
            on_event(
                "sc_role",
                "product",
                "plan",
                "产品",
                "规划阶段：阅读 requirement、skill_standard 与现有 Skill，撰写 skill_plan.md",
            )
        except Exception:
            pass

    pr_tools = product_tools_spec()
    pr_reg = _sanitize_registry(product_registry.build_registry(rd))
    u1 = f"""会话目录（绝对路径）：{rd}

【角色交接】下方「需求摘要」与已写入的 requirement.md 一致；你产出的 skill_plan 会以**内嵌正文**形式交给开发，无需其再读一遍同一内容；仅核对时用工具。
【产品·快准狠】只做规划与文档：用工具读 requirement、skill_standard、现有 Skill，**只**用 write_artifact 写 **skill_plan.md**（及必要时规范类说明）。
**禁止**在 skill/ 下创建或修改任何业务 .py 实现代码；实现交给后续「开发」角色。

需求摘要（节选）：
{_clip(merged)}
"""
    try:
        run_tool_agent(
            product_prompt.product_system_prompt_phase_plan(),
            u1,
            pr_tools,
            pr_reg,
            on_event=on_event,
            phase_label="规划",
            role_key="product",
            role_title="产品",
            phase_key="plan",
        )
    except Exception as e:
        logger.exception("产品阶段（计划）失败")
        return {
            "success": False,
            "error": str(e),
            "run_dir": str(rd),
            "status": "failed",
            "final_report_path": "",
        }

    if not (rd / SKILL_PLAN_MD).is_file():
        (rd / SKILL_PLAN_MD).write_text(
            "（自动占位：模型未写入 skill_plan.md，请人工补全。）\n", encoding="utf-8"
        )

    status: str = "partial"
    final_report_path = ""
    merged_clip = _clip(merged)
    last_tuning_after_test = ""
    stagnation_rounds = 0

    if on_event:
        try:
            on_event(
                "sc_handoff",
                "product",
                "developer",
                "规划完成，交由「开发」在 skill/ 下按 skill_plan 实现",
            )
        except Exception:
            pass

    for i in range(max_dev_test_iterations):
        logger.info("run_skill_constructor 开发-测试 第 %s/%s 轮", i + 1, max_dev_test_iterations)

        if on_event:
            try:
                on_event(
                    "sc_role",
                    "developer",
                    "dev",
                    "开发",
                    f"第 {i + 1} / {max_dev_test_iterations} 轮：实现 skill_plan、撰写 dev_completion.md",
                )
            except Exception:
                pass

        dtools = dev_tools_spec()
        dreg = _sanitize_registry(dev_registry.build_registry(rd))
        u_dev = _build_dev_user_message(
            rd,
            i,
            max_dev_test_iterations,
            merged_clip,
            stagnation_warning=(stagnation_rounds >= 1),
        )
        try:
            run_tool_agent(
                dev_prompt.developer_system_prompt(),
                u_dev,
                dtools,
                dreg,
                on_event=on_event,
                phase_label=f"第{i + 1}轮实现",
                role_key="developer",
                role_title="开发",
                phase_key="dev",
            )
        except Exception as e:
            logger.exception("开发者阶段失败")
            return {
                "success": False,
                "error": str(e),
                "run_dir": str(rd),
                "status": "failed",
                "final_report_path": "",
            }

        if on_event:
            try:
                on_event(
                    "sc_handoff",
                    "developer",
                    "tester",
                    f"第 {i + 1} 轮开发结束，交由「测试」验收（acceptance / tuning）",
                )
                on_event(
                    "sc_role",
                    "tester",
                    "test",
                    "测试",
                    f"第 {i + 1} 轮：按 requirement、skill_plan、dev_completion 执行测试并产出验收或调优说明",
                )
            except Exception:
                pass

        ttools = test_tools_spec()
        treg = _sanitize_registry(test_registry.build_registry(rd))
        u_test = _build_test_user_message(rd, i, merged_clip)
        try:
            run_tool_agent(
                test_prompt.tester_system_prompt(),
                u_test,
                ttools,
                treg,
                on_event=on_event,
                phase_label=f"第{i + 1}轮验收",
                role_key="tester",
                role_title="测试",
                phase_key="test",
            )
        except Exception as e:
            logger.exception("测试阶段失败")
            return {
                "success": False,
                "error": str(e),
                "run_dir": str(rd),
                "status": "failed",
                "final_report_path": "",
            }

        acc = rd / ACCEPTANCE_MD
        if acc.is_file() and acc.stat().st_size > 20:
            status = "success"
            break

        if not (rd / TUNING_MD).is_file() or (rd / TUNING_MD).stat().st_size < 5:
            ts = int(time.time())
            (rd / TUNING_MD).write_text(
                f"# 第{i + 1}轮测试（编排器占位）\n\n"
                f"测试未写入有效 tuning.md（过短）。时间戳 {ts}。\n"
                "开发者须对照 requirement / skill_plan 自查并修改实现；**禁止**假设与上一轮相同。\n",
                encoding="utf-8",
            )

        t_after = _read_text_file(rd / TUNING_MD, 12_000)
        if (
            i > 0
            and t_after.strip()
            and last_tuning_after_test.strip()
            and t_after.strip() == last_tuning_after_test.strip()
        ):
            stagnation_rounds += 1
            logger.warning(
                "run_skill_constructor：第 %s 轮结束后 tuning.md 与上一轮测试结束后相同（stagnation_rounds=%s）",
                i + 1,
                stagnation_rounds,
            )
        else:
            stagnation_rounds = 0
        last_tuning_after_test = t_after
        if stagnation_rounds >= 2:
            logger.warning("run_skill_constructor：连续两轮测试反馈未变化，终止开发-测试循环以免死循环")
            break

        if on_event and i + 1 < max_dev_test_iterations:
            try:
                on_event(
                    "sc_handoff",
                    "tester",
                    "developer",
                    f"第 {i + 1} 轮未通过验收，进入第 {i + 2} 轮开发",
                )
            except Exception:
                pass

    if status == "success":
        if on_event:
            try:
                on_event(
                    "sc_handoff",
                    "tester",
                    "code_auditor",
                    "验收通过，交由「代码审计」审查实现并产出 code_audit_report.md",
                )
                on_event(
                    "sc_role",
                    "code_auditor",
                    "audit",
                    "代码审计",
                    "对照需求、计划、验收结论审查 skill/ 代码与规范符合性，撰写 code_audit_report.md",
                )
            except Exception:
                pass

        atools = audit_tools_spec()
        areg = _sanitize_registry(audit_registry.build_registry(rd))
        u_audit = _build_code_audit_user_message(rd, merged_clip)
        try:
            run_tool_agent(
                audit_prompt.code_auditor_system_prompt(),
                u_audit,
                atools,
                areg,
                on_event=on_event,
                phase_label="代码审计",
                role_key="code_auditor",
                role_title="代码审计",
                phase_key="audit",
            )
        except Exception as e:
            logger.exception("代码审计阶段失败")
            return {
                "success": False,
                "error": str(e),
                "run_dir": str(rd),
                "status": "failed",
                "final_report_path": str(rd / FINAL_SKILL_REPORT_MD),
            }

        if not (rd / CODE_AUDIT_REPORT_MD).is_file() or (rd / CODE_AUDIT_REPORT_MD).stat().st_size < 10:
            (rd / CODE_AUDIT_REPORT_MD).write_text(
                "（自动占位：模型未写入有效 code_audit_report.md，请人工补全。）\n",
                encoding="utf-8",
            )

        _cleanup_skill_tests_after_success(rd)

    if status != "success":
        status = "partial"
        tun = rd / TUNING_MD
        if not tun.is_file() or tun.stat().st_size < 10:
            tun.write_text(
                "（自动）已达最大开发-测试轮次仍未验收通过，请人工介入查看 dev_completion 与日志。\n",
                encoding="utf-8",
            )

    audit_clip = ""
    if status == "success":
        audit_clip = _read_text_file(rd / CODE_AUDIT_REPORT_MD, 4_000)

    u2 = f"""【角色交接】当前状态与 runs 目录产物一致；撰写终稿时以本消息与已落盘文件为准，read_run_artifact 仅作核对。

会话目录：{rd}

请用 read_run_artifact 读取必要产物，撰写 final_skill_report.md（write_artifact）。
终稿须汇总**测试结论**；若存在 **code_audit_report.md**（验收通过路径），须在终稿中摘要**代码审计结论**。

当前状态：{status}
"""
    if audit_clip.strip():
        u2 += f"\n---\n【code_audit_report.md 节选】\n{audit_clip}\n"

    if on_event:
        try:
            if status == "success":
                on_event(
                    "sc_handoff",
                    "code_auditor",
                    "product",
                    "代码审计完成，交由「产品」汇总并撰写 final_skill_report.md",
                )
            else:
                on_event(
                    "sc_handoff",
                    "tester",
                    "product",
                    "开发-测试阶段结束，交由「产品」汇总并撰写 final_skill_report.md",
                )
            on_event(
                "sc_role",
                "product",
                "report",
                "产品",
                "终稿阶段：汇总产物与状态，撰写 final_skill_report.md",
            )
        except Exception:
            pass
    try:
        run_tool_agent(
            product_prompt.product_system_prompt_phase_report(),
            u2,
            pr_tools,
            pr_reg,
            on_event=on_event,
            phase_label="终稿",
            role_key="product",
            role_title="产品",
            phase_key="report",
        )
    except Exception as e:
        logger.exception("产品阶段（终稿）失败")
        (rd / FINAL_SKILL_REPORT_MD).write_text(
            f"终稿生成异常：{e}\n", encoding="utf-8"
        )
        return {
            "success": False,
            "error": str(e),
            "run_dir": str(rd),
            "status": "failed",
            "final_report_path": str(rd / FINAL_SKILL_REPORT_MD),
        }

    fr = rd / FINAL_SKILL_REPORT_MD
    if not fr.is_file():
        fr.write_text("（自动占位：请人工补全 final_skill_report.md）\n", encoding="utf-8")
    final_report_path = str(fr)

    registered_skill_id: Optional[str] = None
    try:
        registered_skill_id = register_built_skill_enabled(rd)
    except Exception as e:
        logger.warning("run_skill_constructor：自动注册 Skill 失败（可稍后在设置中手动开启）: %s", e)

    return {
        "success": True,
        "run_dir": str(rd),
        "final_report_path": final_report_path,
        "status": status,
        "run_id": rid,
        "registered_skill_id": registered_skill_id,
    }
