"""OCR & Merge Handler —— 小红书笔记图片文字识别与文档合并。

处理流程：
  OCR_XHS:  读取图片 Asset → PaddleOCR → 保存 OCR 结果为 RAW_TEXT Asset
  MERGE_XHS: 读取笔记正文 + OCR 结果 → 合并为 Markdown Document
"""

import json
import logging
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.asset import Asset, AssetType
from research_os.models.document import Document, DocumentType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source
from research_os.services.ocr_service import get_ocr_service
from research_os.services.pipeline import write_job_log
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)


@register(JobType.OCR_XHS)
async def handle_ocr_xhs(db: AsyncSession, job: PipelineJob) -> None:
    """对小红书笔记图片执行 OCR。

    从 input_refs 读取 image_asset_ids，逐张调用 PaddleOCR，
    输出 OCR 结果 JSON 并保存为 RAW_TEXT Asset。

    output_refs:
        ocr_results: list[{"index": int, "text": str}]
        ocr_text_asset_id: str
        image_count: int
    """
    input_refs = job.input_refs or {}
    image_asset_ids: list[str] = input_refs.get("image_asset_ids", []) or []
    note_text_asset_id: str = input_refs.get("note_text_asset_id", "") or ""

    if not image_asset_ids:
        logger.warning("OCR_XHS job %s: no image_asset_ids in input_refs", job.id)
        write_job_log(job.id, "WARNING: no image_asset_ids in input_refs")
        # 仍然保存空的 OCR 结果
        job.output_refs = {
            "ocr_results": [],
            "ocr_text_asset_id": "",
            "image_count": 0,
            "note_text_asset_id": note_text_asset_id,
        }
        await db.commit()
        return

    write_job_log(job.id, f"OCR processing {len(image_asset_ids)} images")

    ocr_service = get_ocr_service()
    ocr_results: list[dict] = []

    for idx, asset_id in enumerate(image_asset_ids):
        # 读取 Asset 信息
        asset = await db.get(Asset, asset_id)
        if asset is None:
            logger.warning("Asset %s not found, skipping", asset_id)
            write_job_log(job.id, f"WARNING: Asset {asset_id} not found, skipping")
            ocr_results.append({"index": idx, "text": ""})
            continue

        # 解析文件路径
        image_path = settings.data_dir / asset.storage_uri
        if not image_path.exists():
            logger.warning("Image file not found: %s", image_path)
            write_job_log(job.id, f"WARNING: Image file not found: {image_path}")
            ocr_results.append({"index": idx, "text": ""})
            continue

        # 执行 OCR
        text = ocr_service.ocr_image(image_path)
        ocr_results.append({"index": idx, "text": text})

        log_preview = text[:50].replace("\n", " ") if text else "(empty)"
        write_job_log(job.id, f"OCR image {idx + 1}/{len(image_asset_ids)}: {log_preview}")

    # 保存 OCR 结果为 RAW_TEXT Asset
    ocr_json = json.dumps(ocr_results, ensure_ascii=False, indent=2)
    source_dir = settings.assets_dir / job.source_id
    source_dir.mkdir(parents=True, exist_ok=True)
    ocr_path = source_dir / "ocr_results.json"
    ocr_path.write_text(ocr_json, encoding="utf-8")

    ocr_asset = Asset(
        source_id=job.source_id,
        asset_type=AssetType.RAW_TEXT,
        storage_uri=str(ocr_path.relative_to(settings.data_dir)),
        mime_type="application/json",
        size=len(ocr_json.encode("utf-8")),
    )
    db.add(ocr_asset)
    await db.flush()

    write_job_log(job.id, f"OCR results saved as asset {ocr_asset.id} "
                  f"({len(ocr_results)} images processed)")

    # 更新 output_refs（保留 note_text_asset_id 供 MERGE_XHS 使用）
    job.output_refs = {
        "ocr_results": ocr_results,
        "ocr_text_asset_id": ocr_asset.id,
        "image_count": len(ocr_results),
        "note_text_asset_id": note_text_asset_id,
    }

    await db.commit()
    write_job_log(job.id, "OCR_XHS completed successfully")


@register(JobType.MERGE_XHS)
async def handle_merge_xhs(db: AsyncSession, job: PipelineJob) -> None:
    """将笔记正文和 OCR 结果合并为 Markdown Document。

    从 input_refs 读取 note_text_asset_id 和 ocr_text_asset_id，
    生成结构化 Markdown 并创建 Document。

    output_refs:
        document_id: str
        content_length: int
    """
    input_refs = job.input_refs or {}
    note_text_asset_id: str = input_refs.get("note_text_asset_id", "") or ""
    ocr_text_asset_id: str = input_refs.get("ocr_text_asset_id", "") or ""

    write_job_log(job.id, f"Merging: note_text_asset={note_text_asset_id}, "
                  f"ocr_text_asset={ocr_text_asset_id}")

    # 读取笔记正文
    note_text = ""
    source_title = ""
    if note_text_asset_id:
        asset = await db.get(Asset, note_text_asset_id)
        if asset:
            note_path = settings.data_dir / asset.storage_uri
            if note_path.exists():
                note_text = note_path.read_text(encoding="utf-8")

    # 读取 OCR 结果
    ocr_results: list[dict] = []
    if ocr_text_asset_id:
        asset = await db.get(Asset, ocr_text_asset_id)
        if asset:
            ocr_path = settings.data_dir / asset.storage_uri
            if ocr_path.exists():
                try:
                    ocr_results = json.loads(ocr_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    logger.warning("Failed to parse OCR results JSON")
                    write_job_log(job.id, "WARNING: Failed to parse OCR results JSON")

    # 获取 Source 标题
    source = await db.get(Source, job.source_id)
    if source and source.title:
        source_title = source.title

    # 生成 Markdown
    markdown_lines: list[str] = []

    # 标题
    if source_title:
        markdown_lines.append(f"# {source_title}")
        markdown_lines.append("")

    # 笔记正文
    if note_text:
        markdown_lines.append(note_text)
        markdown_lines.append("")

    # 分隔线
    if note_text:
        markdown_lines.append("---")
        markdown_lines.append("")

    # 图片 OCR 结果
    if ocr_results:
        for item in ocr_results:
            idx = item.get("index", 0) + 1
            text = item.get("text", "")

            markdown_lines.append(f"## 图片 {idx}")
            markdown_lines.append("")

            if text:
                markdown_lines.append(text)
            else:
                markdown_lines.append("[未识别到文字]")

            markdown_lines.append("")
            markdown_lines.append("---")
            markdown_lines.append("")

    markdown_content = "\n".join(markdown_lines).strip()

    if not markdown_content:
        write_job_log(job.id, "WARNING: Merged Markdown is empty")
        markdown_content = "(无内容)"

    # 创建 Document
    doc = Document(
        source_id=job.source_id,
        asset_id=ocr_text_asset_id or None,
        document_type=DocumentType.ARTICLE_TEXT,
        title=source_title or "小红书笔记",
        content=markdown_content,
        parser="merge_xhs",
    )
    db.add(doc)
    await db.flush()

    write_job_log(job.id, f"Created Document {doc.id} ({len(markdown_content)} chars)")

    # 更新 output_refs
    job.output_refs = {
        "document_id": doc.id,
        "content_length": len(markdown_content),
    }

    await db.commit()
    write_job_log(job.id, "MERGE_XHS completed successfully")
