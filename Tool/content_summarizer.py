
from typing import Optional
from openai import OpenAI
from prompt.Knowledge_base_summary_prompt import Knowledge_base_summary_prompt
import logging

logger = logging.getLogger(__name__)

def summarize_dialogue(user_question: str, model_response: str, client: OpenAI, model_name: str) -> Optional[str]:
    """
    Summarizes the dialogue using the LLM for knowledge base storage.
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
        
        summary = response.choices[0].message.content.strip()
        
        # 简单的后处理：去除可能的 markdown 代码块标记
        summary = summary.replace("```text", "").replace("```", "").strip()
        
        logger.info("Content summarized successfully.")
        return summary
    except Exception as e:
        logger.error(f"Error summarizing dialogue: {e}")
        return None

