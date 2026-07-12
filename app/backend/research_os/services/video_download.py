"""视频音频下载模块 — 从 B站等平台提取音频。

从 hongququ 项目迁移而来（transcript/audio.py），适配 researchOS 的 asset 存储路径。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import requests

from research_os.services.bilibili_api import BiliSession

logger = logging.getLogger(__name__)

# B站 CDN 请求头
BILI_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
}


class AudioDownloader:
    """B站视频音频下载器。

    使用 BiliSession 获取 DASH 音频流 URL，直接 HTTP 下载为 .m4a 文件。
    """

    def __init__(
        self,
        output_dir: str | Path,
        session: BiliSession | None = None,
    ) -> None:
        """
        Args:
            output_dir: 音频文件输出目录。
            session: BiliSession 实例。为 None 时创建新实例。
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._session = session

    def _ensure_session(self) -> BiliSession:
        """确保有可用的 BiliSession。"""
        if self._session is None:
            self._session = BiliSession()
        return self._session

    def download(self, bvid: str, url: str = "", page: int | None = None, cid: int | None = None) -> Optional[Path]:
        """下载视频指定分P的音频流。

        Args:
            bvid: 视频 BV 号。
            url: 已弃用，保留参数兼容。
            page: 分P页码（从 1 开始）。为 None 时下载第一P。
            cid: 视频 CID（可选）。传入非零值时直接使用，跳过 API 解析。

        Returns:
            下载的音频文件路径（.m4a），失败返回 None。
        """
        session = self._ensure_session()

        # 1. 获取对应分P的 cid（优先使用传入的 CID，否则从 API 解析）
        try:
            if cid:
                resolved_cid = cid
            else:
                info = session.get_video_info(bvid)
                pages = info.get("pages", [])
                if page is not None and len(pages) >= page:
                    resolved_cid = pages[page - 1].get("cid")
                else:
                    resolved_cid = info.get("cid")

            if not resolved_cid:
                page_label = f" (P{page})" if page else ""
                logger.warning("%s%s: 获取 cid 失败", bvid, page_label)
                return None
        except Exception as e:
            page_label = f" (P{page})" if page else ""
            logger.warning("%s%s: 获取视频信息失败 — %s", bvid, page_label, e)
            return None

        # 2. 获取播放信息，提取音频流 URL
        try:
            play = session.get(
                "/player/wbi/playurl",
                params={
                    "bvid": bvid,
                    "cid": resolved_cid,
                    "fnval": 16,
                    "fnver": 0,
                    "fourk": 1,
                    "qn": 128,
                },
                sign=True,
            )
        except Exception as e:
            logger.warning("%s: 获取播放信息失败 — %s", bvid, e)
            return None

        audio_url = self._pick_best_audio_url(play)
        if not audio_url:
            logger.warning("%s: 未找到音频流", bvid)
            return None

        # 3. 下载音频
        return self._download_url(bvid, audio_url)

    def _pick_best_audio_url(self, play_data: dict) -> Optional[str]:
        """从 DASH 响应中挑选最佳音频流 URL。"""
        audio_list = play_data.get("dash", {}).get("audio", [])
        if not audio_list:
            audio_list = play_data.get("dash", {}).get("flac", {}).get("audio", [])

        if not audio_list:
            return None

        audio_list.sort(key=lambda x: x.get("bandwidth", 0), reverse=True)
        best = audio_list[0]

        url = best.get("baseUrl") or (
            best.get("backupUrl", [None])[0] if best.get("backupUrl") else None
        )
        return url

    def _download_url(self, bvid: str, audio_url: str) -> Optional[Path]:
        """从音频 URL 直接 HTTP 下载。"""
        output_path = self.output_dir / f"{bvid}.m4a"
        tmp_path = output_path.with_suffix(".tmp")

        try:
            resp = requests.get(
                audio_url,
                headers=BILI_HEADERS,
                stream=True,
                timeout=300,  # 5 分钟
            )
            resp.raise_for_status()

            with tmp_path.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)

            tmp_path.rename(output_path)
            logger.info("Downloaded audio: %s", output_path)
            return output_path

        except requests.RequestException as e:
            logger.warning("%s: 音频下载失败 — %s", bvid, e)
            if tmp_path.exists():
                tmp_path.unlink()
            return None

    def cleanup(self, bvid: str) -> None:
        """删除指定 BV 号的音频文件。"""
        for f in self.output_dir.iterdir():
            if f.stem == bvid:
                f.unlink(missing_ok=True)
