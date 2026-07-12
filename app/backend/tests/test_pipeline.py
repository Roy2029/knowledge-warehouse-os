"""Pipeline Engine 单元测试。"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.pipeline_job import JobStatus, JobType, PipelineJob
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.services.pipeline import (
    acquire_lock,
    create_job,
    get_next_pending_job,
    mark_job_retry_or_fail,
    mark_job_success,
    recover_timed_out_jobs,
    release_lock,
)


@pytest.fixture
async def source(db: AsyncSession) -> Source:
    src = Source(type=SourceType.ARTICLE, url="https://example.com", status=SourceStatus.NEW)
    db.add(src)
    await db.commit()
    return src


@pytest.mark.asyncio
async def test_create_job(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)
    assert job.id is not None
    assert job.status == JobStatus.PENDING
    assert job.source_id == source.id


@pytest.mark.asyncio
async def test_get_next_pending_job_by_priority(db: AsyncSession, source: Source):
    low = await create_job(db, source.id, JobType.FETCH, priority=0)
    high = await create_job(db, source.id, JobType.PARSE, priority=10)

    next_job = await get_next_pending_job(db)
    assert next_job is not None
    assert next_job.id == high.id  # 高优先级先出


@pytest.mark.asyncio
async def test_acquire_lock_success(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)
    acquired = await acquire_lock(db, job, "worker-1")
    assert acquired
    assert job.status == JobStatus.RUNNING
    assert job.locked_by == "worker-1"
    assert job.locked_at is not None


@pytest.mark.asyncio
async def test_acquire_lock_fails_when_locked(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)

    # Worker 1 获取
    acquired1 = await acquire_lock(db, job, "worker-1")
    assert acquired1

    # Worker 2 尝试
    acquired2 = await acquire_lock(db, job, "worker-2")
    assert not acquired2


@pytest.mark.asyncio
async def test_release_lock(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)
    await acquire_lock(db, job, "worker-1")
    await release_lock(db, job)

    assert job.locked_by is None
    assert job.locked_at is None


@pytest.mark.asyncio
async def test_recover_timed_out_jobs(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)

    # 模拟运行中但锁超时（设置为 1 小时前）
    job.status = JobStatus.RUNNING
    job.locked_by = "dead-worker"
    job.locked_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db.commit()

    recovered = await recover_timed_out_jobs(db, "worker-2")
    assert recovered == 1

    # 验证状态已重置
    await db.refresh(job)
    assert job.status == JobStatus.PENDING
    assert job.locked_by is None


@pytest.mark.asyncio
async def test_retry_when_attempts_remaining(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)
    job.attempts = 1  # 已尝试 1 次
    await db.commit()

    status = await mark_job_retry_or_fail(db, job, "Network timeout")
    assert status == JobStatus.PENDING  # 重试时改回 PENDING，worker 会重新拾取
    assert job.attempts == 2
    assert job.run_after is not None


@pytest.mark.asyncio
async def test_fail_when_max_attempts_reached(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.FETCH)
    job.attempts = 2  # 已尝试 2 次，max=3
    await db.commit()

    status = await mark_job_retry_or_fail(db, job, "Permanent failure")
    assert status == JobStatus.FAILED
    assert job.attempts == 3
    assert job.finished_at is not None


@pytest.mark.asyncio
async def test_mark_success_and_cascade(db: AsyncSession, source: Source):
    """测试 fetch 成功自动创建 parse job。"""
    job = await create_job(db, source.id, JobType.FETCH)
    await acquire_lock(db, job, "worker-1")
    await mark_job_success(db, job)

    assert job.status == JobStatus.SUCCESS

    # 验证自动创建了 parse job
    from sqlalchemy import select

    stmt = select(PipelineJob).where(
        PipelineJob.source_id == source.id,
        PipelineJob.job_type == JobType.PARSE,
    )
    result = await db.execute(stmt)
    parse_job = result.scalar_one_or_none()
    assert parse_job is not None
    assert parse_job.status == JobStatus.PENDING


@pytest.mark.asyncio
async def test_mark_success_updates_source_status(db: AsyncSession, source: Source):
    job = await create_job(db, source.id, JobType.PARSE)
    await acquire_lock(db, job, "worker-1")
    await mark_job_success(db, job)

    await db.refresh(source)
    assert source.status == SourceStatus.PARSED


@pytest.mark.asyncio
async def test_video_source_fetch_cascade_to_extract_audio(db: AsyncSession):
    """验证 video Source 的新链路：FETCH → FETCH_SUBTITLE，回退场景 EXTRACT_AUDIO → TRANSCRIBE → SUMMARIZE → PARSE。"""
    from sqlalchemy import select

    video_src = Source(
        type=SourceType.VIDEO,
        url="https://www.bilibili.com/video/BV1xx411c7mD",
        status=SourceStatus.NEW,
    )
    db.add(video_src)
    await db.commit()

    # 创建 FETCH job
    fetch_job = await create_job(db, video_src.id, JobType.FETCH)
    fetch_job.output_refs = {"bvid": "BV1xx411c7mD", "cid": 12345}
    await db.commit()

    await acquire_lock(db, fetch_job, "worker-1")
    await mark_job_success(db, fetch_job)

    # 验证 video source 的 FETCH 后创建的是 FETCH_SUBTITLE 而不是 PARSE
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.FETCH_SUBTITLE,
    )
    result = await db.execute(stmt)
    subtitle_job = result.scalar_one_or_none()
    assert subtitle_job is not None, "Video source should cascade FETCH → FETCH_SUBTITLE"
    assert subtitle_job.status == JobStatus.PENDING
    assert subtitle_job.input_refs == {"bvid": "BV1xx411c7mD", "cid": 12345}

    # 验证没有创建 PARSE job（对 video source 而言）
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.PARSE,
    )
    result = await db.execute(stmt)
    parse_job = result.scalar_one_or_none()
    assert parse_job is None, "Video source FETCH should NOT cascade to PARSE"

    # 模拟 EXTRACT_AUDIO 成功 → 应 cascade 到 TRANSCRIBE
    # 首先需要创建一个 EXTRACT_AUDIO job（模拟无字幕回退场景）
    extract_job = await create_job(db, video_src.id, JobType.EXTRACT_AUDIO)
    extract_job.output_refs = {"asset_id": "mock_asset_1", "bvid": "BV1xx411c7mD"}
    await db.commit()
    await acquire_lock(db, extract_job, "worker-1")
    await mark_job_success(db, extract_job)

    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.TRANSCRIBE,
    )
    result = await db.execute(stmt)
    transcribe_job = result.scalar_one_or_none()
    assert transcribe_job is not None, "EXTRACT_AUDIO should cascade to TRANSCRIBE"
    assert transcribe_job.status == JobStatus.PENDING

    # 模拟 TRANSCRIBE 成功 → 应 cascade 到 SUMMARIZE（视频总结）
    transcribe_job.output_refs = {"document_id": "mock_doc_1"}
    await db.commit()
    await acquire_lock(db, transcribe_job, "worker-1")
    await mark_job_success(db, transcribe_job)

    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.SUMMARIZE,
    )
    result = await db.execute(stmt)
    summarize_job = result.scalar_one_or_none()
    assert summarize_job is not None, "TRANSCRIBE should cascade to SUMMARIZE for video"
    assert summarize_job.status == JobStatus.PENDING

    # 模拟 SUMMARIZE 成功 → 应 cascade 到 PARSE（进入文本处理流水线）
    summarize_job.output_refs = {"document_id": "mock_doc_1", "summary_length": 500}
    await db.commit()
    await acquire_lock(db, summarize_job, "worker-1")
    await mark_job_success(db, summarize_job)

    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.PARSE,
    )
    result = await db.execute(stmt)
    parse_job_2 = result.scalar_one_or_none()
    assert parse_job_2 is not None, "SUMMARIZE should cascade to PARSE"
    assert parse_job_2.status == JobStatus.PENDING


@pytest.mark.asyncio
async def test_article_source_fetch_cascade_to_parse(db: AsyncSession, source: Source):
    """验证 article Source FETCH → PARSE cascade 不变。"""
    from sqlalchemy import select

    # source fixture is type=ARTICLE
    job = await create_job(db, source.id, JobType.FETCH)
    job.output_refs = {"asset_id": "mock_asset"}
    await db.commit()

    await acquire_lock(db, job, "worker-1")
    await mark_job_success(db, job)

    stmt = select(PipelineJob).where(
        PipelineJob.source_id == source.id,
        PipelineJob.job_type == JobType.PARSE,
    )
    result = await db.execute(stmt)
    parse_job = result.scalar_one_or_none()
    assert parse_job is not None, "Article source should cascade FETCH → PARSE"


@pytest.mark.asyncio
async def test_video_fetch_cascade_to_fetch_subtitle(db: AsyncSession):
    """验证 video Source FETCH → FETCH_SUBTITLE cascade。"""
    from sqlalchemy import select

    video_src = Source(
        type=SourceType.VIDEO,
        url="https://www.bilibili.com/video/BV1xx411c7mD",
        status=SourceStatus.NEW,
    )
    db.add(video_src)
    await db.commit()

    fetch_job = await create_job(db, video_src.id, JobType.FETCH)
    fetch_job.output_refs = {"bvid": "BV1xx411c7mD", "cid": 12345}
    await db.commit()

    await acquire_lock(db, fetch_job, "worker-1")
    await mark_job_success(db, fetch_job)

    # 验证 FETCH → FETCH_SUBTITLE（不再是 EXTRACT_AUDIO）
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.FETCH_SUBTITLE,
    )
    result = await db.execute(stmt)
    subtitle_job = result.scalar_one_or_none()
    assert subtitle_job is not None, "Video FETCH should cascade to FETCH_SUBTITLE"
    assert subtitle_job.status == JobStatus.PENDING

    # 验证不再创建 EXTRACT_AUDIO
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.EXTRACT_AUDIO,
    )
    result = await db.execute(stmt)
    extract_job = result.scalar_one_or_none()
    assert extract_job is None, "Video FETCH should NOT cascade to EXTRACT_AUDIO"

    # 验证 Source 状态为 FETCHED
    await db.refresh(video_src)
    assert video_src.status == SourceStatus.FETCHED


@pytest.mark.asyncio
async def test_fetch_subtitle_success_cascade_to_summarize(db: AsyncSession):
    """验证字幕获取成功后 FETCH_SUBTITLE → SUMMARIZE。"""
    from sqlalchemy import select

    video_src = Source(
        type=SourceType.VIDEO,
        url="https://www.bilibili.com/video/BV1xx411c7mD",
        status=SourceStatus.NEW,
    )
    db.add(video_src)
    await db.commit()

    # 模拟 FETCH_SUBTITLE 成功获取字幕
    subtitle_job = await create_job(db, video_src.id, JobType.FETCH_SUBTITLE)
    subtitle_job.output_refs = {
        "subtitle_type": "cc",
        "document_id": "mock_doc_1",
        "bvid": "BV1xx411c7mD",
    }
    await db.commit()

    await acquire_lock(db, subtitle_job, "worker-1")
    await mark_job_success(db, subtitle_job)

    # 验证创建了 SUMMARIZE job
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.SUMMARIZE,
    )
    result = await db.execute(stmt)
    summarize_job = result.scalar_one_or_none()
    assert summarize_job is not None, "FETCH_SUBTITLE success should cascade to SUMMARIZE"
    assert summarize_job.status == JobStatus.PENDING


@pytest.mark.asyncio
async def test_fetch_subtitle_fallback_no_cascade(db: AsyncSession):
    """验证字幕获取失败时不在 mark_job_success 中额外创建 job。"""
    from sqlalchemy import select

    video_src = Source(
        type=SourceType.VIDEO,
        url="https://www.bilibili.com/video/BV1xx411c7mD",
        status=SourceStatus.NEW,
    )
    db.add(video_src)
    await db.commit()

    # 模拟 FETCH_SUBTITLE 回退到 Whisper（output_refs 无 document_id）
    subtitle_job = await create_job(db, video_src.id, JobType.FETCH_SUBTITLE)
    subtitle_job.output_refs = {
        "fallback": "whisper",
        "bvid": "BV1xx411c7mD",
        "extract_audio_job_id": "mock_extract_job",
    }
    await db.commit()

    await acquire_lock(db, subtitle_job, "worker-1")
    await mark_job_success(db, subtitle_job)

    # 验证未创建 SUMMARIZE（因为无 document_id）
    stmt = select(PipelineJob).where(
        PipelineJob.source_id == video_src.id,
        PipelineJob.job_type == JobType.SUMMARIZE,
    )
    result = await db.execute(stmt)
    summarize_job = result.scalar_one_or_none()
    assert summarize_job is None, (
        "FETCH_SUBTITLE fallback should NOT cascade to SUMMARIZE"
    )


def test_worker_lock_timeout_default():
    """验证 worker_lock_timeout 默认值为 300 秒（5 分钟）。"""
    from research_os.config import Settings

    # 创建一个无 env 文件覆盖的 Settings 实例
    s = Settings(_env_file=None)
    assert s.worker_lock_timeout == 300, (
        f"Expected worker_lock_timeout=300, got {s.worker_lock_timeout}"
    )
