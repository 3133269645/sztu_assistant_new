# =============================================================================
# 音频工具：格式转 WAV、调用语音识别 API 转文字
# =============================================================================

import os
import subprocess

from Config.api_key_config import get_simple_client
from General_functions.utils import resolve_and_validate_path
from token_consume import token_tracker


def _get_ffmpeg_exe():
    """优先使用 pip 安装的 imageio-ffmpeg 自带的 ffmpeg，否则用系统 PATH 中的 ffmpeg。"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    return "ffmpeg"


def convert_to_wav(input_path: str) -> str:
    """使用 ffmpeg 将音频转为 16kHz 单声道 WAV，便于识别。成功返回输出路径，失败返回空串。"""
    output_path = os.path.splitext(input_path)[0] + "_converted.wav"
    ffmpeg_exe = _get_ffmpeg_exe()
    try:
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", input_path, "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", output_path],
            check=True,
            capture_output=True
        )
        return output_path
    except Exception:
        return ""


# 转录模型：whisper-1 兼容多数 OpenAI 兼容接口（含 LiteLLM）；若你的后端支持 gpt-4o-transcribe 可改为该值
TRANSCRIBE_MODEL = os.environ.get("TRANSCRIBE_MODEL", "whisper-1")


def transcribe_audio(file_path: str) -> str:
    """
    对音频文件进行语音转文字：非 wav 时尽量用 ffmpeg 转为 16kHz 单声道 WAV 再调用转录 API，兼容性更好。
    使用 whisper-1 模型（多数代理/自建均支持）；返回识别文本或错误信息字符串。
    """
    temp_wav = None
    try:
        client = get_simple_client()
        if not client:
            return "配置错误: 请在设置中完成简单任务 API 配置"
        resolved = resolve_and_validate_path(file_path, "file")
        if resolved is None and not os.path.exists(file_path):
            return "文件不存在"
        if resolved is not None:
            file_path = resolved

        ext = os.path.splitext(file_path)[1].lower()
        # 非 wav 时优先转为 wav，避免 webm/m4a 等格式被后端拒收
        if ext != ".wav":
            temp_wav = convert_to_wav(file_path)
            if temp_wav and os.path.exists(temp_wav):
                file_path = temp_wav

        with open(file_path, "rb") as audio_file:
            transcript = client.audio.transcriptions.create(
                model=TRANSCRIBE_MODEL,
                file=audio_file
            )
        token_tracker.record("Tool.audio_utils.transcribe", transcript, call_type="audio")
        return transcript.text
    except Exception as e:
        return f"识别失败: {str(e)}"
    finally:
        if temp_wav and os.path.exists(temp_wav):
            try:
                os.remove(temp_wav)
            except Exception:
                pass