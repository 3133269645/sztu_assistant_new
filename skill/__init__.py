# =============================================================================
# Skill 包：启动时扫描子目录并导出入口 tools 与注册表
# =============================================================================

from .registry import discover

SKILL_ENTRY_TOOLS, SKILLS_MAP, SKILLS_INFO_TEXT = discover()

__all__ = ["SKILL_ENTRY_TOOLS", "SKILLS_MAP", "SKILLS_INFO_TEXT", "discover"]
