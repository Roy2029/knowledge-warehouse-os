"""配置 API 路由（导出目录设置等）。"""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from research_os.config import settings

router = APIRouter(prefix="/config", tags=["config"])

# Pydantic schemas（本文件专用，不放入 schemas.py）


class ExportDirResponse(BaseModel):
    export_dir: str


class ExportDirUpdate(BaseModel):
    path: str


def _update_env(key: str, value: str) -> None:
    """将键值对写入 .env 文件（更新或追加）。"""
    env_path = Path(settings.model_config.get("env_file", ".env"))
    if not env_path.is_absolute():
        env_path = settings.project_root / env_path

    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
        if f"{key}=" in content:
            content = re.sub(
                rf"^{key}=.*",
                f'{key}="{value}"',
                content,
                flags=re.MULTILINE,
            )
        else:
            content += f'\n{key}="{value}"\n'
    else:
        content = f'{key}="{value}"\n'

    env_path.write_text(content, encoding="utf-8")


def _update_env_bool(key: str, value: bool) -> None:
    """将布尔值写入 .env（true/false 不加引号）。"""
    env_path = Path(settings.model_config.get("env_file", ".env"))
    if not env_path.is_absolute():
        env_path = settings.project_root / env_path

    val = "true" if value else "false"
    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
        if f"{key}=" in content:
            content = re.sub(
                rf"^{key}=.*",
                f"{key}={val}",
                content,
                flags=re.MULTILINE,
            )
        else:
            content += f"\n{key}={val}\n"
    else:
        content = f"{key}={val}\n"

    env_path.write_text(content, encoding="utf-8")


# ---- LLM 配置 ----


class LLMConfigResponse(BaseModel):
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    provider: str = ""


class LLMConfigUpdate(BaseModel):
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None


@router.get("/llm", response_model=LLMConfigResponse)
async def get_llm_config():
    """获取 LLM 配置。"""
    return LLMConfigResponse(
        api_key=(settings.llm_api_key or "")[:8] + "***" if settings.llm_api_key else "",
        base_url=settings.llm_base_url or "",
        model=settings.llm_model or "",
        provider=settings.llm_provider or "openai",
    )


@router.put("/llm", response_model=LLMConfigResponse)
async def set_llm_config(body: LLMConfigUpdate):
    """更新 LLM 配置并持久化到 .env。"""
    if body.api_key is not None:
        _update_env("RESEARCH_OS_LLM_API_KEY", body.api_key)
        settings.llm_api_key = body.api_key

    if body.base_url is not None:
        _update_env("RESEARCH_OS_LLM_BASE_URL", body.base_url)
        settings.llm_base_url = body.base_url

    if body.model is not None:
        _update_env("RESEARCH_OS_LLM_MODEL", body.model)
        settings.llm_model = body.model

    # 重置 LLM provider 单例
    from research_os.services.llm import set_llm_provider as _reset_llm
    _reset_llm(None)

    return await get_llm_config()


# ---- 视频总结配置 ----


class SummarizeConfigResponse(BaseModel):
    enabled: bool = True
    prompt_style: str = "detailed"
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    max_tokens_per_chunk: int = 8000


class SummarizeConfigUpdate(BaseModel):
    enabled: bool | None = None
    prompt_style: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None
    max_tokens_per_chunk: int | None = None


@router.get("/summarize", response_model=SummarizeConfigResponse)
async def get_summarize_config():
    """获取视频总结配置。"""
    return SummarizeConfigResponse(
        enabled=settings.video_summarize_enabled,
        prompt_style=settings.video_summarize_prompt_style,
        api_key=(settings.video_summarize_api_key or "")[:8] + "***" if settings.video_summarize_api_key else "",
        base_url=settings.video_summarize_base_url or "",
        model=settings.video_summarize_model or settings.llm_model or "",
        max_tokens_per_chunk=settings.video_summarize_max_tokens_per_chunk,
    )


@router.put("/summarize", response_model=SummarizeConfigResponse)
async def set_summarize_config(body: SummarizeConfigUpdate):
    """更新视频总结配置并持久化到 .env。"""
    if body.enabled is not None:
        _update_env_bool("RESEARCH_OS_VIDEO_SUMMARIZE_ENABLED", body.enabled)
        settings.video_summarize_enabled = body.enabled

    if body.prompt_style is not None:
        if body.prompt_style not in ("detailed", "concise", "bullet"):
            raise HTTPException(422, "prompt_style 必须是 detailed / concise / bullet 之一")
        _update_env("RESEARCH_OS_VIDEO_SUMMARIZE_PROMPT_STYLE", body.prompt_style)
        settings.video_summarize_prompt_style = body.prompt_style

    if body.api_key is not None:
        _update_env("RESEARCH_OS_VIDEO_SUMMARIZE_API_KEY", body.api_key)
        settings.video_summarize_api_key = body.api_key

    if body.base_url is not None:
        _update_env("RESEARCH_OS_VIDEO_SUMMARIZE_BASE_URL", body.base_url)
        settings.video_summarize_base_url = body.base_url

    if body.model is not None:
        _update_env("RESEARCH_OS_VIDEO_SUMMARIZE_MODEL", body.model)
        settings.video_summarize_model = body.model

    if body.max_tokens_per_chunk is not None:
        _update_env("RESEARCH_OS_VIDEO_SUMMARIZE_MAX_TOKENS_PER_CHUNK", str(body.max_tokens_per_chunk))
        settings.video_summarize_max_tokens_per_chunk = body.max_tokens_per_chunk

    return await get_summarize_config()


# ---- Export Dir ----


@router.get("/export-dir", response_model=ExportDirResponse)
async def get_export_dir():
    """获取当前默认导出目录。"""
    return ExportDirResponse(
        export_dir=str(settings.export_dir.expanduser().resolve())
    )


@router.put("/export-dir", response_model=ExportDirResponse)
async def set_export_dir(body: ExportDirUpdate):
    """更新默认导出目录。

    验证父目录必须存在，然后持久化到 .env 文件。
    """
    target = Path(body.path).expanduser().resolve()

    # 验证父目录存在
    parent = target if target.is_dir() else target.parent
    if not parent.exists():
        raise HTTPException(
            status_code=422,
            detail=f"目录不存在: {parent}",
        )

    # 持久化到 .env
    _update_env("RESEARCH_OS_EXPORT_DIR", str(target))

    # 更新内存中的 settings
    settings.export_dir = target

    return ExportDirResponse(export_dir=str(target))
