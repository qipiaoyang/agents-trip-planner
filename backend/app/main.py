import sys
import os

# 确保从 backend/ 目录运行时能正确导入 app 包
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import config
from app.api.memory_api import router as memory_router
from app.api.crawler_api import router as crawler_router
from app.api.search_api import router as search_router
from app.api.agent_api import router as agent_router
from app.api.eval_api import router as eval_router
from app.api.workflow_api import router as workflow_router
from app.api.mcp_api import router as mcp_router
from app.api.workflow_persist_api import router as workflow_persist_router
from app.api.harness_api import router as harness_router

app = FastAPI(title="HelloAgents API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(memory_router)
app.include_router(crawler_router)
app.include_router(search_router)
app.include_router(agent_router)
app.include_router(eval_router)
app.include_router(workflow_router)
app.include_router(mcp_router)
app.include_router(workflow_persist_router)
app.include_router(harness_router)

# 启动时创建数据库表
from app.database import init_db
init_db()


@app.get("/")
async def root():
    return {"message": "HelloAgents Multi-Agent System API"}


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


@app.on_event("shutdown")
async def shutdown():
    import asyncio
    import gc
    gc.collect()


def _run():
    import uvicorn
    import signal
    import sys

    server = uvicorn.Server(uvicorn.Config(
        "app.main:app",
        host=config.HOST,
        port=config.PORT,
        reload=False,
        log_level=config.LOG_LEVEL.lower() if hasattr(config, 'LOG_LEVEL') else "info",
        http="h11",
    ))

    def _signal_handler(signum, frame):
        server.should_exit = True

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    server.run()


if __name__ == "__main__":
    _run()