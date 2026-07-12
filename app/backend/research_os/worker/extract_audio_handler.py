"""Extract Audio handler: 从 B站视频 URL 下载音频流，保存为 Asset。"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.asset import Asset, AssetType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source, SourceStatus
from research_os.services.pipeline import write_job_log
from research_os.services.video_download import AudioDownloader
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.EXTRACT_AUDIO)
async def handle_extract_audio(db: AsyncSession, job: PipelineJob) -> None:
    """从视频 URL 提取音频。

    input_refs:
        bvid: B站 BV 号
        cid: 视频 cid（可选）

    output_refs:
        asset_id: 音频 Asset ID
        bvid: BV 号（传递到下一阶段）
    """

    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")

    input_refs = job.input_refs or {}
    bvid = input_refs.get("bvid")
    if not bvid:
        # 尝试从 URL 再次提取
        from research_os.worker.fetch_handler import _extract_bvid

        bvid = _extract_bvid(source.url) if source.url else None
        if not bvid:
            raise ValueError("Cannot find BVID for audio extraction")

    cid_val = input_refs.get("cid", 0)
    page = input_refs.get("page")  # 分P页码
    page_label = f" (P{page})" if page else ""

    write_job_log(job.id, f"Extracting audio for BV: {bvid}{page_label}")

    # 下载音频到 source 专属目录
    source_audio_dir = settings.assets_dir / job.source_id / "audio"
    source_audio_dir.mkdir(parents=True, exist_ok=True)

    downloader = AudioDownloader(output_dir=source_audio_dir)
    # 优先使用 FETCH 阶段传入的 CID，避免重复 API 解析
    download_cid: int | None = cid_val if cid_val else None
    audio_path = downloader.download(bvid, page=page, cid=download_cid)

    if audio_path is None:
        raise RuntimeError(f"Audio download failed for BV: {bvid}")

    # 记录 Asset
    from pathlib import Path

    asset = Asset(
        source_id=job.source_id,
        asset_type=AssetType.AUDIO,
        storage_uri=str(audio_path.relative_to(settings.data_dir)),
        mime_type="audio/mp4",
        size=audio_path.stat().st_size if audio_path.exists() else None,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)

    job.output_refs = {
        "asset_id": asset.id,
        "bvid": bvid,
        "audio_path": str(audio_path),
    }
    if page is not None:
        job.output_refs["page"] = page

    write_job_log(job.id, f"Saved audio asset: {asset.id} (path={audio_path})")
