import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import logging

# 导入核心业务逻辑
# 注意：Run.py 在导入时会执行 load_and_index_all()，这正好符合服务启动预加载的需求
from Run import run_master_agent
from skills.campus_info.scripty_jiaodian import run_sztu_news_spider_incremental
from Config.config import JIAODIAN_START_PAGE

# 初始化 FastAPI 应用
app = FastAPI(
    title="SZTU Agent API",
    description="深圳技术大学智能助手后端服务 API",
    version="1.0.0"
)

# 配置日志
logger = logging.getLogger("uvicorn.error")

# --- 请求体模型定义 ---

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    query: str
    history: Optional[List[Dict[str, Any]]] = None
    max_iterations: int = 10

class ChatResponse(BaseModel):
    response: str
    # history: List[Dict[str, Any]] # 如果需要服务端维护或返回最新历史，可开启

class UpdateNewsRequest(BaseModel):
    start_page: int = JIAODIAN_START_PAGE

# --- API 路由 ---

@app.get("/")
def root():
    return {"message": "SZTU Agent API is running. Visit /docs for documentation."}

@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(request: ChatRequest):
    """
    核心对话接口：接收问题，调用 Agent，返回回答。
    """
    try:
        logger.info(f"收到请求: {request.query}")
        
        # 调用 Run.py 中的核心函数
        response_text = run_master_agent(
            user_input=request.query,
            history=request.history,
            max_iterations=request.max_iterations
        )
        
        return ChatResponse(response=response_text)
    
    except Exception as e:
        logger.error(f"处理请求失败: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/update_news")
def update_news_endpoint(request: UpdateNewsRequest):
    """
    触发增量新闻爬虫。
    """
    try:
        logger.info(f"开始增量更新，起始页 {request.start_page}")
        run_sztu_news_spider_incremental(start_page=request.start_page)
        return {"status": "success", "message": "增量更新完成"}
    except Exception as e:
        logger.error(f"更新失败: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    # 允许直接运行此脚本启动服务
    uvicorn.run(app, host="0.0.0.0", port=8000)

