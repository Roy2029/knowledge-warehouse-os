"""小红书访问治理单元测试。

覆盖：
- fat-tail 间隔采样分布（7.1）
- CDN 并发不超过上限（7.1）
- 图片下载 1→2→3 自然序 + 并发封顶（7.1）
- `classify_main_response()` 分类正确（7.2）
- 主站配额 deferred 行为（4.2）
"""

import asyncio

import pytest

from research_os.config import settings
from research_os.services.xiaohongshu import (
    MainResponseClass,
    XhsAccessGovernor,
    classify_main_response,
    sample_main_interval,
)
from research_os.worker.xiaohongshu_handler import _download_images_concurrent


def _pin_intervals(monkeypatch) -> None:
    """固定治理参数，使测试确定可复现。"""
    monkeypatch.setattr(settings, "xhs_main_interval_range", (3.0, 7.0))
    monkeypatch.setattr(settings, "xhs_main_long_pause_range", (10.0, 20.0))
    monkeypatch.setattr(settings, "xhs_long_pause_probability", 0.15)


# ─── 7.1 fat-tail 采样分布 ───


def test_sample_main_interval_bounds(monkeypatch):
    _pin_intervals(monkeypatch)
    samples = [sample_main_interval() for _ in range(2000)]
    assert all(s >= 3.0 for s in samples), "间隔不得低于常规下限 3s"
    assert all(s <= 20.0 for s in samples), "间隔不得超过长 pause 上限 20s"
    # 长 pause（≥10s）占比应接近 15%
    long_ratio = sum(1 for s in samples if s >= 10.0) / len(samples)
    assert 0.10 <= long_ratio <= 0.20, f"长 pause 占比 {long_ratio:.3f} 偏离 15% 太多"
    # 短间隔与长 pause 都应出现（fat-tail，非固定值）
    assert any(s < 10 for s in samples)
    assert any(s >= 10 for s in samples)


# ─── 7.1 CDN 并发上限 ───


@pytest.mark.asyncio
async def test_cdn_concurrency_cap(monkeypatch):
    monkeypatch.setattr(settings, "xhs_cdn_concurrency", 3)
    monkeypatch.setattr(settings, "xhs_cdn_image_interval_range", (0.0, 0.0))
    gov = XhsAccessGovernor()  # 独立实例，避免全局单例被污染

    active = 0
    max_active = 0

    async def task():
        nonlocal active, max_active
        async with gov.cdn_acquire():
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.01)
            active -= 1

    await asyncio.gather(*(task() for _ in range(20)))
    assert max_active <= 3, f"CDN 并发实际达到 {max_active}，超过上限 3"


# ─── 7.1 图片下载自然序 + 并发封顶 ───


@pytest.mark.asyncio
async def test_download_images_natural_order_and_concurrency(monkeypatch, db, tmp_path):
    monkeypatch.setattr(settings, "xhs_cdn_concurrency", 3)
    monkeypatch.setattr(settings, "xhs_cdn_image_interval_range", (0.0, 0.0))
    monkeypatch.setattr(settings, "data_dir", tmp_path)  # assets_dir 由 data_dir 派生

    urls = [f"https://cdn.example.com/pic_{i}.jpg" for i in range(6)]
    issue_order: list[int] = []
    active = 0
    max_active = 0

    class FakeResp:
        def __init__(self) -> None:
            self.content = b"\xff\xd8\xff\xe0 fake-jpeg"
            self.headers = {"content-type": "image/jpeg"}

        def raise_for_status(self) -> None:
            pass

    class FakeImgClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, timeout=None):
            nonlocal active, max_active
            idx = urls.index(url)
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.005)
            active -= 1
            issue_order.append(idx)
            return FakeResp()

    monkeypatch.setattr(
        "research_os.worker.xiaohongshu_handler.httpx.AsyncClient", FakeImgClient
    )

    governor = XhsAccessGovernor()
    assets, failures = await _download_images_concurrent(db, "job1", "src1", urls, governor)

    assert failures == 0
    assert len(assets) == 6
    # 1→2→3 自然序发出（worker 从共享迭代器顺序取号）
    assert issue_order == [0, 1, 2, 3, 4, 5], f"发出顺序异常: {issue_order}"
    # 并发不超上限
    assert max_active <= 3, f"并发实际达到 {max_active}"
    # 文件落盘
    img_dir = tmp_path / "assets" / "src1" / "images"
    assert len(list(img_dir.glob("image_*.jpg"))) == 6


# ─── 7.2 classify_main_response 分类 ───


@pytest.mark.parametrize(
    "status,text,final_url,expected",
    [
        (0, "", "", MainResponseClass.NETWORK_ERROR),
        (403, "<html>Forbidden</html>", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.BLOCKED),
        (200, "操作过于频繁，请稍后再试", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.BLOCKED),
        (200, "进行安全验证", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.BLOCKED),
        (200, "环境异常", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.BLOCKED),
        (200, "", "https://r.xiaohongshu.com/cfe/r/abcdef", MainResponseClass.BLOCKED),
        # 无/过期 xsec_token 的风控拦截重定向（不是笔记被删）
        (200, "小红书 - 你访问的页面不见了",
         "https://www.xiaohongshu.com/404?source=/404/sec_AbC?redirectPath=xyz",
         MainResponseClass.BLOCKED),
        (200, "你访问的页面不见了", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.NOT_FOUND),
        (200, "", "https://www.xiaohongshu.com/explore/abc/404", MainResponseClass.NOT_FOUND),
        (404, "<html>not found</html>", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.NOT_FOUND),
        (500, "internal server error", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.NETWORK_ERROR),
        (502, "", "", MainResponseClass.NETWORK_ERROR),
        (200, "<html>笔记正文 content</html>", "https://www.xiaohongshu.com/explore/abc",
         MainResponseClass.OK),
    ],
)
def test_classify_main_response(status, text, final_url, expected):
    assert classify_main_response(status, text, final_url) == expected


# ─── 4.2 主站配额 deferred ───


@pytest.mark.asyncio
async def test_main_acquire_deferred_on_quota(db, monkeypatch):
    monkeypatch.setattr(settings, "xhs_hourly_quota", 1)
    monkeypatch.setattr(settings, "xhs_daily_quota", 100)
    monkeypatch.setattr(settings, "xhs_main_interval_range", (0.0, 0.0))
    monkeypatch.setattr(settings, "xhs_main_long_pause_range", (0.0, 0.0))
    monkeypatch.setattr(settings, "xhs_long_pause_probability", 0.0)

    gov = XhsAccessGovernor()  # 独立实例
    first = await gov.main_acquire(db)
    assert first.deferred is False
    second = await gov.main_acquire(db)
    assert second.deferred is True, "小时配额耗尽后应返回 deferred"
