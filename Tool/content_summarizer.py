# =============================================================================
# 对话摘要：将用户问题与模型回复压缩为适合写入知识库的简短摘要
# =============================================================================

from typing import Optional
import logging
from openai import OpenAI
from prompt.Knowledge_base_summary_prompt import Knowledge_base_summary_prompt
from token_consume import token_tracker

logger = logging.getLogger(__name__)


def summarize_dialogue(user_question: str, model_response: str, client: OpenAI, model_name: str) -> Optional[str]:
    """
    使用大模型将用户问题与助手回复总结为一段精简摘要，便于写入知识库。
    """
    try:
        prompt = Knowledge_base_summary_prompt.format(question=user_question, response=model_response)
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_question},
            ],
        )
        token_tracker.record("Tool.content_summarizer.summarize_dialogue", response)
        summary = response.choices[0].message.content.strip()
        summary = summary.replace("```text", "").replace("```", "").strip()
        logger.info("对话摘要生成成功")
        return summary
    except Exception as e:
        logger.error("对话摘要失败: %s", e)
        return None

