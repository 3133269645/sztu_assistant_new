# =============================================================================
# 音频工具：格式转 WAV、调用语音识别 API 转文字
# =============================================================================

import os
import subprocess
from openai import OpenAI


def convert_to_wav(input_path: str) -> str:
    """使用 ffmpeg 将音频转为 16kHz 单声道 WAV，便于识别。成功返回输出路径，失败返回空串。"""
    output_path = os.path.splitext(input_path)[0] + "_converted.wav"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", input_path, "-ar", "16000", "-ac", "1", "-sample_fmt", "s16", output_path],
            check=True,
            capture_output=True
        )
        return output_path
    except Exception:
        return ""


def transcribe_audio(file_path: str) -> str:
    """
    对音频文件进行语音转文字：非 wav/mp3/m4a 先转为 wav，再调用 OpenAI 转录 API。
    返回识别文本或错误信息字符串。
    """
    temp_wav = None
    try:
        api_key = os.getenv("OPENAI_API_KEY_2")
        if not api_key:
            return "配置错误: 缺少 OPENAI_API_KEY_2"
        if not os.path.exists(file_path):
            return "文件不存在"

        ext = os.path.splitext(file_path)[1].lower()
        if ext not in ['.wav', '.mp3', '.m4a']:
            temp_wav = convert_to_wav(file_path)
            if temp_wav and os.path.exists(temp_wav):
                file_path = temp_wav

        client = OpenAI(api_key=api_key)
        with open(file_path, "rb") as audio_file:
            transcript = client.audio.transcriptions.create(
                model="gpt-4o-transcribe",
                file=audio_file
            )
        return transcript.text
    except Exception as e:
        return f"识别失败: {str(e)}"
    finally:
        if temp_wav and os.path.exists(temp_wav):
            try:
                os.remove(temp_wav)
            except Exception:
                pass