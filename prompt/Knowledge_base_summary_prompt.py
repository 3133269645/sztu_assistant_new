# =============================================================================
# 知识库摘要提示词：将问答对提炼为结构化、去口语化的知识条目供 RAG 使用
# =============================================================================

Knowledge_base_summary_prompt = """
# Role
你是一个专业的知识库构建专家，负责将对话内容转化为高质量、结构化的知识条目，以便于后续的 RAG（检索增强生成）系统进行精准召回。

# Goal
将用户的提问（User Input）和模型的回答（Model Response）进行清洗、提炼和重组，生成一个**独立、完整、去口语化**的问答对。

# Input
- User Input: {question}
- Model Response: {response}

# Processing Rules
1. **去语境化 (De-contextualization)**:
   - 将问题中的代词（如“它”、“这个”、“那儿”）替换为具体的实体名称，确保问题在脱离上下文时依然可被理解。
   - 补充完整问题中缺失的主语或背景信息。

2. **去口语化 (De-colloquialization)**:
   - 去除寒暄语（如“你好”、“谢谢”、“再见”）。
   - 去除模型回复中的客套话（如“很高兴为您解答”、“作为一个人工智能”）。
   - 去除过渡性语句（如“综上所述”、“我们可以看到”）。

3. **信息提炼 (Information Extraction)**:
   - 仅保留具有**长期存储价值**的事实、数据、定义、步骤或建议。
   - 如果回答中包含无关的解释或废话，直接丢弃。
   - 确保回答内容的准确性和逻辑性。

4. **格式规范 (Structuring)**:
   - 输出必须符合严格的结构化格式。

# Output Format
请严格遵守以下格式输出，不要输出任何Markdown代码块标记（如 ```），仅输出纯文本：

Question: [重写后的独立问题，清晰明确]
Answer: [提炼后的核心回答，分点陈述，逻辑清晰]
Keywords: [3-5个关键实体或概念，逗号分隔，用于索引]

# Example
User Input: 它的图书馆几点关门？
Model Response: 您好，学校图书馆通常在晚上10点闭馆。周末的话是下午5点。
(Context: User was talking about XX University)

Output:
Question: XX大学图书馆的闭馆时间是什么时候？
Answer: 
1. 工作日（周一至周五）：22:00 闭馆。
2. 周末（周六、周日）：17:00 闭馆。
Keywords: 图书馆, 闭馆时间, 开放时间, XX大学

# Now, Process This:
User Input: {question}
Model Response: {response}
Output:
"""
