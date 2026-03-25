# -*- coding: utf-8 -*-
"""生成《毕业论文中期检查表》Word（.docx），填入学生信息与正文；插图与末尾勾选由用户自行完成。"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "4 中期检查表_已填写.docx"

# ---------- 基础信息（用户提供） ----------
STUDENT_NAME = "谢庆楠"
COLLEGE = "人工智能学院"
MAJOR = "数据科学与大数据技术"
CLASS_NAME = "2022级"
ADVISOR = "王鑫"
CHECK_DATE = "2026年3月24日"
# 论文题目（选「后一」）
THESIS_TITLE = "面向深圳技术大学场景的多智能体校园问答与任务助理系统研究与实现"


def _ea(run, east: str, west: str = "Times New Roman") -> None:
    run.font.name = west
    run._element.rPr.rFonts.set(qn("w:eastAsia"), east)


def _fill_cell(cell, text: str, *, size: float = 10.5, bold: bool = False) -> None:
    cell.text = text
    for p in cell.paragraphs:
        p.paragraph_format.space_after = Pt(0)
        for run in p.runs:
            _ea(run, "宋体")
            run.font.size = Pt(size)
            run.bold = bold


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(12 if level == 1 else 8)
    pf.space_after = Pt(6)
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.5
    pf.first_line_indent = Pt(0)
    run = p.add_run(text)
    _ea(run, "黑体")
    run.bold = True
    run.font.size = Pt(14 if level == 1 else 12)


def _add_body(doc: Document, text: str, *, indent: bool = True) -> None:
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.5
    pf.space_after = Pt(3)
    pf.first_line_indent = Pt(24) if indent else Pt(0)
    run = p.add_run(text)
    _ea(run, "宋体")
    run.font.size = Pt(12)


def _add_bullet(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.5
    pf.left_indent = Cm(0.74)
    pf.first_line_indent = Pt(0)
    pf.space_after = Pt(2)
    run = p.add_run(text)
    _ea(run, "宋体")
    run.font.size = Pt(12)


def _add_code_block(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    pf.left_indent = Cm(0.5)
    pf.first_line_indent = Pt(0)
    pf.space_after = Pt(3)
    run = p.add_run(text)
    _ea(run, "宋体", "Consolas")
    run.font.size = Pt(10.5)


def build() -> None:
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.54)
    sec.left_margin = Cm(2.8)
    sec.right_margin = Cm(2.5)

    # 标题
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("深圳技术大学本科生毕业设计（论文）中期检查表")
    _ea(r, "黑体")
    r.bold = True
    r.font.size = Pt(18)
    t.paragraph_format.space_after = Pt(12)

    # 基本信息表
    table = doc.add_table(rows=4, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    r0 = table.rows[0].cells
    _fill_cell(r0[0], "学生姓名", bold=True)
    _fill_cell(r0[1], STUDENT_NAME)
    _fill_cell(r0[2], "学　　院", bold=True)
    _fill_cell(r0[3], COLLEGE)

    r1 = table.rows[1].cells
    _fill_cell(r1[0], "专　　业", bold=True)
    _fill_cell(r1[1], MAJOR)
    _fill_cell(r1[2], "班　　级", bold=True)
    _fill_cell(r1[3], CLASS_NAME)

    r2 = table.rows[2].cells
    _fill_cell(r2[0], "指导教师", bold=True)
    _fill_cell(r2[1], ADVISOR)
    _fill_cell(r2[2], "检查时间", bold=True)
    _fill_cell(r2[3], CHECK_DATE)

    r3 = table.rows[3].cells
    _fill_cell(r3[0], "论文题目", bold=True)
    m = r3[1].merge(r3[2])
    m = m.merge(r3[3])
    _fill_cell(m, THESIS_TITLE)

    doc.add_paragraph()

    # ===== 正文：目录与研究内容 =====
    _add_heading(doc, "一、毕业论文（设计）的目录和主要研究内容", level=1)

    _add_heading(doc, "（一）建议论文目录结构", level=2)
    outline = """1. 绪论
1.1 研究背景与意义（高校信息化、生成式 AI、校园问答与办事指引需求）
1.2 国内外研究现状（LLM Agent、Tool/Function Calling、RAG、教育/校园智能助手）
1.3 研究内容与目标
1.4 论文组织结构
2. 相关技术与理论基础
2.1 大语言模型与对话系统
2.2 Function Calling / 工具调用与 Agent 范式（含 ReAct 等思路）
2.3 检索增强生成（RAG）：向量检索、重排序、知识库构建
2.4 浏览器自动化与多模态理解（网页操作、截图与图像理解）
2.5 本章小结
3. 需求分析
3.1 用户与场景（在校生、教务与校园生活、文档与检索类任务）
3.2 功能性需求（问答、办事指引、成绩/一卡通/新闻/图书馆、网页代办、工作区文档）
3.3 非功能性需求（可扩展工具、可配置模型与密钥、日志与安全注意事项）
4. 系统总体设计
4.1 设计原则（模块化、子 Agent 隔离、统一工具 Schema）
4.2 逻辑架构：主 Agent、子 Agent、通用工具层、RAG 与画像/会话
4.3 技术选型（Python、OpenAI 兼容 API、FastAPI、Chroma、Selenium 等）
4.4 核心流程：意图处理 → 知识检索 → 主循环工具/子 Agent 调度
5. 系统详细设计与实现
5.1 主 Agent 与工具描述（JSON Schema、TOOL_FUNCTIONS 与子 Agent 注册）
5.2 子 Agent 设计：campus_info、student_service、web_browse、doc_assistant、diagram_agent 等
5.3 RAG 子系统：知识写入（分类与摘要）、Chroma 向量索引、BM25 重排与注入策略
5.4 计划执行模式（Plan / Replan、步骤状态、与用户确认交互）
5.5 Web 端与多模态：流式对话、会话与话题、上传与语音转写、前端展示与虚拟形象（Live2D）等
5.6 飞书等多通道扩展（子会话路由、线程摘要）
5.7 本章小结
6. 系统测试与评价
6.1 测试环境与数据集说明
6.2 功能测试用例（校园信息、教务、浏览、文档、RAG 命中与边界情况）
6.3 评价指标（任务完成率、响应质量、检索相关性、稳定性）
6.4 结果分析与讨论
7. 总结与展望
7.1 工作总结
7.2 不足与改进方向（安全合规、评测规模化、检索与规划策略优化等）
参考文献
附录（核心工具 Schema、接口说明、部署说明、关键界面截图等）"""
    _add_code_block(doc, outline)

    _add_heading(doc, "（二）主要研究内容（与目录对应）", level=2)
    items = [
        (
            "1. 多智能体 + 工具调用的校园助理框架",
            "以主 Agent 为核心，通过 Function Calling 统一调度通用工具（搜索、代码执行、Shell、目录树、pip、图像理解等）与领域子 Agent（校园信息、教务、网页浏览、文档助手、图表/图示类能力等），实现「单入口、多能力」的对话式服务。",
        ),
        (
            "2. 面向校园场景的 RAG 与长期知识沉淀",
            "设计对话结束后的知识分类（如 School/Personal/Other）与摘要，将结构化条目写入知识库并维护向量索引；检索阶段采用向量召回 + BM25 重排提升与当前问题相关的片段质量，缓解纯参数记忆的幻觉与遗忘问题。",
        ),
        (
            "3. 复杂任务下的规划与重规划",
            "对多步骤任务引入 Plan 生成、逐步执行与 Replan，并与主循环、工具/子 Agent 调用衔接，支持步骤结果截断与失败恢复等工程化处理。",
        ),
        (
            "4. 多模态与自动化浏览能力",
            "集成图片理解、语音转写、浏览器自动化（Selenium）等，使系统能够完成「打开指定页面—操作—截图—提取信息」类任务，扩展传统纯文本问答边界。",
        ),
        (
            "5. 系统实现与工程化",
            "完成 CLI 与 Web（FastAPI）双入口、配置与日志体系、用户画像与会话话题管理；可选通道上实现飞书侧多话题路由，保证同一聊天内多线程上下文可维护。",
        ),
        (
            "6. 测试与论文层面的分析归纳",
            "在真实或模拟校园问题集上开展功能与体验评测，从架构、RAG 效果、Agent 协作与风险点（如教务凭证、爬虫与合规）进行总结。",
        ),
    ]
    for title, body in items:
        _add_body(doc, title, indent=False)
        if doc.paragraphs[-1].runs:
            doc.paragraphs[-1].runs[0].bold = True
        _add_body(doc, body, indent=True)

    _add_heading(doc, "（三）系统总体架构（示意）", level=2)
    _add_body(
        doc,
        "下列示意图便于在中期答辩或论文中说明「主从 Agent + 工具 + RAG」关系。（下图请自行插入：系统总体架构示意图）",
        indent=True,
    )
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("【插图占位：系统总体架构图】")
    _ea(r, "宋体")
    r.font.size = Pt(11)
    r.italic = True
    p.paragraph_format.space_after = Pt(12)

    _add_heading(doc, "（四）主对话与工具调度流程（简化）", level=2)
    _add_body(doc, "（下图请自行插入：主对话与工具调度流程图）", indent=True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("【插图占位：主对话与工具调度流程图】")
    _ea(r, "宋体")
    r.font.size = Pt(11)
    r.italic = True

    _add_heading(doc, "（五）研究内容思维导图（文本结构）", level=2)
    mind = """校园智能助手（浪子）
├── 主 Agent（Function Calling）
│   ├── 意图与检索增强上下文
│   ├── 通用工具（搜索/代码/Shell/图像…）
│   └── Plan / Replan（复杂任务）
├── 子 Agent（领域隔离）
│   ├── 校园信息 / 教务 / 浏览 / 文档 / 图示
├── RAG 与记忆
│   ├── 分类 + 摘要写入
│   ├── 向量库 + BM25 重排
└── 交互与部署
    ├── CLI + Web + 飞书
    └── 多模态与虚拟形象"""
    _add_code_block(doc, mind)

    # ===== 工作进展 =====
    doc.add_page_break()
    _add_heading(doc, "二、毕业论文（设计）工作进展情况（详述）", level=1)

    progress_sections = [
        (
            "1. 文献与方案阶段（已完成）",
            [
                "围绕 LLM Agent、Function Calling、RAG、ReAct/规划类方法、教育场景问答系统等方向完成开题级文献阅读与技术路线梳理（与任务书参考文献方向一致，如 ReAct、RAG 经典工作、LLM Agent 综述、Transformer/BERT 等基础模型文献）。",
                "明确课题落点：深圳技术大学（SZTU）校园场景，以「可运行的智能助手系统」为成果载体，而不是单一算法论文。",
            ],
        ),
        (
            "2. 总体架构与主循环（已完成）",
            [
                "实现主程序入口 Run.py：主 Agent 在 OpenAI 兼容接口上挂载 tools_description 定义的 JSON Schema，循环处理 tool_calls 与消息历史。",
                "建立通用工具注册表 TOOL_FUNCTIONS 与子 Agent 注册表 sub_agents_map，实现名称到可调用实现的映射；主提示词中动态拼接子 Agent 说明（build_sub_agents_info）。",
                "集成多模型配置（main / fast / simple 等）与 Web 端覆盖配置，便于切换模型与推理成本。",
            ],
        ),
        (
            "3. RAG 知识库子系统（已完成）",
            [
                "实现知识存储与解析（rag/knowledge_store.py）、分块与索引管线（rag/knowledge_chunker.py）、检索与重排（rag/search_knowledge_base.py：Chroma 召回 + BM25 重排）。",
                "主流程在对话后通过分类与摘要 prompt 将可沉淀内容写入 data/knowledge.jsonl 并增量更新索引，与开题报告中「多源数据统一、检索增强问答」目标一致。",
                "配置项支持持久化目录、召回条数与注入 top_k（见 Config 与 README 说明）。",
            ],
        ),
        (
            "4. 子 Agent 与领域能力（已完成）",
            [
                "campus_info：技大焦点新闻爬取与检索、一卡通、图书馆等校园公共服务向工具化能力（见 sub_agents/campus_info/）。",
                "student_service：教务相关脚本能力（成绩等，需合规使用账号密码，本地化运行）。",
                "web_browse：基于 Selenium 的浏览器 Agent，结合视觉/多模态理解完成页面操作与内容获取（sub_agents/web_browse/browser_agent.py）。",
                "doc_assistant：工作区内文档列举、读写等（sub_agents/doc_assistant/doc_tools.py）。",
                "diagram_agent：图示/图表类子任务扩展（sub_agents/diagram_agent/）。",
                "上述模块均已在 Run.py 中注册，与任务书中「核心工具 JSON Schema、Python 实现、多子模块」要求相符。",
            ],
        ),
        (
            "5. 计划执行与复杂任务（已完成）",
            [
                "实现 Plan 生成、逐步执行、Replan、步骤状态与结果长度控制（plan_constructor/plan_runner.py 等），并通过 PlanRunnerDeps 注入主循环依赖，避免循环引用。",
                "支持在复杂任务中与 ask_user 类交互配合，提升长链路任务可控性。",
            ],
        ),
        (
            "6. Web 端与交互体验（已完成）",
            [
                "FastAPI 服务 web/server.py：聊天接口、流式输出、会话与个人资料、文件/图片/语音上传与转写等（详见 README「Web 服务」）。",
                "前端单页与静态资源、会话持久化（web/sessions.json 等）；集成 Live2D 虚拟形象相关静态资源与配置（web/static/mascot/），提升展示与互动性。",
                "话题与会话隔离：与 CLI/Web 共用的 web_session/topics 逻辑，支持按话题维护 OpenAI 风格历史。",
            ],
        ),
        (
            "7. 扩展通道与技能机制（已完成 / 进行中优化）",
            [
                "飞书：实现多子会话摘要与线程路由（feishu/conversation_router.py），用轻量模型判定消息归属话题，满足「同一聊天多任务并行」的工程需求。",
                "Skill 注册与 Master 侧 bundle（skill/）：支持按技能扩展工具与说明，与主 Agent 提示词拼装衔接。",
            ],
        ),
        (
            "8. 测试、实验与论文撰写（进行中）",
            [
                "已在 README 层面对各工具与子 Agent 给出典型用例表，便于整理为论文「功能测试用例」。",
                "待完成：按任务书后序月份计划，系统化整理定量/对比实验（如：有/无 RAG、不同 top_k、不同重排策略）与用户主观评价；撰写第 6 章测试与摘要、结论；统稿与格式规范；答辩 PPT 与演示环境稳定性加固（浏览器驱动、教务接口变更风险等）。",
            ],
        ),
        (
            "9. 风险与合规说明（已识别并在实现中注意）",
            [
                "教务、一卡通等涉及个人凭证的能力仅限本地与授权测试，论文中需明确隐私与安全边界。",
                "爬虫与自动化浏览需遵守 robots/网站条款与学校相关规定，中期报告如实描述为「技术研究实现」，正式外发需导师与学校审核。",
            ],
        ),
    ]

    for title, bullets in progress_sections:
        _add_body(doc, title, indent=False)
        if doc.paragraphs[-1].runs:
            doc.paragraphs[-1].runs[0].bold = True
        for b in bullets:
            _add_bullet(doc, b)

    # ===== 末尾：意见与签字区（不勾选、不代填） =====
    doc.add_paragraph()
    _add_heading(doc, "三、检查意见与签字（由指导教师及学生本人填写）", level=1)
    _add_body(
        doc,
        "说明：下列评价栏、勾选与签字日期由本人及导师在中期检查时现场填写，本电子版预留空白。",
        indent=True,
    )

    sign = doc.add_table(rows=4, cols=2)
    sign.alignment = WD_TABLE_ALIGNMENT.CENTER
    labels = [
        "指导教师对毕业设计（论文）的评价与建议",
        "学生陈述与答辩小组质询要点记录（可选）",
        "中期检查结论（□ 通过　□ 修改后通过　□ 不通过）——由检查人勾选",
        "指导教师签字：　　　　　　　　日期：　　　　年　　月　　日",
    ]
    for i, lab in enumerate(labels):
        _fill_cell(sign.rows[i].cells[0], lab, bold=True)
        _fill_cell(sign.rows[i].cells[1], "（留白）")

    doc.save(str(OUT))
    print(OUT)


if __name__ == "__main__":
    try:
        build()
    except Exception as e:
        print(e, file=sys.stderr)
        sys.exit(1)
