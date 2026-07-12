"""测试 B站字幕 API 工具函数。"""

import pytest

from research_os.services.bilibili_sub import (
    NoSubtitleError,
    pick_best_subtitle,
)


class TestPickBestSubtitle:
    """测试最佳字幕选择逻辑。"""

    def test_pick_zh_cc_first(self):
        """优先选中文 CC 字幕。"""
        subtitles = [
            {"lan": "zh-CN", "subtitle_url": "/cc/zh.json", "is_ai": False},
            {"lan": "zh-CN", "subtitle_url": "/ai/zh.json", "is_ai": True},
            {"lan": "en", "subtitle_url": "/cc/en.json", "is_ai": False},
        ]
        best = pick_best_subtitle(subtitles)
        assert best is not None
        assert best["lan"] == "zh-CN"
        assert best["is_ai"] is False

    def test_fallback_to_zh_ai(self):
        """无中文 CC 时退化到中文 AI 字幕。"""
        subtitles = [
            {"lan": "zh-CN", "subtitle_url": "/ai/zh.json", "is_ai": True},
            {"lan": "en", "subtitle_url": "/cc/en.json", "is_ai": False},
        ]
        best = pick_best_subtitle(subtitles)
        assert best is not None
        assert best["lan"] == "zh-CN"
        assert best["is_ai"] is True

    def test_fallback_to_any_cc(self):
        """无中文字幕时选任意 CC 字幕。"""
        subtitles = [
            {"lan": "ja", "subtitle_url": "/ai/ja.json", "is_ai": True},
            {"lan": "en", "subtitle_url": "/cc/en.json", "is_ai": False},
        ]
        best = pick_best_subtitle(subtitles)
        assert best is not None
        assert best["lan"] == "en"
        assert best["is_ai"] is False

    def test_fallback_to_any(self):
        """无 CC 字幕时选任意字幕。"""
        subtitles = [
            {"lan": "ja", "subtitle_url": "/ai/ja.json", "is_ai": True},
        ]
        best = pick_best_subtitle(subtitles)
        assert best is not None
        assert best["lan"] == "ja"

    def test_empty_list_returns_none(self):
        """空字幕列表返回 None。"""
        assert pick_best_subtitle([]) is None

    def test_prefer_specified_lang(self):
        """支持指定首选语言。"""
        subtitles = [
            {"lan": "ja", "subtitle_url": "/cc/ja.json", "is_ai": False},
            {"lan": "zh-CN", "subtitle_url": "/cc/zh.json", "is_ai": False},
        ]
        best = pick_best_subtitle(subtitles, prefer_lang="ja")
        assert best is not None
        assert best["lan"] == "ja"
