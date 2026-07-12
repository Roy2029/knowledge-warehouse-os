"""Pipeline Job 处理器注册和分发。"""

import logging
from typing import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.pipeline_job import JobType, PipelineJob

logger = logging.getLogger(__name__)

Handler = Callable[[AsyncSession, PipelineJob], None]

_registry: dict[JobType, Handler] = {}


def register(job_type: JobType):
    """装饰器：注册 JobType 对应的 handler。"""

    def decorator(fn: Handler) -> Handler:
        _registry[job_type] = fn
        logger.info("Registered handler for %s", job_type.value)
        return fn

    return decorator


async def run_handler(db: AsyncSession, job: PipelineJob) -> None:
    """根据 job.job_type 分发执行对应 handler。"""
    handler = _registry.get(job.job_type)
    if handler is None:
        raise ValueError(f"No handler registered for job type: {job.job_type}")
    await handler(db, job)
