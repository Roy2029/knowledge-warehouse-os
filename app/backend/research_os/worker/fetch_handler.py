"""Fetch handler: 下载网页 HTML/提取视频元数据，保存为 Asset。"""

import hashlib
import logging
import re

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.asset import Asset, AssetType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source, SourceType
from research_os.services.pipeline import write_job_log
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)

# B站 video URL 模式
_BILI_VIDEO_RE = re.compile(r"bilibili\.com/video/(BV[a-zA-Z0-9]{10})")

# B站分P参数
_BILI_PAGE_RE = re.compile(r"[?&]p=(\d+)")


def _extract_bvid(url: str) -> str | None:
    """从 B站 URL 提取 BV 号。"""
    m = _BILI_VIDEO_RE.search(url)
    if m:
        return m.group(1)
    return None


def _extract_page(url: str) -> int | None:
    """从 B站 URL 提取分P页码。

    Returns:
        页码（从 1 开始），或 None（无 p 参数时）。
    """
    m = _BILI_PAGE_RE.search(url)
    if m:
        return int(m.group(1))
    return None


# ---- 平台爬取策略 ----

_PLATFORM_HEADERS: dict[str, dict[str, str]] = {
    "zhihu.com": {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
    },
    "mp.weixin.qq.com": {
        "User-Agent": (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Mobile Safari/537.36 "
            "MicroMessenger/8.0.49.2600"
        ),
    },
    "bilibili.com": {
        "Referer": "https://www.bilibili.com/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
    },
}


def _get_platform_cookies() -> dict[str, dict[str, str]]:
    """从环境变量解析平台 Cookie 配置。

    格式: RESEARCH_OS_COOKIES='{"zhihu.com": "z_c0=xxx; _zap=xxx", ...}'
    返回: {"zhihu.com": {"z_c0": "xxx", "_zap": "xxx"}, ...}
    """
    raw = settings.cookies
    if not raw:
        return {}

    import json

    try:
        cookie_map = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Failed to parse RESEARCH_OS_COOKIES as JSON")
        return {}

    result: dict[str, dict[str, str]] = {}
    for domain, cookie_str in cookie_map.items():
        cookies: dict[str, str] = {}
        for part in cookie_str.split(";"):
            part = part.strip()
            if "=" in part:
                key, _, value = part.partition("=")
                cookies[key.strip()] = value.strip()
        if cookies:
            result[domain] = cookies
    return result


def _get_platform_headers_and_cookies(url: str) -> tuple[dict[str, str], dict[str, str]]:
    """根据 URL 返回平台特化的 headers 和 cookies。

    Returns:
        (extra_headers, cookies)  — 始终返回 dict，无匹配时返回空 dict
    """
    from urllib.parse import urlparse

    try:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
    except Exception:
        return ({}, {})

    # 匹配域名
    for key, headers in _PLATFORM_HEADERS.items():
        if key in domain:
            platform_cookies = _get_platform_cookies().get(key, {})
            if not platform_cookies:
                logger.info("Platform %s matched but no cookies configured; using headers only", key)
            return (headers, platform_cookies)

    return ({}, {})


@register(JobType.FETCH)
async def handle_fetch(db: AsyncSession, job: PipelineJob) -> None:
    """下载网页/提取视频元数据。

    对于 video 类型的 Source：
    - 从 URL 提取 BV 号
    - 调用 B站 API 获取视频元信息（标题、作者）
    - 不下载 HTML

    对于其他类型 Source：
    - 下载网页 HTML，保存为 Asset
    """

    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")

    url = source.url
    if not url:
        raise ValueError("Source has no URL")

    write_job_log(job.id, f"Fetching URL: {url}")

    # --- Video Source: 提取 B站元数据 ---
    if source.type == SourceType.VIDEO:
        bvid = _extract_bvid(url)
        if not bvid:
            raise ValueError(f"Cannot extract BVID from URL: {url}")
        page = _extract_page(url)

        page_label = f" (P{page})" if page else ""
        write_job_log(job.id, f"Detected Bilibili video: {bvid}{page_label}")

        # 调用 B站 API 获取视频信息
        from research_os.services.bilibili_api import BiliSession

        import time as _time

        session = BiliSession()
        try:
            # 指定分P时传入 page 参数，直接从 API 获取该分P的专属数据
            # 避免依赖 pages 数组（B站限流时可能返回空数组）
            info = session.get_video_info(bvid, page=page)

            # 从 pages 数组中提取指定分P的数据（优先）
            pages = info.get("pages", [])
            if page is not None and len(pages) >= page:
                page_data = pages[page - 1]
                cid = page_data.get("cid", 0)
                page_title = page_data.get("part", "")
                # 分P标题优先（更具体），否则用视频主标题
                title = page_title or info.get("title", "")
            else:
                # pages 数组不可用时使用 API 顶层数据
                cid = info.get("cid", 0)
                title = info.get("title", "")

            author = info.get("owner", {}).get("name", "")

            # 更新 Source 元数据
            if title and not source.title:
                source.title = title[:512]
            if author and not source.author:
                source.author = author[:255]
            if not source.platform:
                source.platform = "bilibili"

            write_job_log(job.id, f"Video info: title={title}, author={author}, cid={cid}")

            job.output_refs = {
                "bvid": bvid,
                "cid": cid,
                "title": title,
                "author": author,
            }
            if page is not None:
                job.output_refs["page"] = page

        except Exception as e:
            logger.warning("Bili API error for %s: %s", bvid, e)
            raise
        finally:
            session.close()

    # --- Article/Other Source: 下载 HTML ---
    else:
        # 获取平台特化 headers 和 cookies
        platform_headers, platform_cookies = _get_platform_headers_and_cookies(url)

        default_headers = {
            "User-Agent": "ResearchOS/0.1 (+https://github.com/research-os)",
            **platform_headers,
        }

        client_kwargs = {
            "timeout": 30.0,
            "follow_redirects": True,
            "headers": default_headers,
        }
        if platform_cookies:
            client_kwargs["cookies"] = platform_cookies
            write_job_log(job.id, f"Using platform cookies for {url}")

        async with httpx.AsyncClient(**client_kwargs) as client:
            resp = await client.get(url)
            resp.raise_for_status()

        html_content = resp.text
        content_type = resp.headers.get("content-type", "text/html")
        write_job_log(job.id, f"Downloaded {len(html_content)} bytes, content-type={content_type}")

        # 计算 checksum
        checksum = hashlib.sha256(html_content.encode()).hexdigest()

        # 保存为文件
        source_dir = settings.assets_dir / job.source_id
        source_dir.mkdir(parents=True, exist_ok=True)
        asset_path = source_dir / "page.html"
        asset_path.write_text(html_content, encoding="utf-8")

        # 记录 Asset
        asset = Asset(
            source_id=job.source_id,
            asset_type=AssetType.HTML,
            storage_uri=str(asset_path.relative_to(settings.data_dir)),
            mime_type=content_type,
            checksum=checksum,
            size=len(html_content),
        )
        db.add(asset)

        # 自动提取元数据
        await _extract_metadata(source, html_content)

        # 更新 output_refs
        job.output_refs = {"asset_id": asset.id, "content_length": len(html_content)}
        write_job_log(job.id, f"Saved HTML asset: {asset.id}")

    await db.commit()


async def _extract_metadata(source: Source, html: str) -> None:
    """从 HTML 中提取标题等元数据。"""
    from html.parser import HTMLParser

    class TitleParser(HTMLParser):
        def __init__(self):
            super().__init__()
            self.title = None
            self.in_title = False

        def handle_starttag(self, tag, attrs):
            if tag == "title":
                self.in_title = True

        def handle_data(self, data):
            if self.in_title and self.title is None:
                self.title = data.strip()

        def handle_endtag(self, tag):
            if tag == "title":
                self.in_title = False

    parser = TitleParser()
    try:
        parser.feed(html[:10000])  # 只看前 10KB
    except Exception:
        return

    if parser.title and not source.title:
        source.title = parser.title[:512]
