"""B站字幕 API 封装。

从红旗渠项目迁移（hongququ/transcript/bilibili_sub.py），
提供获取视频 CID、下载 CC 字幕和 AI 字幕的功能。
"""

from __future__ import annotations

import logging
from typing import Any

from research_os.services.bilibili_api import BiliSession, BILI_API_BASE

logger = logging.getLogger(__name__)

# 首选字幕语言
PREFERRED_LANG = "zh-CN"


class NoSubtitleError(Exception):
    """视频无可用字幕。"""
    pass


def get_video_cid(session: BiliSession, bvid: str, page: int | None = None) -> int:
    """获取视频指定分P的 CID（用于获取字幕）。

    B站 /web-interface/view 的 page 查询参数不会改变顶层 cid，
    需要通过 response.pages[page-1].cid 获取正确分P的 cid。

    Args:
        session: B站 API 会话。
        bvid: 视频 BV 号。
        page: 分P页码（从 1 开始）。为 None 时获取第一P。

    Returns:
        对应分P的 CID。

    Raises:
        NoSubtitleError: 无法获取 CID。
    """
    data = session.get_video_info(bvid)

    if page is not None and page > 1:
        pages = data.get("pages", [])
        if len(pages) >= page:
            cid = pages[page - 1].get("cid", 0)
        else:
            raise NoSubtitleError(
                f"{bvid} 只有 {len(pages)} 个分P，请求了 P{page}"
            )
    else:
        cid = data.get("cid", 0)

    if not cid:
        raise NoSubtitleError(f"无法获取 {bvid}" + (f" (P{page})" if page else "") + " 的 CID")
    return cid


def get_subtitle_list(
    session: BiliSession,
    bvid: str,
    cid: int,
) -> list[dict[str, Any]]:
    """获取视频的字幕列表（含 CC 字幕和 AI 字幕）。

    Args:
        session: B站 API 会话。
        bvid: 视频 BV 号。
        cid: 视频 CID。

    Returns:
        字幕列表，每个元素包含 id, lan, lan_doc, subtitle_url 等字段。
    """
    data = session.get(
        "/player/wbi/v2",
        params={"bvid": bvid, "cid": cid},
        sign=True,
    )
    subtitle_data = data.get("subtitle", {})
    subtitles: list[dict[str, Any]] = subtitle_data.get("subtitles", [])
    if not subtitles and session.cookie:
        logger.warning(
            "B站 /player/wbi/v2 返回空字幕列表 (bvid=%s, cid=%s)，Cookie 可能已过期或无效",
            bvid, cid,
        )
    return subtitles


def download_subtitle(
    session: BiliSession,
    subtitle_url: str,
) -> list[dict[str, Any]]:
    """下载单个字幕文件的内容。

    Args:
        session: B站 API 会话。
        subtitle_url: 字幕 JSON 文件的 URL（相对路径如 /ai_subtitle/...）。

    Returns:
        字幕片段列表：[{from, to, content}, ...]。
    """
    # URL 补全
    if not subtitle_url:
        raise ValueError("Empty subtitle URL")
    if subtitle_url.startswith("//"):
        subtitle_url = "https:" + subtitle_url
    elif subtitle_url.startswith("/"):
        # 相对路径补全为 B站 CDN 绝对 URL
        subtitle_url = f"https://i0.hdslb.com{subtitle_url}"
    elif not subtitle_url.startswith("http"):
        subtitle_url = f"https://i0.hdslb.com/{subtitle_url}"

    resp = session._session.get(subtitle_url, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    # 两种格式兼容
    if "body" in data:
        return data["body"]
    return data.get("data", {}).get("body", [])


def list_available_subtitles(
    session: BiliSession,
    bvid: str,
    page: int | None = None,
    cid: int | None = None,
) -> list[dict[str, Any]]:
    """列出视频指定分P的所有可用字幕（包括 CC 和 AI）。

    Args:
        session: B站 API 会话。
        bvid: 视频 BV 号。
        page: 分P页码（从 1 开始）。为 None 时获取第一P。
        cid: 视频 CID（可选）。传入非零值时直接使用，跳过 API 解析。

    Returns:
        字幕列表，每条含 lan, lan_doc, subtitle_url, is_ai 等。
    """
    if cid:
        resolved_cid = cid
    else:
        resolved_cid = get_video_cid(session, bvid, page=page)
    subtitles = get_subtitle_list(session, bvid, resolved_cid)

    # 标记是否为 AI 字幕（URL 路径含 ai_subtitle）
    for sub in subtitles:
        url = sub.get("subtitle_url", "")
        sub["is_ai"] = "/ai_subtitle/" in url

    return subtitles


def pick_best_subtitle(
    subtitles: list[dict[str, Any]],
    prefer_lang: str = PREFERRED_LANG,
) -> dict[str, Any] | None:
    """选择最佳字幕。

    优先级：指定语言的 CC 字幕 > 指定语言的 AI 字幕 > 其他语言 CC 字幕 > 任意字幕。

    Args:
        subtitles: 字幕列表。
        prefer_lang: 首选语言代码，默认 zh-CN。

    Returns:
        最佳字幕条目，或 None。
    """
    if not subtitles:
        return None

    # 首选：指定语言的非 AI 字幕（CC）
    for sub in subtitles:
        if sub.get("lan", "") == prefer_lang and not sub.get("is_ai", False):
            return sub

    # 其次：指定语言的 AI 字幕
    for sub in subtitles:
        if sub.get("lan", "") == prefer_lang and sub.get("is_ai", False):
            return sub

    # 再次：任何 CC 字幕
    for sub in subtitles:
        if not sub.get("is_ai", False):
            return sub

    # 最后：随便一个
    return subtitles[0]
