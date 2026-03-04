# =============================================================================
# 用户个人信息管理：读写 user_profile.json，并提供供 prompt 使用的文本与字典
# =============================================================================

import json
import os
from typing import Dict

PROFILE_DIR = os.path.dirname(os.path.abspath(__file__))
PROFILE_FILE = os.path.join(PROFILE_DIR, "user_profile.json")
DEFAULT_PROFILE = {
    "name": "",
    "grade": "",
    "major": "",
    "student_id": "",
    "password": "",
    "user_avatar": "",
    "assistant_avatar": ""
}


def load_profile() -> Dict[str, str]:
    """从 user_profile.json 加载个人信息，缺失字段用默认值补全。"""
    try:
        if os.path.exists(PROFILE_FILE):
            with open(PROFILE_FILE, "r", encoding="utf-8") as f:
                profile = json.load(f)
                for key in DEFAULT_PROFILE:
                    if key not in profile:
                        profile[key] = DEFAULT_PROFILE[key]
                return profile
        else:
            # 如果文件不存在，创建默认文件
            save_profile(DEFAULT_PROFILE)
            return DEFAULT_PROFILE.copy()
    except Exception as e:
        print(f"加载个人信息失败: {e}")
        return DEFAULT_PROFILE.copy()


def save_profile(profile: Dict[str, str]) -> bool:
    """将个人信息写入 user_profile.json。"""
    try:
        os.makedirs(PROFILE_DIR, exist_ok=True)
        with open(PROFILE_FILE, "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False, indent=4)
        return True
    except Exception as e:
        print(f"保存个人信息失败: {e}")
        return False


def get_profile_text() -> str:
    """返回供主 prompt 使用的格式化个人信息文本（不含密码）。"""
    profile = load_profile()
    lines = []
    lines.append("身份: 深圳技术大学学生")
    
    if profile.get("name"):
        lines.append(f"姓名: {profile['name']}")
    if profile.get("grade"):
        lines.append(f"年级: {profile['grade']}")
    if profile.get("major"):
        lines.append(f"专业: {profile['major']}")
    if profile.get("student_id"):
        lines.append(f"学号: {profile['student_id']}")
    # 密码不显示在 prompt 中，但会在需要时传递给 skill
    
    return "\n".join(lines)


def get_profile_dict() -> Dict[str, str]:
    """返回完整个人信息字典（含密码），供需要登录的 skill 使用。"""
    return load_profile()
