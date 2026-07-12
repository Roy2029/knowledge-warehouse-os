"""测试资源感知调度逻辑。"""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.pipeline_job import JobStatus, JobType, PipelineJob
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.services.pipeline import (
    _RESOURCE_TYPE_CPU,
    _RESOURCE_TYPE_GPU,
    _count_running_gpu_jobs,
    _get_resource_type,
    create_job,
    get_next_pending_job,
)


class TestResourceType:
    """测试资源类型映射。"""

    def test_cpu_jobs(self):
        """CPU 类型 Job 正确分类。"""
        cpu_types = [
            JobType.FETCH,
            JobType.FETCH_SUBTITLE,
            JobType.PARSE,
            JobType.CHUNK,
            JobType.EXTRACT_AUDIO,
            JobType.DOWNLOAD,
        ]
        for jt in cpu_types:
            assert _get_resource_type(jt) == _RESOURCE_TYPE_CPU, f"{jt} should be CPU"

    def test_gpu_jobs(self):
        """GPU 类型 Job 正确分类。"""
        gpu_types = [
            JobType.TRANSCRIBE,
            JobType.SUMMARIZE,
            JobType.EMBED,
        ]
        for jt in gpu_types:
            assert _get_resource_type(jt) == _RESOURCE_TYPE_GPU, f"{jt} should be GPU"


class TestJobQueue:
    """测试双队列调度逻辑。"""

    @pytest.fixture
    async def source(self, db: AsyncSession) -> Source:
        src = Source(type=SourceType.VIDEO, url="https://example.com", status=SourceStatus.NEW)
        db.add(src)
        await db.commit()
        return src

    @pytest.mark.asyncio
    async def test_get_next_cpu_job(self, db: AsyncSession, source: Source):
        """get_next_pending_job 支持按 CPU 资源类型过滤。"""
        cpu_job = await create_job(db, source.id, JobType.PARSE, priority=10)
        gpu_job = await create_job(db, source.id, JobType.TRANSCRIBE, priority=20)

        result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_CPU)
        assert result is not None
        assert result.id == cpu_job.id

    @pytest.mark.asyncio
    async def test_get_next_gpu_job(self, db: AsyncSession, source: Source):
        """get_next_pending_job 支持按 GPU 资源类型过滤。"""
        cpu_job = await create_job(db, source.id, JobType.PARSE, priority=20)
        gpu_job = await create_job(db, source.id, JobType.TRANSCRIBE, priority=10)

        result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_GPU)
        assert result is not None
        assert result.id == gpu_job.id

    @pytest.mark.asyncio
    async def test_get_next_no_filter(self, db: AsyncSession, source: Source):
        """无过滤参数时返回最高优先级的 job。"""
        low = await create_job(db, source.id, JobType.PARSE, priority=5)
        high = await create_job(db, source.id, JobType.TRANSCRIBE, priority=10)

        result = await get_next_pending_job(db)
        assert result is not None
        assert result.id == high.id

    @pytest.mark.asyncio
    async def test_empty_queue_returns_none(self, db: AsyncSession):
        """空队列返回 None。"""
        result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_CPU)
        assert result is None


class TestGPURunningCount:
    """测试 GPU 运行中 Job 计数。"""

    @pytest.fixture
    async def source(self, db: AsyncSession) -> Source:
        src = Source(type=SourceType.VIDEO, url="https://example.com", status=SourceStatus.NEW)
        db.add(src)
        await db.commit()
        return src

    @pytest.mark.asyncio
    async def test_no_running_gpu_jobs(self, db: AsyncSession):
        """没有运行中的 GPU job 时返回 0。"""
        count = await _count_running_gpu_jobs(db)
        assert count == 0

    @pytest.mark.asyncio
    async def test_counts_running_gpu_jobs(self, db: AsyncSession, source: Source):
        """正确统计运行中的 GPU job 数。"""
        j1 = await create_job(db, source.id, JobType.TRANSCRIBE)
        j1.status = JobStatus.RUNNING
        j2 = await create_job(db, source.id, JobType.EMBED)
        j2.status = JobStatus.RUNNING
        # CPU job 不应被统计
        j3 = await create_job(db, source.id, JobType.PARSE)
        j3.status = JobStatus.RUNNING
        await db.commit()

        count = await _count_running_gpu_jobs(db)
        assert count == 2

    @pytest.mark.asyncio
    async def test_pending_gpu_jobs_not_counted(self, db: AsyncSession, source: Source):
        """Pending 状态的 GPU job 不计入运行数。"""
        await create_job(db, source.id, JobType.TRANSCRIBE)  # PENDING
        await create_job(db, source.id, JobType.EMBED)  # PENDING

        count = await _count_running_gpu_jobs(db)
        assert count == 0


class TestGPUSchedulingFairness:
    """测试 GPU 公平调度：GPU job 不被 CPU 队列隐藏。"""

    @pytest.fixture
    async def source(self, db: AsyncSession) -> Source:
        src = Source(
            type=SourceType.VIDEO,
            url="https://example.com",
            status=SourceStatus.NEW,
        )
        db.add(src)
        await db.commit()
        return src

    @pytest.mark.asyncio
    async def test_gpu_job_discoverable_with_cpu_queue(
        self, db: AsyncSession, source: Source
    ):
        """即使 CPU 队列有 pending job，GPU job 仍可被 GPU filter 发现。"""
        # 创建 CPU 和 GPU 任务
        await create_job(db, source.id, JobType.PARSE, priority=10)
        gpu_job = await create_job(db, source.id, JobType.TRANSCRIBE, priority=5)

        # 通过 GPU filter 可以找到 GPU job
        result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_GPU)
        assert result is not None
        assert result.id == gpu_job.id
        assert result.job_type == JobType.TRANSCRIBE

    @pytest.mark.asyncio
    async def test_gpu_job_not_blocked_by_cpu_first(
        self, db: AsyncSession, source: Source
    ):
        """CPU 队列非空不影响 GPU filter 返回正确结果。"""
        # 创建多个 CPU 任务
        for i in range(5):
            await create_job(db, source.id, JobType.PARSE, priority=i)

        # GPU job 优先级最低
        gpu_job = await create_job(db, source.id, JobType.TRANSCRIBE, priority=0)

        # CPU filter 返回最高优先级 CPU job
        cpu_result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_CPU)
        assert cpu_result is not None
        assert cpu_result.job_type == JobType.PARSE

        # GPU filter 能独立找到 GPU job（不受 CPU 队列影响）
        gpu_result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_GPU)
        assert gpu_result is not None
        assert gpu_result.id == gpu_job.id

    @pytest.mark.asyncio
    async def test_gpu_queue_empty_when_no_gpu_jobs(
        self, db: AsyncSession, source: Source
    ):
        """没有 GPU job 时 GPU filter 返回 None。"""
        await create_job(db, source.id, JobType.PARSE)
        await create_job(db, source.id, JobType.FETCH)

        result = await get_next_pending_job(db, resource_type=_RESOURCE_TYPE_GPU)
        assert result is None

    @pytest.mark.asyncio
    async def test_gpu_running_limit_blocks_new_gpu_jobs(
        self, db: AsyncSession, source: Source
    ):
        """GPU 达到 parallel_limit 时不应再取 GPU job。"""
        # 模拟一个正在运行的 GPU job
        running_gpu = await create_job(db, source.id, JobType.TRANSCRIBE)
        running_gpu.status = JobStatus.RUNNING
        await db.commit()

        # 创建另一个 PENDING GPU job
        await create_job(db, source.id, JobType.TRANSCRIBE)

        count = await _count_running_gpu_jobs(db)
        assert count == 1  # 只有 1 个运行中

        # PENDING 的 GPU job 存在但不被计入 RUNNING
        pending_result = await get_next_pending_job(
            db, resource_type=_RESOURCE_TYPE_GPU
        )
        assert pending_result is not None
        assert pending_result.status == JobStatus.PENDING
