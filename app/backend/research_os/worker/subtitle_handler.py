"""Fetch Subtitle handler: 三阶段退化获取字幕（CC → AI → Whisper）。

CC 字幕：B站用户上传的闭路字幕
AI 字幕：B站自动生成的字幕
Whisper：本地 faster-whisper 转写（无字幕时回退）
"""

import json
import logging
import re
import time
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.document import Document, DocumentType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source, SourceType
from research_os.services.pipeline import create_job, write_job_log
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)

# 字幕类型常量
SUB_CC = "cc"
SUB_AI = "ai"
SUB_WHISPER = "whisper"


def _read_env_value(key: str) -> str | None:
    """从 .env 文件直接读取指定 key 的值（绕过 settings 单例）。

    支持 _update_env() 的两种写入格式：KEY="value" 和 KEY=value。
    返回 None 表示 key 不存在或文件不可读。
    """
    try:
        env_path = Path(settings.model_config.get("env_file", ".env"))
        if not env_path.is_absolute():
            env_path = settings.project_root / env_path
        content = env_path.read_text(encoding="utf-8")
        # 匹配 KEY="value" 或 KEY=value（不带引号）
        m = re.search(
            rf"^{re.escape(key)}=[\"']?(.+?)[\"']?\s*$",
            content,
            flags=re.MULTILINE,
        )
        if m:
            return m.group(1).strip()
    except (OSError, FileNotFoundError):
        pass
    return None


@register(JobType.FETCH_SUBTITLE)
async def handle_fetch_subtitle(db: AsyncSession, job: PipelineJob) -> None:
    """获取视频字幕 / 退化逻辑。

    input_refs:
        bvid: B站 BV 号
        cid: 视频 cid（可选）
        title: 视频标题（可选）

    output_refs:
        成功: {subtitle_type: "cc"|"ai", document_id: str, segment_count: int}
        回退: {fallback: "whisper", bvid: str, cid: int}
    """

    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")

    if source.type != SourceType.VIDEO:
        # 非视频 Source 不需要字幕，跳过
        write_job_log(job.id, "Skipped: source is not video type")
        job.output_refs = {"skipped": True}
        return

    input_refs = job.input_refs or {}
    bvid = input_refs.get("bvid")
    if not bvid:
        # 尝试从 source URL 提取
        from research_os.worker.fetch_handler import _extract_bvid

        bvid = _extract_bvid(source.url) if source.url else None
        if not bvid:
            raise ValueError("Cannot find BVID for subtitle fetching")

    cid_val = input_refs.get("cid", 0)
    page = input_refs.get("page")  # 分P页码
    title = input_refs.get("title", source.title or source.url)

    write_job_log(job.id, f"Fetching subtitles for BV: {bvid}" + (f" (P{page})" if page else ""))

    # 创建 B站 API session
    from research_os.services.bilibili_api import BiliSession
    from research_os.services.bilibili_sub import (
        NoSubtitleError,
        download_subtitle,
        list_available_subtitles,
        pick_best_subtitle,
    )

    # 将 CID=0 按缺失处理（0 是 B站 API 表示无效 CID 的默认值）
    subtitle_cid: int | None = cid_val if cid_val else None

    cookie = _read_env_value("RESEARCH_OS_BILIBILI_COOKIE") or settings.bilibili_cookie or ""
    session = BiliSession(cookie=cookie)
    try:
        # 第 1 层：尝试 CC 字幕（优先使用 FETCH 阶段传入的 CID）
        cc_doc = await _try_subtitle(
            db, job, source, session, bvid, title, page=page, cid=subtitle_cid, is_ai=False
        )
        if cc_doc:
            job.output_refs = {
                "subtitle_type": SUB_CC,
                "document_id": cc_doc.id,
                "bvid": bvid,
            }
            write_job_log(job.id, f"CC subtitle: document={cc_doc.id}")
            return

        # 第 2 层：尝试 AI 字幕
        ai_doc = await _try_subtitle(
            db, job, source, session, bvid, title, page=page, cid=subtitle_cid, is_ai=True
        )
        if ai_doc:
            job.output_refs = {
                "subtitle_type": SUB_AI,
                "document_id": ai_doc.id,
                "bvid": bvid,
            }
            write_job_log(job.id, f"AI subtitle: document={ai_doc.id}")
            return

        # 第 3 层：回退到 Whisper
        write_job_log(job.id, "No subtitle available, falling back to Whisper")
        whisper_input_refs: dict = {"bvid": bvid, "cid": cid_val}
        if page is not None:
            whisper_input_refs["page"] = page
        extract_job = await create_job(
            db,
            job.source_id,
            JobType.EXTRACT_AUDIO,
            input_refs=whisper_input_refs,
            priority=0,
        )
        job.output_refs = {
            "fallback": SUB_WHISPER,
            "bvid": bvid,
            "extract_audio_job_id": extract_job.id,
        }
        write_job_log(job.id, f"Created EXTRACT_AUDIO job: {extract_job.id}")

    except (NoSubtitleError, Exception) as e:
        # B站 API 完全不可用 → 直接回退到 Whisper
        logger.warning("Subtitle API error for %s: %s", bvid, e)
        write_job_log(job.id, f"Subtitle API error: {e}, falling back to Whisper")
        whisper_input_refs = {"bvid": bvid, "cid": cid_val}
        if page is not None:
            whisper_input_refs["page"] = page
        extract_job = await create_job(
            db,
            job.source_id,
            JobType.EXTRACT_AUDIO,
            input_refs=whisper_input_refs,
            priority=0,
        )
        job.output_refs = {
            "fallback": SUB_WHISPER,
            "bvid": bvid,
            "error": str(e),
            "extract_audio_job_id": extract_job.id,
        }
    finally:
        session.close()


async def _try_subtitle(
    db: AsyncSession,
    job: PipelineJob,
    source: Source,
    session,
    bvid: str,
    title: str,
    *,
    page: int | None = None,
    cid: int | None = None,
    is_ai: bool,
) -> Document | None:
    """尝试获取指定类型字幕，成功返回 Document，失败返回 None。"""
    from research_os.services.bilibili_sub import (
        download_subtitle,
        list_available_subtitles,
        pick_best_subtitle,
    )

    try:
        time.sleep(0.5)  # 请求间隔，避免被限流
        subtitles = list_available_subtitles(session, bvid, page=page, cid=cid)

        if not subtitles:
            label = "AI" if is_ai else "CC"
            write_job_log(job.id, f"No {label} subtitles available")
            return None

        # 按类型过滤
        if is_ai:
            filtered = [s for s in subtitles if s.get("is_ai", False)]
        else:
            filtered = [s for s in subtitles if not s.get("is_ai", False)]

        if not filtered:
            label = "AI" if is_ai else "CC"
            write_job_log(job.id, f"No {label} subtitles after filtering ({len(subtitles)} total)")
            return None

        best = pick_best_subtitle(filtered)
        if not best:
            return None

        body = download_subtitle(session, best["subtitle_url"])
        if not body:
            return None

        # 拼接文本
        full_text = "\n\n".join(
            seg.get("content", "") for seg in body
        )

        # 序列化含时间戳的 segments 元数据
        segments_json = json.dumps(body, ensure_ascii=False)

        parser = "bilibili-ai" if is_ai else "bilibili-cc"
        doc = Document(
            source_id=job.source_id,
            document_type=DocumentType.TRANSCRIPT,
            title=f"Subtitles: {title}",
            content=full_text,
            doc_metadata=segments_json,
            language="zh",
            parser=parser,
        )
        db.add(doc)
        await db.commit()
        await db.refresh(doc)

        label = "AI" if is_ai else "CC"
        write_job_log(
            job.id,
            f"{label} subtitle saved: {len(body)} segments, document={doc.id}",
        )
        return doc

    except Exception as e:
        label = "AI" if is_ai else "CC"
        write_job_log(job.id, f"{label} subtitle failed: {e}")
        return None
