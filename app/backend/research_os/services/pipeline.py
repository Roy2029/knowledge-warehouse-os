"""DB-backed Pipeline Engine —— 任务队列、乐观锁、重试、日志。"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.pipeline_job import JobStatus, JobType, PipelineJob
from research_os.models.source import Source, SourceStatus, SourceType

logger = logging.getLogger(__name__)

# Handler 类型：接收 (db, job) → 返回 None
Handler = Callable[[AsyncSession, PipelineJob], None]


# ---------- CRUD ----------


async def create_job(
    db: AsyncSession,
    source_id: str,
    job_type: JobType,
    priority: int = 0,
    run_after: datetime | None = None,
    input_refs: dict | None = None,
) -> PipelineJob:
    """创建一个新的 PipelineJob。"""
    if run_after is None:
        run_after = datetime.now(timezone.utc)
    job = PipelineJob(
        source_id=source_id,
        job_type=job_type,
        status=JobStatus.PENDING,
        priority=priority,
        run_after=run_after,
        input_refs=input_refs,
    )
    db.add(job)
    await db.commit()
    logger.info("Created job %s (type=%s) for source %s", job.id, job_type.value, source_id)
    return job


async def get_active_jobs_for_source(db: AsyncSession, source_id: str) -> list[PipelineJob]:
    """获取某个 source 的所有活跃（pending/running）job。"""
    stmt = (
        select(PipelineJob)
        .where(
            PipelineJob.source_id == source_id,
            PipelineJob.status.in_([JobStatus.PENDING, JobStatus.RUNNING]),
        )
        .order_by(PipelineJob.created_at.desc())
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


# ---------- 资源感知调度 ----------

# JobType → 资源类型映射
_RESOURCE_TYPE_CPU = "cpu"
_RESOURCE_TYPE_GPU = "gpu"

_RESOURCE_TYPES: dict[JobType, str] = {
    JobType.FETCH: _RESOURCE_TYPE_CPU,
    JobType.FETCH_SUBTITLE: _RESOURCE_TYPE_CPU,
    JobType.DOWNLOAD: _RESOURCE_TYPE_CPU,
    JobType.EXTRACT_AUDIO: _RESOURCE_TYPE_CPU,
    JobType.PARSE: _RESOURCE_TYPE_CPU,
    JobType.CLEAN: _RESOURCE_TYPE_CPU,
    JobType.CHUNK: _RESOURCE_TYPE_CPU,
    JobType.CLUSTER: _RESOURCE_TYPE_CPU,
    JobType.SYNC_OBSIDIAN: _RESOURCE_TYPE_CPU,
    JobType.TRANSCRIBE: _RESOURCE_TYPE_GPU,
    JobType.SUMMARIZE: _RESOURCE_TYPE_CPU,
    JobType.EMBED: _RESOURCE_TYPE_GPU,
    JobType.FETCH_XHS: _RESOURCE_TYPE_CPU,
    JobType.OCR_XHS: _RESOURCE_TYPE_GPU,
    JobType.MERGE_XHS: _RESOURCE_TYPE_CPU,
}


def _get_resource_type(job_type: JobType) -> str:
    """返回 JobType 对应的资源类型。"""
    return _RESOURCE_TYPES.get(job_type, _RESOURCE_TYPE_CPU)


async def _count_running_gpu_jobs(db: AsyncSession) -> int:
    """统计当前处于 RUNNING 状态的 GPU 任务数。"""
    gpu_types = [jt for jt, rt in _RESOURCE_TYPES.items() if rt == _RESOURCE_TYPE_GPU]
    stmt = select(PipelineJob).where(
        PipelineJob.status == JobStatus.RUNNING,
        PipelineJob.job_type.in_(gpu_types),
    )
    result = await db.execute(stmt)
    return len(result.scalars().all())


async def get_next_pending_job(
    db: AsyncSession,
    resource_type: str | None = None,
) -> PipelineJob | None:
    """获取下一个待执行 Job（按 priority 降序 + run_after 时间）。

    Args:
        resource_type: 可选，过滤资源类型（"cpu"/"gpu"）。为 None 时不限制。
    """
    now = datetime.now(timezone.utc)
    stmt = select(PipelineJob).where(
        PipelineJob.status == JobStatus.PENDING,
        PipelineJob.run_after <= now,
    )

    if resource_type:
        types = [
            jt for jt, rt in _RESOURCE_TYPES.items() if rt == resource_type
        ]
        if types:
            stmt = stmt.where(PipelineJob.job_type.in_(types))

    stmt = stmt.order_by(
        PipelineJob.priority.desc(), PipelineJob.created_at.asc()
    ).limit(1)

    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def update_job_status(
    db: AsyncSession,
    job: PipelineJob,
    status: JobStatus,
    **kwargs,
) -> None:
    """更新 Job 状态和附加字段。"""
    job.status = status
    for key, value in kwargs.items():
        setattr(job, key, value)
    await db.commit()


# ---------- 乐观锁 ----------


async def acquire_lock(db: AsyncSession, job: PipelineJob, worker_id: str) -> bool:
    """尝试使用乐观锁获取 Job 执行权。"""
    now = datetime.now(timezone.utc)
    stmt = (
        update(PipelineJob)
        .where(
            PipelineJob.id == job.id,
            PipelineJob.locked_by.is_(None),  # 未加锁
        )
        .values(
            locked_by=worker_id,
            locked_at=now,
            status=JobStatus.RUNNING,
            started_at=now,
        )
    )
    result = await db.execute(stmt)
    if result.rowcount == 0:
        return False
    # 更新内存中的 job 对象
    job.locked_by = worker_id
    job.locked_at = now
    job.status = JobStatus.RUNNING
    job.started_at = now
    await db.commit()
    return True


async def release_lock(db: AsyncSession, job: PipelineJob) -> None:
    """释放 Job 锁。"""
    job.locked_by = None
    job.locked_at = None
    await db.commit()


# ---------- 超时恢复 ----------


async def recover_timed_out_jobs(db: AsyncSession, worker_id: str) -> int:
    """恢复超时锁的 Job（Worker 崩溃后僵死）。"""
    timeout_threshold = datetime.now(timezone.utc) - timedelta(
        seconds=settings.worker_lock_timeout
    )
    stmt = (
        update(PipelineJob)
        .where(
            PipelineJob.status == JobStatus.RUNNING,
            PipelineJob.locked_at <= timeout_threshold,
        )
        .values(
            status=JobStatus.PENDING,
            locked_by=None,
            locked_at=None,
        )
    )
    result = await db.execute(stmt)
    await db.commit()
    if result.rowcount > 0:
        logger.warning(
            "%s recovered %d timed-out job(s)", worker_id, result.rowcount
        )
    return result.rowcount


# ---------- 重试 ----------


async def mark_job_retry_or_fail(
    db: AsyncSession,
    job: PipelineJob,
    error_message: str,
) -> JobStatus:
    """根据 attempts 判断是重试还是永久失败。"""
    job.attempts += 1
    job.error_message = error_message

    if job.attempts < job.max_attempts:
        job.status = JobStatus.PENDING  # 改回 PENDING，worker loop 会重新拾取
        job.run_after = datetime.now(timezone.utc) + timedelta(
            seconds=settings.job_retry_delay
        )
        await release_lock(db, job)
        logger.info("Job %s retry %d/%d (re-queued as PENDING)", job.id, job.attempts, job.max_attempts)
    else:
        job.status = JobStatus.FAILED
        job.finished_at = datetime.now(timezone.utc)
        await release_lock(db, job)
        logger.error("Job %s permanently failed after %d attempts", job.id, job.attempts)

    await db.commit()
    return job.status


async def mark_job_permanent_failure(
    db: AsyncSession,
    job: PipelineJob,
    error_message: str,
) -> None:
    """将 Job 标记为永久失败：不重试、不消耗重试次数。

    用于确定性失败（如笔记 404 被删、Cookie 失效），
    重试也无法改变结果，避免白耗重试次数。
    """
    job.status = JobStatus.FAILED
    job.error_message = error_message
    job.finished_at = datetime.now(timezone.utc)
    await release_lock(db, job)
    logger.error("Job %s permanently failed (no retry): %s", job.id, error_message)


async def requeue_job(db: AsyncSession, job: PipelineJob, delay_seconds: int) -> None:
    """将 Job 重新入队：恢复 PENDING 并推迟 run_after（不增加尝试次数）。

    用于配额不足或命中风控冷却等"稍后重试"场景，保持 PENDING 由 worker 重新拾取。
    """
    job.status = JobStatus.PENDING
    job.run_after = datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
    await release_lock(db, job)
    logger.info("Job %s re-queued as PENDING (deferred %ds)", job.id, delay_seconds)


# ---------- 状态机 ----------

# Job 完成后的下一个 Job 映射
# 注意：video Source 的 FETCH 和 FETCH_SUBTITLE 级联在 mark_job_success 中特殊处理
_NEXT_JOB_MAP: dict[JobType, JobType | None] = {
    JobType.FETCH: JobType.PARSE,  # article Source 的默认下一阶段
    JobType.FETCH_SUBTITLE: None,  # 在 mark_job_success 中根据字幕获取结果决定
    JobType.PARSE: JobType.CHUNK,
    JobType.CHUNK: JobType.EMBED,
    JobType.EMBED: None,  # Phase 2 终点
    JobType.DOWNLOAD: JobType.EXTRACT_AUDIO,
    JobType.EXTRACT_AUDIO: JobType.TRANSCRIBE,
    JobType.TRANSCRIBE: JobType.SUMMARIZE,
    JobType.SUMMARIZE: JobType.PARSE,
    JobType.FETCH_XHS: JobType.OCR_XHS,
    JobType.OCR_XHS: JobType.MERGE_XHS,
    JobType.MERGE_XHS: None,  # 在 mark_job_success 中根据 document_id 决定是否级联到 SUMMARIZE
}

# Job 完成后的 Source 状态映射
_JOB_SOURCE_STATUS_MAP: dict[JobType, SourceStatus] = {
    JobType.FETCH: SourceStatus.PARSED,  # article: fetch+parse 合并后直接到 PARSED
    JobType.FETCH_SUBTITLE: SourceStatus.TRANSCRIBED,  # 字幕获取成功 = 文本内容就绪
    JobType.DOWNLOAD: SourceStatus.FETCHED,
    JobType.EXTRACT_AUDIO: SourceStatus.TRANSCRIBING,
    JobType.TRANSCRIBE: SourceStatus.TRANSCRIBED,
    JobType.SUMMARIZE: SourceStatus.PARSED,
    JobType.PARSE: SourceStatus.PARSED,
    JobType.CHUNK: SourceStatus.CHUNKED,
    JobType.EMBED: SourceStatus.READY,
    JobType.CLUSTER: SourceStatus.CLUSTERED,
    JobType.FETCH_XHS: SourceStatus.FETCHED,
    JobType.OCR_XHS: SourceStatus.FETCHED,
    JobType.MERGE_XHS: SourceStatus.PARSED,
}


async def mark_job_success(db: AsyncSession, job: PipelineJob) -> None:
    """标记 Job 成功并自动创建下一阶段 Job。"""
    now = datetime.now(timezone.utc)
    job.status = JobStatus.SUCCESS
    job.finished_at = now
    await release_lock(db, job)

    # 更新 Source 状态
    new_source_status = _JOB_SOURCE_STATUS_MAP.get(job.job_type)
    if new_source_status:
        src = await db.get(Source, job.source_id)
        if src:
            # video Source 的 FETCH 状态应为 FETCHED（而非文章默认的 PARSED）
            if job.job_type == JobType.FETCH and src.type == SourceType.VIDEO:
                src.status = SourceStatus.FETCHED
            else:
                src.status = new_source_status

    await db.commit()

    # 防御：显式从 DB 重新加载 output_refs，确保拿到 handler 写入的值
    await db.refresh(job, ["output_refs"])

    # 自动创建下一阶段 Job，传递 output_refs 作为下一阶段的 input_refs
    # 对于 video Source，FETCH 后走 FETCH_SUBTITLE 而不是 PARSE 或 EXTRACT_AUDIO
    next_type = None
    if job.job_type == JobType.FETCH:
        src = await db.get(Source, job.source_id)
        if src and src.type == SourceType.VIDEO:
            next_type = JobType.FETCH_SUBTITLE
        else:
            next_type = JobType.PARSE
    elif job.job_type == JobType.FETCH_SUBTITLE:
        # 字幕获取成功 → 直接进入 SUMMARIZE
        # 字幕获取失败（fallback）→ handler 已创建 EXTRACT_AUDIO，无需级联
        output = job.output_refs or {}
        if output.get("document_id"):
            next_type = JobType.SUMMARIZE
        else:
            next_type = None  # EXTRACT_AUDIO 已在 handler 中创建
    elif job.job_type == JobType.MERGE_XHS:
        # MERGE_XHS 成功后如果产生了 document_id，级联到 SUMMARIZE
        output = job.output_refs or {}
        if output.get("document_id"):
            next_type = JobType.SUMMARIZE
        else:
            next_type = None
    elif job.job_type == JobType.SUMMARIZE:
        # SUMMARIZE 后根据 Source 类型选择下一阶段：
        # XHS → CHUNK（跳过 PARSE，内容已是结构化 Markdown）
        # 视频 → PARSE（由 _NEXT_JOB_MAP 处理）
        src = await db.get(Source, job.source_id)
        if src and src.type == SourceType.XHS_NOTE:
            next_type = JobType.CHUNK
        else:
            next_type = _NEXT_JOB_MAP.get(job.job_type)
    else:
        next_type = _NEXT_JOB_MAP.get(job.job_type)

    if next_type:
        if not job.output_refs:
            logger.warning(
                "Job %s (type=%s) has empty output_refs, cascading with null input_refs",
                job.id, job.job_type.value,
            )
        # EMBED 是秒级 GPU 任务，给高优先级防止被 TRANSCRIBE（分钟级）堵死
        cascade_priority = 10 if next_type == JobType.EMBED else 0
        await create_job(
            db,
            job.source_id,
            next_type,
            priority=cascade_priority,
            input_refs=job.output_refs,
        )


# ---------- 日志 ----------


def get_log_path(job_id: str) -> Path:
    """返回 Job 对应的日志文件路径。"""
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    return settings.logs_dir / f"{job_id}.log"


def write_job_log(job_id: str, message: str) -> None:
    """向 Job 日志文件追加一行。"""
    log_path = get_log_path(job_id)
    timestamp = datetime.now(timezone.utc).isoformat()
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


# ---------- Worker 主循环 ----------


async def process_job(db: AsyncSession, job: PipelineJob, worker_id: str) -> None:
    """处理单个 Job：获取锁 → 执行 → 写日志 → 更新状态。"""
    # 写入日志
    write_job_log(job.id, f"Worker {worker_id} acquired job type={job.job_type.value}")

    try:
        # 这里由外部 handler 注册表分发
        from research_os.worker.handlers import run_handler

        await run_handler(db, job)
        if job.status in (JobStatus.FAILED, JobStatus.PENDING):
            # handler 短路：已自行处理状态（永久失败 mark_job_permanent_failure
            # 或重新入队 requeue_job），不再走成功/重试逻辑
            return
        await mark_job_success(db, job)
        write_job_log(job.id, "Job completed successfully")
    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        write_job_log(job.id, f"Job failed: {error_msg}")
        await mark_job_retry_or_fail(db, job, error_msg)


async def worker_loop(
    worker_id: str,
    session_factory: Callable[[], AsyncSession],
    stop_event: asyncio.Event | None = None,
) -> None:
    """Worker 主循环：资源感知双队列调度。

    调度策略：
    1. 优先取 CPU 任务（无并发限制）
    2. GPU 任务受 gpu_parallel_limit 限制
    3. 每连续 3 轮 CPU 优先后，给 GPU 一次优先权（防止 GPU 饿死）
    """
    logger.info("Worker %s started, polling every %.1fs", worker_id, settings.worker_poll_interval)

    GPU_FAIRNESS_INTERVAL = 3
    gpu_starvation_counter = 0

    while stop_event is None or not stop_event.is_set():
        async with session_factory() as db:
            try:
                # 先恢复超时锁
                await recover_timed_out_jobs(db, worker_id)

                # 统计正在运行的 GPU 任务数
                gpu_running = await _count_running_gpu_jobs(db)
                gpu_limit = settings.gpu_parallel_limit

                # 检查 GPU 队列是否有待处理 job
                gpu_has_pending = False
                if gpu_running < gpu_limit:
                    pending_gpu = await get_next_pending_job(
                        db, resource_type=_RESOURCE_TYPE_GPU
                    )
                    gpu_has_pending = pending_gpu is not None

                job = None

                # GPU 空闲时无条件优先：防止所有 Worker 都抢 CPU 导致 GPU 空转
                if gpu_running == 0 and gpu_has_pending:
                    job = await get_next_pending_job(
                        db, resource_type=_RESOURCE_TYPE_GPU
                    )
                    if job:
                        logger.debug(
                            "Worker %s picked GPU job (GPU idle, has pending)",
                            worker_id,
                        )
                        gpu_starvation_counter = 0
                    else:
                        gpu_starvation_counter = 0

                # 公平调度：每 3 轮给 GPU 一次优先权（GPU 非空闲时的补充策略）
                if (
                    job is None
                    and gpu_starvation_counter >= GPU_FAIRNESS_INTERVAL
                    and gpu_has_pending
                ):
                    job = await get_next_pending_job(
                        db, resource_type=_RESOURCE_TYPE_GPU
                    )
                    if job:
                        logger.debug(
                            "Worker %s GPU fairness: picking GPU job after %d CPU rounds",
                            worker_id, gpu_starvation_counter,
                        )
                        gpu_starvation_counter = 0
                    else:
                        gpu_starvation_counter = 0

                # 默认：优先取 CPU 任务
                if job is None:
                    job = await get_next_pending_job(
                        db, resource_type=_RESOURCE_TYPE_CPU
                    )
                    if job is not None and gpu_has_pending:
                        # 取了 CPU job，但 GPU 也有等待 → 递增饥饿计数
                        gpu_starvation_counter += 1
                    elif job is None and gpu_has_pending:
                        # CPU 队列空，取 GPU
                        job = await get_next_pending_job(
                            db, resource_type=_RESOURCE_TYPE_GPU
                        )
                        gpu_starvation_counter = 0
                        if job:
                            logger.debug(
                                "Worker %s picked GPU job (gpu_running=%d/%d)",
                                worker_id, gpu_running, gpu_limit,
                            )
                    elif job is None:
                        # 两个队列都空
                        pass
                    elif not gpu_has_pending:
                        # 取了 CPU job，GPU 无等待 → 重置计数器
                        gpu_starvation_counter = 0

                if job is None:
                    await db.close()
                    await asyncio.sleep(settings.worker_poll_interval)
                    continue

                # 乐观锁获取
                acquired = await acquire_lock(db, job, worker_id)
                if not acquired:
                    await db.close()
                    continue

                # 处理
                await process_job(db, job, worker_id)

            except Exception as exc:
                logger.exception("Worker %s error in main loop: %s", worker_id, exc)
                await asyncio.sleep(1)

    logger.info("Worker %s stopped", worker_id)
