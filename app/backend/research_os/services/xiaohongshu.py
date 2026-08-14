"""小红书访问治理 —— 双通道限流、随机节奏、传输伪装、配额与止损。

核心组件：
- `XhsAccessGovernor`：全局单例。主站通道（串行 + 随机间隔 + 配额）与
  CDN 通道（并发上限 + 图片间抖动）分离控制。
- `classify_main_response`：主站响应信号分类，识别风控/404/网络错误。
- `_UA_POOL`：成对轮换的浏览器 UA（UA + 配套 sec-ch-ua）。
- `fetch_main`：用 curl_cffi 伪造 Chrome TLS 指纹发起主站请求。

设计依据：openspec/changes/xhs-anti-bot-governor/design.md
"""

import asyncio
import logging
import random
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum

from curl_cffi.requests import AsyncSession as CurlAsyncSession
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.base import utcnow
from research_os.models.pipeline_job import JobStatus, JobType, PipelineJob
from research_os.models.xhs_quota_counter import XhsQuotaCounter

logger = logging.getLogger(__name__)


# ─── UA 轮换池（每个 UA 绑定配套 sec-ch-ua，成对轮换避免指纹矛盾） ───
_UA_POOL: list[dict[str, str]] = [
    {
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        ),
        "sec-ch-ua": '"Google Chrome";v="125", "Chromium";v="125", "Not.A/Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    },
    {
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    },
    {
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "sec-ch-ua": '"Google Chrome";v="126", "Chromium";v="126", "Not.A/Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    },
    {
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0"
        ),
        "sec-ch-ua": '"Microsoft Edge";v="125", "Chromium";v="125", "Not.A/Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    },
]


def _build_main_headers(ua: dict[str, str]) -> dict[str, str]:
    """构造与真实浏览器一致的主站请求头。"""
    return {
        "User-Agent": ua["user_agent"],
        "sec-ch-ua": ua["sec-ch-ua"],
        "sec-ch-ua-mobile": ua["sec-ch-ua-mobile"],
        "sec-ch-ua-platform": ua["sec-ch-ua-platform"],
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.xiaohongshu.com/",
        "sec-fetch-site": "same-origin",
        "sec-fetch-mode": "navigate",
        "sec-fetch-dest": "document",
        "Priority": "u=0, i",
    }


def sample_main_interval() -> float:
    """fat-tail 间隔采样：短间隔为主（默认 3–7s）+ 偶发长 pause（默认 10–20s）。

    真人浏览是"读得快时 3s、停下来读时 20s"的偏态分布，
    固定 sleep 或均匀随机都有可测的统计特征。
    """
    if random.random() < settings.xhs_long_pause_probability:
        return random.uniform(*settings.xhs_main_long_pause_range)
    return random.uniform(*settings.xhs_main_interval_range)


# ─── 主站响应分类 ───
class MainResponseClass(Enum):
    OK = "ok"
    BLOCKED = "blocked"  # 403 / 验证滑块页 / 风控重定向 / "操作过于频繁"
    NOT_FOUND = "not_found"  # 404（笔记被删 / 登录态失效重定向）
    NETWORK_ERROR = "network_error"  # 超时 / 5xx


_BLOCKED_MARKERS = ("操作过于频繁", "环境异常", "安全验证", "滑块", "captcha", "verify")


def classify_main_response(status: int, text: str, final_url: str) -> MainResponseClass:
    """根据状态码、页面文本与最终 URL 分类主站响应。"""
    if status == 0:
        return MainResponseClass.NETWORK_ERROR
    if status == 403:
        return MainResponseClass.BLOCKED
    if "r.xiaohongshu.com" in final_url:
        return MainResponseClass.BLOCKED
    # 无/过期 xsec_token 或风控签名拦截：重定向到 /404?source=/404/sec_*
    # （与"笔记被删"的普通 404 不同，属访问被拦截，应暂停整批而非永久失败）
    if "/404?source=/404/sec" in final_url:
        return MainResponseClass.BLOCKED
    lowered = (text or "").lower()
    if any(marker in lowered for marker in _BLOCKED_MARKERS):
        return MainResponseClass.BLOCKED
    if "/404" in final_url or "你访问的页面不见了" in lowered:
        return MainResponseClass.NOT_FOUND
    if status == 404:
        return MainResponseClass.NOT_FOUND
    if status >= 500:
        return MainResponseClass.NETWORK_ERROR
    return MainResponseClass.OK


# ─── 配额窗口键 ───
def _hour_window(dt: datetime) -> str:
    return f"hour:{dt.strftime('%Y-%m-%dT%H')}"


def _day_window(dt: datetime) -> str:
    return f"day:{dt.strftime('%Y-%m-%d')}"


# ─── Governor 单例 ───
@dataclass
class MainPermit:
    """主站通道许可。deferred=True 表示配额不足，调用方应将 job 推迟到下一窗口。"""

    deferred: bool = False


class XhsAccessGovernor:
    """小红书访问治理器（进程内单例，`asyncio.Lock` 保护）。"""

    _instance: "XhsAccessGovernor | None" = None

    def __init__(self) -> None:
        self._main_lock = asyncio.Lock()  # 主站通道互斥（并发恒为 1）
        self._last_main_at = 0.0  # 上次主站请求时间戳（monotonic）
        self._cdn_sem = asyncio.Semaphore(settings.xhs_cdn_concurrency)
        self._ua_index = 0

    @classmethod
    def get(cls) -> "XhsAccessGovernor":
        """获取全局单例。"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    # ── 主站通道 ──

    async def main_acquire(self, db: AsyncSession) -> MainPermit:
        """获取主站通道许可：先查配额，再按随机间隔节流，最后递增计数。"""
        async with self._main_lock:
            if not await self._check_quota(db):
                return MainPermit(deferred=True)
            now = time.monotonic()
            elapsed = now - self._last_main_at
            delay = sample_main_interval() - elapsed
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_main_at = time.monotonic()
            await self._increment_quota(db)
            return MainPermit()

    # ── CDN 通道 ──

    @asynccontextmanager
    async def cdn_acquire(self):
        """CDN 图片下载许可：并发上限 + 图片间随机抖动。"""
        async with self._cdn_sem:
            jitter = random.uniform(*settings.xhs_cdn_image_interval_range)
            if jitter > 0:
                await asyncio.sleep(jitter)
            yield

    # ── 传输 ──

    def _next_ua(self) -> dict[str, str]:
        entry = _UA_POOL[self._ua_index % len(_UA_POOL)]
        self._ua_index += 1
        return entry

    async def fetch_main(self, url: str, cookies: dict) -> tuple[int, str, str]:
        """用 curl_cffi 发起主站请求（UA 轮换 + Chrome TLS 指纹）。

        Returns:
            (status, text, final_url)；网络错误返回 (0, "", "")。
        """
        headers = _build_main_headers(self._next_ua())
        try:
            async with CurlAsyncSession(
                impersonate="chrome",
                cookies=cookies,
                timeout=30.0,
            ) as client:
                resp = await client.get(url, headers=headers, allow_redirects=True)
            return resp.status_code, resp.text, str(resp.url)
        except Exception as exc:
            logger.warning("XHS main request failed: %s", exc)
            return 0, "", ""

    # ── 配额 ──

    async def _check_quota(self, db: AsyncSession) -> bool:
        now = utcnow()
        for key, limit in (
            (_hour_window(now), settings.xhs_hourly_quota),
            (_day_window(now), settings.xhs_daily_quota),
        ):
            row = await db.get(XhsQuotaCounter, key)
            if row is not None and row.count >= limit:
                logger.warning("XHS quota exceeded for window %s (%d/%d)", key, row.count, limit)
                return False
        return True

    async def _increment_quota(self, db: AsyncSession) -> None:
        now = utcnow()
        for key in (_hour_window(now), _day_window(now)):
            row = await db.get(XhsQuotaCounter, key)
            if row is None:
                db.add(XhsQuotaCounter(window_key=key, count=1))
            else:
                row.count += 1
        await db.commit()

    # ── 止损 ──

    async def pause_pending_xhs_jobs(self, db: AsyncSession, pause_hours: int) -> int:
        """命中风控信号后，将全部待处理 FETCH_XHS job 的 run_after 推迟，暂停整批。

        Returns:
            被推迟的 job 数量。
        """
        pause_until = datetime.now(timezone.utc) + timedelta(hours=pause_hours)
        stmt = (
            update(PipelineJob)
            .where(
                PipelineJob.job_type == JobType.FETCH_XHS,
                PipelineJob.status == JobStatus.PENDING,
            )
            .values(run_after=pause_until)
        )
        result = await db.execute(stmt)
        await db.commit()
        if result.rowcount > 0:
            logger.warning(
                "XHS anti-bot signal: paused %d pending FETCH_XHS job(s) for %d hours",
                result.rowcount,
                pause_hours,
            )
        return result.rowcount


def get_governor() -> XhsAccessGovernor:
    """获取全局治理器实例（便捷入口）。"""
    return XhsAccessGovernor.get()
