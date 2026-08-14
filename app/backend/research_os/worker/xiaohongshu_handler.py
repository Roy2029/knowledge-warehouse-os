"""小红书图文笔记爬取 Handler (FETCH_XHS)。

爬取 xiaohongshu.com/explore/ 笔记页，提取正文和图片 URL，
下载图片并保存为 Asset。

实现策略（按优先级）：
  0. xhs-cli 子进程（最快最稳，依赖 xiaohongshu-cli 包 + 已保存 Cookie）
  1. httpx 请求（快速方案，对某些笔记有效）
  2. Playwright 浏览器 + 搜索 API 拦截（获取 xsec_token）
"""

import asyncio
import json
import logging
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.asset import Asset, AssetType
from research_os.models.pipeline_job import JobType, PipelineJob
from research_os.models.source import Source
from research_os.services.pipeline import (
    mark_job_permanent_failure,
    requeue_job,
    write_job_log,
)
from research_os.services.xiaohongshu import (
    MainResponseClass,
    classify_main_response,
    get_governor,
)
from research_os.worker.handlers import register

logger = logging.getLogger(__name__)

# 小红书笔记 URL 模式
_XHS_NOTE_RE = re.compile(r"xiaohongshu\.com/explore/([a-f0-9]+)")
_XHS_API_NOTE_RE = re.compile(r"xiaohongshu\.com/discovery/item/([a-f0-9]+)")

# 请求头
_XHS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.xiaohongshu.com/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# Playwright 超时
_PW_TIMEOUT = 30000


def _get_xhs_cookie() -> dict[str, str]:
    """从配置中读取小红书 Cookie，解析为字典。"""
    raw = settings.xhs_cookie
    if not raw:
        return {}
    cookies: dict[str, str] = {}
    raw_norm = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\n", ";")
    for part in raw_norm.split(";"):
        part = part.strip()
        if "=" in part:
            key, _, value = part.partition("=")
            cookies[key.strip()] = value.strip()
    return cookies


def _extract_note_id(url: str) -> str | None:
    """从 URL 中提取小红书笔记 ID。"""
    m = _XHS_NOTE_RE.search(url)
    if m:
        return m.group(1)
    m = _XHS_API_NOTE_RE.search(url)
    if m:
        return m.group(1)
    m = re.search(r"/([a-f0-9]{24,32})(?:\?|#|$)", url)
    if m:
        return m.group(1)
    return None


def _extract_xsec_token(url: str) -> str:
    """从 URL 中提取 xsec_token 参数。"""
    m = re.search(r"[?&]xsec_token=([^&]+)", url)
    if m:
        return m.group(1)
    return ""


def _extract_initial_state(html: str) -> dict | None:
    """从 HTML 中提取 __INITIAL_STATE__ JSON（大括号深度匹配）。"""
    marker = "window.__INITIAL_STATE__="
    start = html.find(marker)
    if start < 0:
        return None
    json_start = start + len(marker)
    depth = 0
    in_string = False
    escape = False
    json_end = json_start
    for i in range(json_start, min(json_start + 300000, len(html))):
        ch = html[i]
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"' and not escape:
            in_string = not in_string
            continue
        if not in_string:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    json_end = i + 1
                    break
    if depth != 0:
        return None
    try:
        return json.loads(html[json_start:json_end])
    except json.JSONDecodeError:
        return None


def _extract_note_data_from_state(state: dict) -> dict:
    """从 __INITIAL_STATE__ 提取笔记数据。"""
    result: dict = {"title": "", "desc": "", "image_urls": [], "author": ""}
    try:
        # 查找 noteDetailMap
        ndm = state.get("note", {}).get("noteDetailMap", {})
        if isinstance(ndm, dict):
            for key in ndm:
                nd = ndm[key]
                if isinstance(nd, dict) and "note" in nd:
                    n = nd["note"]
                    result["title"] = n.get("title", "") or ""
                    result["desc"] = n.get("desc", "") or ""
                    user = n.get("user", {}) or {}
                    result["author"] = user.get("nickname", "") or user.get("nick_name", "") or ""
                    for img_key in ("imageList", "images", "image_list"):
                        img_list = n.get(img_key, [])
                        if isinstance(img_list, list) and img_list:
                            result["image_urls"] = _extract_image_urls(img_list)
                            break
                    break
        return result
    except (KeyError, TypeError, AttributeError):
        return result


def _extract_image_urls(img_list: list) -> list[str]:
    """从图片列表中提取可下载的 URL。"""
    urls = []
    seen = set()
    for img in img_list:
        url = None
        # 直接 URL 字段
        for key in ("original", "url", "url_default", "urlPre", "trace_id"):
            u = img.get(key, "")
            if u:
                url = u
                break
        # info_list 嵌套
        if not url:
            for info_key in ("info_list", "infoList"):
                info_list = img.get(info_key, [])
                if isinstance(info_list, list) and info_list:
                    info = info_list[0]
                    url = info.get("url", "")
                    if not url:
                        scene = info.get("image_scene") or info.get("imageScene") or {}
                        for url_key in ("original", "url", "image_id"):
                            u = scene.get(url_key, "")
                            if u:
                                url = u
                                break
        if url:
            if url.startswith("//"):
                url = "https:" + url
            if url.startswith("http") and url not in seen:
                seen.add(url)
                urls.append(url)
    return urls[:50]


def _extract_images_from_html(html: str) -> list[str]:
    """从 HTML DOM 中提取图片 URL（备选方案）。"""
    urls = []
    seen = set()

    # swiper-wrapper
    swiper_pattern = re.compile(
        r'class="swiper-wrapper"[^>]*>(.*?)</div>\s*</div>\s*</div>', re.DOTALL
    )
    for swiper_match in swiper_pattern.finditer(html):
        for img_match in re.finditer(r'<img[^>]+src="(https?://[^"]+)"', swiper_match.group(1)):
            url = img_match.group(1)
            if url not in seen:
                seen.add(url)
                urls.append(url)

    # 全局大图 URL
    if not urls:
        for img_match in re.finditer(r'<img[^>]+src="(https?://[^"]+)"[^>]*>', html):
            url = img_match.group(1)
            if any(x in url for x in ("nc_n_webp", "sns-webpic")):
                if url not in seen:
                    seen.add(url)
                    urls.append(url)

    # data-src（懒加载）
    if not urls:
        for img_match in re.finditer(r'<img[^>]+data-src="(https?://[^"]+)"', html):
            url = img_match.group(1)
            if url not in seen:
                seen.add(url)
                urls.append(url)

    return urls[:50]


def _extract_metadata_from_html(html: str) -> dict:
    """从 HTML meta 标签提取元数据。"""
    result: dict = {"title": "", "description": "", "author": ""}
    m = re.search(r"<title>(.*?)</title>", html, re.DOTALL)
    if m:
        title = m.group(1).strip()
        result["title"] = re.sub(r"\s*-\s*小红书$", "", title)
    m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
    if m:
        result["title"] = m.group(1) or result["title"]
    m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]+)"', html)
    if m:
        result["description"] = m.group(1)
    m = re.search(r'"nickname":"([^"]+)"', html)
    if m:
        result["author"] = m.group(1)
    return result


# xhs-cli Cookie 文件路径
_XHS_CLI_COOKIE_PATH = Path.home() / ".xiaohongshu-cli" / "cookies.json"


def _xhs_cli_available() -> bool:
    """检查 xhs 命令是否可用且 Cookie 已保存。"""
    if not _XHS_CLI_COOKIE_PATH.exists():
        return False
    try:
        data = json.loads(_XHS_CLI_COOKIE_PATH.read_text())
        return bool(data.get("a1"))
    except (OSError, json.JSONDecodeError):
        return False


async def _try_xhs_cli(note_id: str, job_id: str, xsec_token: str = "") -> tuple[dict, str]:
    """策略 0: 调用 xhs-cli 子进程获取笔记内容。

    利用已安装的 xiaohongshu-cli 包和已保存的 Cookie，
    通过子进程调用 xhs read 命令获取结构化的笔记数据。

    Args:
        note_id: 小红书笔记 ID。
        job_id: 任务 ID（用于日志）。
        xsec_token: 笔记的安全令牌。如果提供，会传给 xhs read 命令。
    """
    note_data: dict = {"title": "", "desc": "", "image_urls": [], "author": ""}
    html = ""

    try:
        cmd = ["xhs", "read", note_id, "--json"]
        if xsec_token:
            cmd.extend(["--xsec-token", xsec_token])
        write_job_log(job_id, f"xhs-cli: reading note (token={'yes' if xsec_token else 'no'})...")

        # 读取笔记详情
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30,
        )

        if result.returncode != 0:
            stderr = result.stderr.strip()[:200]
            write_job_log(job_id, f"xhs-cli read failed (rc={result.returncode}): {stderr}")
            return note_data, html

        # 用 JSON 解析（因为传了 --json）
        parsed = json.loads(result.stdout)
        if not parsed or not parsed.get("ok"):
            err = parsed.get("error", {}).get("message", "unknown") if isinstance(parsed, dict) else "parse error"
            write_job_log(job_id, f"xhs-cli API error: {err}")
            return note_data, html

        # 解析笔记数据
        items = (parsed.get("data", {}) or {}).get("items", [])
        if not items:
            write_job_log(job_id, "xhs-cli: no items in response")
            return note_data, html

        note_card = items[0].get("note_card", {}) or items[0].get("note", {})
        note_data["title"] = note_card.get("title") or note_card.get("display_title") or ""
        note_data["desc"] = note_card.get("desc") or note_card.get("content") or ""

        # 作者
        user = note_card.get("user") or {}
        note_data["author"] = user.get("nickname") or user.get("nick_name") or ""

        # 图片 URL
        img_urls = []
        seen = set()
        for img_list_key in ("image_list", "images_list", "imageList"):
            img_list = note_card.get(img_list_key, [])
            if isinstance(img_list, list):
                for img in img_list:
                    if not isinstance(img, dict):
                        continue
                    url = (img.get("url_default") or img.get("url") or
                           img.get("original") or "")
                    if not url and "info_list" in img:
                        info_list = img["info_list"]
                        if isinstance(info_list, list) and info_list:
                            url = info_list[0].get("url", "")
                    if url:
                        if url.startswith("//"):
                            url = "https:" + url
                        if url.startswith("http") and url not in seen:
                            seen.add(url)
                            img_urls.append(url)
                if img_urls:
                    break

        note_data["image_urls"] = img_urls[:50]

        write_job_log(job_id,
            f"xhs-cli: title={note_data['title']!r}, "
            f"desc_len={len(note_data['desc'])}, "
            f"images={len(img_urls)}, "
            f"author={note_data['author']!r}"
        )

        return note_data, html

    except FileNotFoundError:
        write_job_log(job_id, "xhs-cli: command 'xhs' not found, install with: pip install xiaohongshu-cli")
    except subprocess.TimeoutExpired:
        write_job_log(job_id, "xhs-cli: read timed out")
    except Exception as exc:
        write_job_log(job_id, f"xhs-cli: unexpected error: {exc}")
        logger.exception("xhs-cli fetch failed")

    return note_data, html


@register(JobType.FETCH_XHS)
async def handle_fetch_xhs(db: AsyncSession, job: PipelineJob) -> None:
    """爬取小红书图文笔记，提取正文和图片（双通道治理）。

    主站通道（xhs-cli / curl_cffi / Playwright）全部经 `main_acquire()`
    放行：串行 + 随机间隔 + 配额；图片下载走 CDN 通道 `cdn_acquire()`。
    命中风控（BLOCKED）暂停整批；404 永久失败不重试；网络错误走正常重试。
    """
    source = await db.get(Source, job.source_id)
    if source is None:
        raise ValueError(f"Source {job.source_id} not found")
    if not source.url:
        raise ValueError("Source has no URL")

    note_id = _extract_note_id(source.url)
    if not note_id:
        raise ValueError(f"Cannot extract note ID from URL: {source.url}")

    # 从 URL 提取 xsec_token
    xsec_token = _extract_xsec_token(source.url)
    write_job_log(job.id, f"Fetching XHS note: {note_id}, has_token={'yes' if xsec_token else 'no'}")

    governor = get_governor()
    note_data: dict = {"title": "", "desc": "", "image_urls": [], "author": ""}
    html = ""

    # ---- 策略 0: xhs-cli 子进程（外层包主站治理节流） ----
    if _xhs_cli_available():
        if not await _main_acquire_or_defer(db, job, governor):
            return
        note_data, html = await _try_xhs_cli(note_id, job.id, xsec_token=xsec_token)
    else:
        write_job_log(job.id, "xhs-cli not available (install xiaohongshu-cli and configure cookies)")

    # ---- 策略 1: curl_cffi 主站请求（经治理器放行 + 响应分类） ----
    if not note_data.get("desc") and not note_data.get("image_urls"):
        cookies = _get_xhs_cookie()
        if not cookies:
            logger.warning("XHS Cookie not configured; crawling without authentication")
            write_job_log(job.id, "WARNING: XHS Cookie not configured")
        outcome = await _fetch_via_main_channel(db, job, source.url, cookies)
        if outcome.deferred or outcome.failed:
            return  # 已由治理器处理 job 状态（requeue / 永久失败）
        note_data = outcome.note_data
        html = outcome.html

    # ---- 策略 2: Playwright（兜底，经治理器放行） ----
    if not note_data.get("desc") and not note_data.get("image_urls"):
        write_job_log(job.id, "main channel failed, trying Playwright...")
        if not await _main_acquire_or_defer(db, job, governor):
            return
        note_data, html = await _try_playwright(source.url, note_id, _get_xhs_cookie(), job.id)

    # ---- 合并元数据 ----
    if html and (not note_data.get("title") or not note_data.get("image_urls")):
        meta = _extract_metadata_from_html(html)
        if not note_data.get("title"):
            note_data["title"] = meta.get("title", "")
        if not note_data.get("desc"):
            note_data["desc"] = meta.get("description", "")
        if not note_data.get("author"):
            note_data["author"] = meta.get("author", "")
        if not note_data.get("image_urls"):
            html_imgs = _extract_images_from_html(html)
            if html_imgs:
                note_data["image_urls"] = html_imgs

    title = (note_data.get("title") or "")[:512]
    desc = (note_data.get("desc") or "")[:10000]
    author = (note_data.get("author") or "")[:255]
    image_urls = note_data.get("image_urls", [])

    write_job_log(job.id, f"Final: title={title!r}, desc_len={len(desc)}, images={len(image_urls)}")

    # 更新 Source 元数据
    if title and not source.title:
        source.title = title
    if author and not source.author:
        source.author = author
    if not source.platform:
        source.platform = "xiaohongshu"

    # ---- 下载图片（CDN 通道：并发上限 + 1→2→3 自然序） ----
    downloaded_assets, image_failures = await _download_images_concurrent(
        db, job.id, job.source_id, image_urls, governor
    )

    # flush 确保 asset.id 已生成
    await db.flush()
    image_asset_ids = [a.id for a in downloaded_assets]

    # ---- 保存笔记正文 ----
    note_text_asset_id = ""
    if desc:
        src_dir = settings.assets_dir / job.source_id
        src_dir.mkdir(parents=True, exist_ok=True)
        text_path = src_dir / "note_text.txt"
        text_path.write_text(desc, encoding="utf-8")
        text_asset = Asset(
            source_id=job.source_id,
            asset_type=AssetType.RAW_TEXT,
            storage_uri=str(text_path.relative_to(settings.data_dir)),
            mime_type="text/plain; charset=utf-8",
            size=len(desc.encode("utf-8")),
        )
        db.add(text_asset)
        await db.flush()
        note_text_asset_id = text_asset.id
        write_job_log(job.id, f"Saved note text asset: {text_asset.id} ({len(desc)} chars)")
    else:
        write_job_log(job.id, "Note text is empty")

    job.output_refs = {
        "note_text_asset_id": note_text_asset_id,
        "image_asset_ids": image_asset_ids,
        "image_count": len(image_asset_ids),
        "image_failures": image_failures,
        "note_id": note_id,
    }
    await db.commit()
    write_job_log(job.id, "FETCH_XHS completed")


def _defer_to_next_window() -> int:
    """推迟到下一个整点（小时配额窗口重置时）。"""
    now = datetime.now(timezone.utc)
    next_hour = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return max(60, int((next_hour - now).total_seconds()))


async def _main_acquire_or_defer(
    db: AsyncSession, job: PipelineJob, governor,
) -> bool:
    """获取主站通道许可；配额不足时推迟 job（requeue）并返回 False。"""
    permit = await governor.main_acquire(db)
    if permit.deferred:
        write_job_log(job.id, "XHS main-channel quota reached; deferring job")
        await requeue_job(db, job, _defer_to_next_window())
        return False
    return True


@dataclass
class _MainFetchResult:
    deferred: bool = False
    failed: bool = False
    note_data: dict = field(
        default_factory=lambda: {"title": "", "desc": "", "image_urls": [], "author": ""}
    )
    html: str = ""


async def _fetch_via_main_channel(
    db: AsyncSession, job: PipelineJob, url: str, cookies: dict
) -> _MainFetchResult:
    """主站通道抓取：治理器放行 → curl_cffi → 响应分类。

    - BLOCKED：暂停整批 FETCH_XHS + 推迟本 job，等待冷却
    - NOT_FOUND：永久失败（笔记已删 / 失效），不耗重试
    - NETWORK_ERROR：抛出，走正常重试路径
    """
    governor = get_governor()
    if not await _main_acquire_or_defer(db, job, governor):
        return _MainFetchResult(deferred=True)

    status, html, final_url = await governor.fetch_main(url, cookies)
    cls = classify_main_response(status, html, final_url)
    write_job_log(
        job.id,
        f"main fetch: status={status}, class={cls.value}, url={final_url[:80]}, size={len(html)}",
    )

    if cls == MainResponseClass.BLOCKED:
        await governor.pause_pending_xhs_jobs(db, settings.xhs_block_cooldown_hours)
        write_job_log(job.id, "XHS anti-bot signal detected; pausing batch for cooldown")
        await requeue_job(db, job, settings.xhs_block_cooldown_hours * 3600)
        return _MainFetchResult(deferred=True)

    if cls == MainResponseClass.NOT_FOUND:
        write_job_log(job.id, "Note returned 404 (deleted/expired); permanent failure")
        await mark_job_permanent_failure(db, job, "Note not found (404)")
        return _MainFetchResult(failed=True)

    if cls == MainResponseClass.NETWORK_ERROR:
        raise RuntimeError("XHS main request network error")

    note_data: dict = {"title": "", "desc": "", "image_urls": [], "author": ""}
    state = _extract_initial_state(html)
    if state:
        note_data = _extract_note_data_from_state(state)
        write_job_log(job.id, f"__INITIAL_STATE__: title={note_data.get('title','')!r}, "
                      f"desc_len={len(note_data.get('desc',''))}, images={len(note_data.get('image_urls',[]))}")
    if not note_data.get("image_urls"):
        html_imgs = _extract_images_from_html(html)
        if html_imgs:
            note_data["image_urls"] = html_imgs
            write_job_log(job.id, f"HTML fallback: {len(html_imgs)} images")
    return _MainFetchResult(note_data=note_data, html=html)


async def _download_images_concurrent(
    db: AsyncSession,
    job_id: str,
    source_id: str,
    image_urls: list[str],
    governor,
) -> tuple[list[Asset], int]:
    """CDN 通道下载图片：并发上限 + 1→2→3 自然序发出，每张经 cdn_acquire 抖动。

    用 N 个 worker 从同一个迭代器顺序取号，保证请求按 1、2、3… 发出，
    同时并发数被 worker 数（= xhs_cdn_concurrency）封顶。
    """
    if not image_urls:
        return [], 0

    downloaded: list[Asset | None] = [None] * len(image_urls)
    failures = 0
    workers = min(settings.xhs_cdn_concurrency, len(image_urls))
    index_iter = iter(range(len(image_urls)))

    async with httpx.AsyncClient(
        headers={
            "User-Agent": _XHS_HEADERS["User-Agent"],
            "Referer": "https://www.xiaohongshu.com/",
        },
        timeout=30.0,
        follow_redirects=True,
    ) as img_client:

        async def worker() -> None:
            nonlocal failures
            while True:
                try:
                    idx = next(index_iter)
                except StopIteration:
                    return
                async with governor.cdn_acquire():
                    try:
                        resp = await img_client.get(image_urls[idx], timeout=30.0)
                        resp.raise_for_status()
                        src_dir = settings.assets_dir / source_id / "images"
                        src_dir.mkdir(parents=True, exist_ok=True)
                        ext = _guess_image_ext(resp.headers.get("content-type", ""), image_urls[idx])
                        fname = f"image_{idx:03d}{ext}"
                        fpath = src_dir / fname
                        fpath.write_bytes(resp.content)
                        asset = Asset(
                            source_id=source_id,
                            asset_type=AssetType.IMAGE,
                            storage_uri=str(fpath.relative_to(settings.data_dir)),
                            mime_type=resp.headers.get("content-type", "image/jpeg"),
                            size=len(resp.content),
                        )
                        db.add(asset)
                        downloaded[idx] = asset
                    except Exception as exc:
                        logger.warning("Failed to download image %d: %s", idx, exc)
                        failures += 1

        await asyncio.gather(*(worker() for _ in range(workers)))

    assets = [a for a in downloaded if a is not None]
    write_job_log(job_id, f"Downloaded {len(assets)}/{len(image_urls)} images ({failures} failures)")
    return assets, failures


async def _try_playwright(
    url: str, note_id: str, cookies: dict, job_id: str
) -> tuple[dict, str]:
    """方案 2: Playwright 浏览器 + 搜索 API 拦截。"""
    note_data = {}
    html = ""

    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(
                user_agent=_XHS_HEADERS["User-Agent"],
                locale="zh-CN",
                viewport={"width": 1920, "height": 1080},
            )
            for key, value in cookies.items():
                try:
                    await context.add_cookies([{
                        "name": key, "value": value,
                        "domain": ".xiaohongshu.com", "path": "/",
                    }])
                except Exception:
                    pass

            page = await context.new_page()
            xsec_token = None

            # 方法 A: 拦截搜索 API 获取 xsec_token
            async def on_response(response):
                nonlocal xsec_token
                if xsec_token:
                    return  # 已找到
                url_str = str(response.url)
                if "so.xiaohongshu.com/api/sns/web/v2/search/notes" in url_str and response.status == 200:
                    try:
                        body = await response.json()
                        items = body.get("data", {}).get("items", [])
                        for item in items:
                            if item.get("id") == note_id and item.get("xsec_token"):
                                xsec_token = item["xsec_token"]
                                write_job_log(job_id, f"Found xsec_token via search API: {xsec_token[:30]}...")
                                break
                    except Exception:
                        pass

            page.on("response", on_response)

            # 先访问 explore 页建立会话
            await page.goto("https://www.xiaohongshu.com/explore",
                            wait_until="domcontentloaded", timeout=_PW_TIMEOUT)
            await asyncio.sleep(2)

            # 方法 B: 尝试从 feed 中找 xsec_token
            if not xsec_token:
                feed_token = await page.evaluate(f"""
                    () => {{
                        const feeds = window.__INITIAL_STATE__?.feed?.feeds?._value || [];
                        for (const f of feeds) {{
                            if (f.id === '{note_id}' && f.xsecToken) {{
                                return f.xsecToken;
                            }}
                        }}
                        return null;
                    }}
                """)
                if feed_token:
                    xsec_token = feed_token
                    write_job_log(job_id, f"Found xsec_token in feed data")

            # 方法 C: 搜索笔记
            if not xsec_token:
                write_job_log(job_id, "Note not in feed, searching...")
                await page.goto(
                    f"https://www.xiaohongshu.com/search_result?keyword={note_id}&source=web_search_result_notes",
                    wait_until="domcontentloaded", timeout=_PW_TIMEOUT
                )
                await asyncio.sleep(5)

            # 如果找到 xsec_token，导航到笔记页
            if xsec_token:
                note_url = f"https://www.xiaohongshu.com/explore/{note_id}?xsec_token={xsec_token}&xsec_source=pc_feed"
                write_job_log(job_id, f"Navigating to note page with xsec_token...")
                try:
                    await page.goto(note_url, wait_until="domcontentloaded", timeout=_PW_TIMEOUT)
                except Exception as exc:
                    write_job_log(job_id, f"Note page load timeout: {exc}")
                await asyncio.sleep(3)

                page_title = await page.title()
                write_job_log(job_id, f"Note page title: {page_title[:60]}")

                if "你访问的页面不见了" not in page_title:
                    html = await page.content()

                    # 从 __INITIAL_STATE__ 提取
                    state = await page.evaluate("window.__INITIAL_STATE__")
                    if state:
                        note_data = _extract_note_data_from_state(state)
                        write_job_log(job_id, f"Playwright __INITIAL_STATE__: "
                                      f"title={note_data.get('title','')!r}, "
                                      f"desc_len={len(note_data.get('desc',''))}, "
                                      f"images={len(note_data.get('image_urls',[]))}")

                    # 从 swiper-wrapper 提取图片
                    if not note_data.get("image_urls"):
                        swiper_imgs = await page.evaluate("""
                            () => {
                                const swiper = document.querySelector('.swiper-wrapper');
                                if (!swiper) return [];
                                return Array.from(swiper.querySelectorAll('img'))
                                    .map(img => img.src)
                                    .filter(s => s && s.startsWith('http'));
                            }
                        """)
                        if swiper_imgs:
                            note_data["image_urls"] = swiper_imgs
                            write_job_log(job_id, f"Swiper-wrapper: {len(swiper_imgs)} images")

                    # 从 DOM 提取正文
                    if not note_data.get("desc"):
                        dom_text = await page.evaluate("""
                            () => {
                                const sels = ['.note-text', '.content', '.desc', '.note-desc',
                                    '[class*="note-text"]', '[class*="content"]', '[class*="desc"]',
                                    '#detail-desc', '.detail-desc'];
                                for (const sel of sels) {
                                    const el = document.querySelector(sel);
                                    if (el && el.textContent.trim().length > 10)
                                        return el.textContent.trim();
                                }
                                return '';
                            }
                        """)
                        if dom_text:
                            note_data["desc"] = dom_text
                            write_job_log(job_id, f"DOM text: {len(dom_text)} chars")

                    # 从 DOM 提取标题和作者
                    if not note_data.get("title") or not note_data.get("author"):
                        dom_meta = await page.evaluate("""
                            () => {
                                const title = document.title.replace(/\\s*-\\s*小红书$/, '');
                                const author = document.querySelector('.username, .author, [class*="nickname"]');
                                return { title, author: author ? author.textContent.trim() : '' };
                            }
                        """)
                        if dom_meta.get("title") and not note_data.get("title"):
                            note_data["title"] = dom_meta["title"]
                        if dom_meta.get("author") and not note_data.get("author"):
                            note_data["author"] = dom_meta["author"]
                else:
                    write_job_log(job_id, "Note page returned 404 even with xsec_token")
            else:
                write_job_log(job_id, "Could not find xsec_token for this note")

            await browser.close()

    except ImportError:
        write_job_log(job_id, "Playwright not installed, skipping")
    except Exception as exc:
        write_job_log(job_id, f"Playwright error: {exc}")
        logger.exception("Playwright fetch failed")

    return note_data, html


def _guess_image_ext(content_type: str, url: str) -> str:
    content_map = {
        "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
        "image/gif": ".gif", "image/avif": ".avif",
    }
    ext = content_map.get(content_type.split(";")[0].strip().lower())
    if ext:
        return ext
    parsed = urlparse(url)
    if "." in parsed.path:
        ext = parsed.path.rsplit(".", 1)[-1].split("?")[0].lower()
        if ext in ("jpg", "jpeg", "png", "webp", "gif", "avif"):
            return f".{ext}"
    return ".jpg"
