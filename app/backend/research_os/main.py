"""Research OS FastAPI 应用入口。"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from research_os.api.collections import router as collections_router
from research_os.api.config import router as config_router
from research_os.api.documents import router as documents_router
from research_os.api.search import router as search_router
from research_os.api.sources import router as sources_router
from research_os.api.study_sessions import router as study_sessions_router
from research_os.api.topics import router as topics_router
from research_os.api.utils import router as utils_router
from research_os.api.wiki import router as wiki_router
from research_os.api.bilibili import router as bilibili_router
from research_os.api.obsidian import router as obsidian_router
from research_os.api.xiaohongshu import router as xiaohongshu_router
from research_os.config import settings
from research_os.models.base import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时初始化数据库表。"""
    init_db()
    yield


app = FastAPI(
    title="Research OS",
    description="个人知识操作系统 API",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS —— 允许前端开发服务器
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(collections_router, prefix="/api")
app.include_router(config_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(search_router, prefix="/api")
app.include_router(sources_router, prefix="/api")
app.include_router(study_sessions_router, prefix="/api")
app.include_router(topics_router, prefix="/api")
app.include_router(utils_router, prefix="/api")
app.include_router(wiki_router, prefix="/api")
app.include_router(bilibili_router, prefix="/api")
app.include_router(obsidian_router, prefix="/api")
app.include_router(xiaohongshu_router, prefix="/api")


@app.get("/api/health")
async def health():
    from research_os.config import settings

    return {
        "status": "ok",
        "version": "0.1.0",
        "llm_configured": bool(settings.llm_api_key),
    }
