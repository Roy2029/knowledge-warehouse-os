"""Source API 路由。"""

import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.api.schemas import (
    ExportBatchRequest,
    ExportCollectionRequest,
    ExportResponse,
    ExportSourceRequest,
    ImportFilesRequest,
    ImportFilesResponse,
    JobResponse,
    SourceCreate,
    SourceDetailResponse,
    SourceResponse,
    SourceUpdate,
)
from research_os.config import settings
from research_os.models import (
    Asset,
    Chunk,
    Collection,
    Document,
    PipelineJob,
    Source,
    SourceStatus,
    SourceType,
    StudySessionDocument,
    TopicDocument,
)
from research_os.models.asset import AssetType
from research_os.models.document import DocumentType
from research_os.models.base import get_db
from research_os.models.pipeline_job import JobType, JobStatus
from research_os.services.pipeline import create_job, get_active_jobs_for_source
from research_os.services.export import export_single_source, export_batch_sources, export_collection_sources

router = APIRouter(prefix="/sources", tags=["sources"])

# --- URL 类型自动检测 ---

_VIDEO_PATTERNS: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"bilibili\.com/video/(BV[a-zA-Z0-9]+)"), "video", "bilibili"),
    (re.compile(r"b23\.tv/"), "video", "bilibili"),  # B站短链接
    (re.compile(r"youtube\.com/watch\?v="), "video", "youtube"),
    (re.compile(r"youtu\.be/"), "video", "youtube"),
]

_XHS_NOTE_PATTERN: tuple[re.Pattern, str, str] = (
    re.compile(r"xiaohongshu\.com/(?:explore|discovery/item|user/profile)/"),
    "xhs_note",
    "xiaohongshu",
)


def _detect_source_type(url: str) -> tuple[str, str | None]:
    """根据 URL 自动检测 Source 类型和平台。

    Returns:
        (type, platform) 元组，type 为 "video"/"article" 等
    """
    if not url:
        return ("article", None)

    for pattern, src_type, platform in _VIDEO_PATTERNS:
        if pattern.search(url):
            return (src_type, platform)

    # 检测小红书图文笔记链接
    if _XHS_NOTE_PATTERN[0].search(url):
        return (_XHS_NOTE_PATTERN[1], _XHS_NOTE_PATTERN[2])

    return ("article", None)


@router.post("", response_model=SourceResponse, status_code=201)
async def create_source(
    body: SourceCreate,
    db: AsyncSession = Depends(get_db),
):
    # 检查重复 URL
    if body.url:
        stmt = select(Source).where(Source.url == body.url)
        result = await db.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"URL already exists: source_id={existing.id}",
            )

    # 验证 collection_id
    if body.collection_id:
        col = await db.get(Collection, body.collection_id)
        if col is None:
            raise HTTPException(status_code=400, detail="Collection not found")

    # 从 URL 提取域名/平台，并自动检测类型
    platform = None
    detected_type = "article"
    if body.url:
        from urllib.parse import urlparse

        parsed = urlparse(body.url)
        platform = parsed.netloc
        detected_type, detected_platform = _detect_source_type(body.url)
        if detected_platform:
            platform = detected_platform

    src_type = SourceType(body.type or detected_type)

    src = Source(
        type=src_type,
        url=body.url,
        platform=platform,
        collection_id=body.collection_id,
        tags=body.tags,
        status=SourceStatus.NEW,
    )
    db.add(src)
    await db.commit()
    await db.refresh(src)

    # 根据 Source 类型自动触发对应的 FETCH job
    if src_type == SourceType.XHS_NOTE:
        await create_job(db, src.id, JobType.FETCH_XHS)
    else:
        await create_job(db, src.id, JobType.FETCH)
    src.status = SourceStatus.FETCHING
    await db.commit()

    return _to_response(src)


@router.get("", response_model=dict)
async def list_sources(
    collection_id: str | None = Query(None),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Source)

    if collection_id:
        stmt = stmt.where(Source.collection_id == collection_id)
    if status:
        stmt = stmt.where(Source.status == status)

    # 总数
    count_stmt = select(func.count()).select_from(stmt.subquery())
    count_result = await db.execute(count_stmt)
    total = count_result.scalar() or 0

    # 分页
    stmt = stmt.order_by(Source.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(stmt)
    sources = result.scalars().all()

    return {
        "items": [_to_response(s) for s in sources],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{source_id}", response_model=SourceDetailResponse)
async def get_source(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    # 加载关联
    await db.refresh(src, ["assets", "documents", "pipeline_jobs"])

    from research_os.api.schemas import AssetResponse, DocumentResponse

    return SourceDetailResponse(
        **_to_response(src).model_dump(),
        assets=[AssetResponse.model_validate(a) for a in src.assets],
        documents=[DocumentResponse.model_validate(d) for d in src.documents],
        pipeline_jobs=[JobResponse.model_validate(j) for j in src.pipeline_jobs],
    )


@router.patch("/{source_id}", response_model=SourceResponse)
async def update_source(
    source_id: str,
    body: SourceUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新 Source 的字段（collection_id、title、author 等）。"""
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    if "collection_id" in body.model_fields_set:
        if body.collection_id is None:
            src.collection_id = None
        else:
            col = await db.get(Collection, body.collection_id)
            if col is None:
                raise HTTPException(status_code=400, detail="Collection not found")
            src.collection_id = body.collection_id

    if body.url is not None:
        src.url = body.url
    if body.title is not None:
        src.title = body.title
    if body.author is not None:
        src.author = body.author
    if body.tags is not None:
        src.tags = body.tags

    await db.commit()
    await db.refresh(src)
    return _to_response(src)


@router.delete("/{source_id}", status_code=204)
async def delete_source(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    """删除 Source 及其所有关联数据（级联清理）。

    清理顺序：PipelineJob → Chunk → Document → Asset → Source
    """
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    # 1. 删除 PipelineJob 记录
    await db.execute(
        delete(PipelineJob).where(PipelineJob.source_id == source_id)
    )

    # 2. 获取该 Source 的所有 Document ID
    doc_stmt = select(Document.id).where(Document.source_id == source_id)
    doc_result = await db.execute(doc_stmt)
    doc_ids = [row[0] for row in doc_result.fetchall()]

    if doc_ids:
        # 2a. 删除 topic_documents 关联
        await db.execute(
            delete(TopicDocument).where(TopicDocument.document_id.in_(doc_ids))
        )
        # 2b. 删除 study_session_documents 关联
        await db.execute(
            delete(StudySessionDocument).where(StudySessionDocument.document_id.in_(doc_ids))
        )
        # 2c. 删除 Chunk 记录
        await db.execute(
            delete(Chunk).where(Chunk.document_id.in_(doc_ids))
        )
        # 2d. 删除 Document 记录
        await db.execute(
            delete(Document).where(Document.source_id == source_id)
        )

    # 3. 删除 Asset 文件和记录
    asset_stmt = select(Asset).where(Asset.source_id == source_id)
    asset_result = await db.execute(asset_stmt)
    assets = asset_result.scalars().all()

    for asset in assets:
        file_path = settings.data_dir / asset.storage_uri
        if file_path.exists():
            try:
                file_path.unlink()
            except OSError:
                pass

    await db.execute(
        delete(Asset).where(Asset.source_id == source_id)
    )

    # 4. 删除 Source
    await db.delete(src)
    await db.commit()


@router.post("/{source_id}/process", response_model=JobResponse, status_code=202)
async def trigger_process(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    """手动触发 Source 处理流程。如果已有活跃 job 则返回冲突。"""
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    # 检查是否已有活跃 job
    active_jobs = await get_active_jobs_for_source(db, source_id)
    if active_jobs:
        raise HTTPException(
            status_code=409,
            detail=f"Source 已有 {len(active_jobs)} 个活跃 job（pending/running），"
                   f"请等待其完成或调用 /retry",
        )

    # 根据 Source 类型选择初始 JobType
    if src.type == SourceType.XHS_NOTE:
        first_job_type = JobType.FETCH_XHS
    else:
        first_job_type = JobType.FETCH
    job = await create_job(db, source_id, first_job_type)
    src.status = SourceStatus.FETCHING
    await db.commit()

    return JobResponse.model_validate(job)


@router.post("/{source_id}/retry", response_model=JobResponse, status_code=202)
async def retry_source(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    """重试失败的 Source 处理。定位最后失败的 stage 并从此重试。"""
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    # 检查是否已有活跃 job
    active_jobs = await get_active_jobs_for_source(db, source_id)
    if active_jobs:
        raise HTTPException(
            status_code=409,
            detail=f"Source 已有 {len(active_jobs)} 个活跃 job，请等待其完成",
        )

    # 找到最后一个失败的 job，从该 stage 重试；若无失败 job 则根据 Source 类型选择初始 stage
    failed_stmt = (
        select(PipelineJob)
        .where(
            PipelineJob.source_id == source_id,
            PipelineJob.status == JobStatus.FAILED,
        )
        .order_by(PipelineJob.created_at.desc())
        .limit(1)
    )
    failed_result = await db.execute(failed_stmt)
    last_failed = failed_result.scalar_one_or_none()

    if last_failed:
        retry_type = last_failed.job_type
        input_refs = last_failed.input_refs
    else:
        # 根据 Source 类型选择初始 JobType
        if src.type == SourceType.XHS_NOTE:
            retry_type = JobType.FETCH_XHS
        else:
            retry_type = JobType.FETCH
        input_refs = None

    job = await create_job(db, source_id, retry_type, input_refs=input_refs)
    src.status = SourceStatus.FETCHING
    await db.commit()

    return JobResponse.model_validate(job)


@router.get("/{source_id}/jobs", response_model=list[JobResponse])
async def list_source_jobs(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    stmt = (
        select(PipelineJob)
        .where(PipelineJob.source_id == source_id)
        .order_by(PipelineJob.created_at.desc())
    )
    result = await db.execute(stmt)
    jobs = result.scalars().all()
    return [JobResponse.model_validate(j) for j in jobs]


@router.post("/{source_id}/continue", response_model=JobResponse, status_code=202)
async def continue_processing(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    """对已 PARSED 的 Source 手动触发继续处理（chunk → embed）。"""
    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    from research_os.services.pipeline import create_job

    # 查找已有的 document
    stmt = (
        select(PipelineJob)
        .where(
            PipelineJob.source_id == source_id,
            PipelineJob.job_type == JobType.PARSE,
            PipelineJob.status == JobStatus.SUCCESS,
        )
        .order_by(PipelineJob.created_at.desc())
        .limit(1)
    )
    result = await db.execute(stmt)
    last_parse = result.scalar_one_or_none()

    if last_parse and last_parse.output_refs and "document_id" in last_parse.output_refs:
        document_id = last_parse.output_refs["document_id"]
    else:
        # fallback: 从 source.documents 取最新的
        await db.refresh(src, ["documents"])
        if not src.documents:
            raise HTTPException(
                status_code=400,
                detail="Source has no documents yet. Process the source first.",
            )
        document_id = src.documents[0].id

    job = await create_job(
        db,
        source_id,
        JobType.CHUNK,
        input_refs={"document_id": document_id},
    )
    src.status = SourceStatus.CHUNKING
    await db.commit()

    return JobResponse.model_validate(job)


@router.get("/{source_id}/documents", response_model=list)
async def list_source_documents(
    source_id: str,
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import select as sa_select

    from research_os.api.schemas import DocumentResponse
    from research_os.models.document import Document

    src = await db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found")

    stmt = sa_select(Document).where(Document.source_id == source_id).order_by(Document.created_at)
    result = await db.execute(stmt)
    docs = result.scalars().all()
    return [DocumentResponse.model_validate(d) for d in docs]


@router.post("/import-files", response_model=ImportFilesResponse, status_code=201)
async def import_files(
    body: ImportFilesRequest,
    db: AsyncSession = Depends(get_db),
):
    """批量导入本地文件为 Source。

    将文本内容保存为 Asset → 创建 Source（type=article, platform=local）
    → 创建 Document → 触发 CHUNK pipeline。
    """
    # 验证 Collection 存在
    col = await db.get(Collection, body.collection_id)
    if col is None:
        raise HTTPException(status_code=400, detail="Collection not found")

    assets_dir = settings.assets_dir
    assets_dir.mkdir(parents=True, exist_ok=True)

    created: list[Source] = []

    for file_item in body.files:
        try:
            # 1. 保存文本内容到 Asset 文件
            from research_os.models.base import new_uuid

            asset_id = new_uuid()
            storage_filename = f"{asset_id}_{file_item.name}"
            file_path = assets_dir / storage_filename
            file_path.write_text(file_item.content, encoding="utf-8")

            # 2. 创建 Asset 记录
            asset = Asset(
                id=asset_id,
                source_id="",  # 先占位，创建 Source 后更新
                asset_type=AssetType.RAW_TEXT,
                storage_uri=storage_filename,
                mime_type=file_item.mime_type,
                size=file_item.size or len(file_item.content.encode("utf-8")),
            )

            # 3. 创建 Source
            src = Source(
                type=SourceType.ARTICLE,
                url=None,
                title=file_item.name,
                platform="local",
                collection_id=body.collection_id,
                status=SourceStatus.NEW,
            )
            db.add(src)
            await db.flush()  # 获取 src.id

            # 更新 Asset 的 source_id
            asset.source_id = src.id
            db.add(asset)
            await db.flush()

            # 4. 创建 Document
            doc = Document(
                source_id=src.id,
                asset_id=asset.id,
                document_type=DocumentType.ARTICLE_TEXT,
                title=file_item.name,
                content=file_item.content,
                parser="local_import",
            )
            db.add(doc)
            await db.flush()

            # 5. 触发 CHUNK job
            await create_job(
                db,
                src.id,
                JobType.CHUNK,
                input_refs={"document_id": doc.id},
            )
            src.status = SourceStatus.CHUNKING

            created.append(src)

        except Exception as exc:
            logger.error("Error importing file %s: %s", file_item.name, exc)
            # 继续处理其他文件

    await db.commit()

    # 刷新所有创建的 Source
    for src in created:
        await db.refresh(src)

    skipped = len(body.files) - len(created)
    return ImportFilesResponse(
        sources=[_to_response(s) for s in created],
        skipped=skipped,
        message=f"成功导入 {len(created)} 个文件"
        + (f"，跳过 {skipped} 个" if skipped else ""),
    )


# ---- Export ----


@router.post("/{source_id}/export", response_model=ExportResponse)
async def export_source(
    source_id: str,
    body: ExportSourceRequest = ExportSourceRequest(),
    db: AsyncSession = Depends(get_db),
):
    """导出单个 Source 的所有 Document 和 Asset 到本地。"""
    # 验证 Source 存在
    src = await db.get(Source, source_id)
    if not src:
        raise HTTPException(404, "Source 不存在")

    target_dir = Path(body.target_dir).expanduser().resolve() if body.target_dir else None
    try:
        result = await export_single_source(source_id, db, target_dir)
        return ExportResponse(**result)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except OSError as exc:
        raise HTTPException(422, f"文件写入失败: {exc}")


@router.post("/export-batch", response_model=ExportResponse)
async def export_sources_batch(
    body: ExportBatchRequest,
    db: AsyncSession = Depends(get_db),
):
    """批量导出 Source。"""
    target_dir = Path(body.target_dir).expanduser().resolve() if body.target_dir else None
    try:
        result = await export_batch_sources(
            body.source_ids, db, body.collection_name, target_dir,
        )
        return ExportResponse(**result)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except OSError as exc:
        raise HTTPException(422, f"文件写入失败: {exc}")


@router.post("/export-collection", response_model=ExportResponse)
async def export_collection(
    body: ExportCollectionRequest,
    db: AsyncSession = Depends(get_db),
):
    """一键导出 Collection 中的所有 Source。"""
    target_dir = Path(body.target_dir).expanduser().resolve() if body.target_dir else None
    try:
        result = await export_collection_sources(
            body.collection_id, db, body.collection_name, target_dir,
        )
        return ExportResponse(**result)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except OSError as exc:
        raise HTTPException(422, f"文件写入失败: {exc}")


def _to_response(src: Source) -> SourceResponse:
    return SourceResponse(
        id=src.id,
        type=src.type.value if src.type else "article",
        url=src.url,
        title=src.title,
        author=src.author,
        platform=src.platform,
        collection_id=src.collection_id,
        tags=src.tags,
        language=src.language,
        status=src.status.value if src.status else "new",
        created_at=src.created_at,
        updated_at=src.updated_at,
    )
