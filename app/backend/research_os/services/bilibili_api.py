"""B站 API 基础封装 — WBI 签名、Cookie 管理、错误处理。

从 hongququ 项目迁移而来（collector/wbi.py + collector/api.py）。
"""

from __future__ import annotations

import time
import urllib.parse
from functools import reduce
from hashlib import md5
from typing import Any, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# WBI 签名混淆表（固定值，B站前端硬编码）
MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 52, 44, 34,
]

# API 基地址
BILI_API_BASE = "https://api.bilibili.com/x"

# 默认请求头
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
}


def get_mixin_key(orig: str) -> str:
    """对 img_key 和 sub_key 进行字符顺序打乱编码。"""
    return reduce(lambda s, i: s + orig[i], MIXIN_KEY_ENC_TAB, "")[:32]


def get_wbi_keys(session: requests.Session | None = None) -> tuple[str, str]:
    """从 B站导航接口获取最新的 img_key 和 sub_key。

    Returns:
        (img_key, sub_key) 元组。
    """
    s = session or requests.Session()
    headers = {
        "User-Agent": DEFAULT_HEADERS["User-Agent"],
        "Referer": DEFAULT_HEADERS["Referer"],
    }
    resp = s.get("https://api.bilibili.com/x/web-interface/nav", headers=headers)
    resp.raise_for_status()
    json_content = resp.json()
    img_url: str = json_content["data"]["wbi_img"]["img_url"]
    sub_url: str = json_content["data"]["wbi_img"]["sub_url"]
    img_key = img_url.rsplit("/", 1)[1].split(".")[0]
    sub_key = sub_url.rsplit("/", 1)[1].split(".")[0]
    return img_key, sub_key


def enc_wbi(
    params: dict[str, Any],
    img_key: str,
    sub_key: str,
) -> dict[str, Any]:
    """为请求参数进行 WBI 签名，添加 wts 和 w_rid 字段。"""
    mixin_key = get_mixin_key(img_key + sub_key)
    signed = {str(k): str(v) for k, v in params.items()}
    signed["wts"] = str(int(time.time()))
    query = urllib.parse.urlencode(sorted(signed.items()))
    wbi_sign = md5((query + mixin_key).encode()).hexdigest()
    signed["w_rid"] = wbi_sign
    return signed


class BiliApiError(Exception):
    """B站 API 返回的业务错误。"""

    def __init__(self, code: int, message: str, url: str = "") -> None:
        self.code = code
        self.message = message
        self.url = url
        super().__init__(f"[{code}] {message} (url: {url})")


class BiliSession:
    """B站 API 会话封装。

    管理 Cookie、WBI 签名、请求重试和限速。
    """

    def __init__(self, cookie: str = "") -> None:
        self._session = requests.Session()

        # 配置重试策略
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

        self.set_cookie(cookie)

        # WBI 缓存
        self._img_key: str = ""
        self._sub_key: str = ""
        self._wbi_fetched_at: float = 0.0
        self._wbi_ttl: float = 1800.0  # 半小时刷新一次

        # 限速
        self._last_request_time: float = 0.0
        self._min_interval: float = 0.3  # 300ms

    def set_cookie(self, cookie: str) -> None:
        """设置 Cookie。"""
        if cookie:
            self._session.headers.update({"Cookie": cookie})

    @property
    def cookie(self) -> str:
        return self._session.headers.get("Cookie", "")

    def _rate_limit(self) -> None:
        """简单的请求限速。"""
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)

    def _refresh_wbi_keys(self) -> None:
        """刷新 WBI 签名密钥缓存。"""
        now = time.time()
        if now - self._wbi_fetched_at > self._wbi_ttl or not self._img_key:
            try:
                self._img_key, self._sub_key = get_wbi_keys(self._session)
                self._wbi_fetched_at = now
            except (KeyError, requests.RequestException) as e:
                if not self._img_key:
                    raise RuntimeError(f"获取 WBI 密钥失败: {e}") from e

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: Any = None,
        sign: bool = False,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """发起 B站 API 请求。"""
        self._rate_limit()

        url = f"{BILI_API_BASE}{path}"
        req_headers = {**DEFAULT_HEADERS, **(headers or {})}

        if sign:
            self._refresh_wbi_keys()
            params = enc_wbi(params or {}, self._img_key, self._sub_key)

        resp = self._session.request(
            method, url, params=params, data=data, headers=req_headers, timeout=30,
        )
        self._last_request_time = time.time()

        # 412 + WBI 签名 → 密钥过期，刷新后重试一次
        if resp.status_code == 412 and sign:
            self._img_key = ""
            self._wbi_fetched_at = 0.0
            self._refresh_wbi_keys()
            params = enc_wbi(params or {}, self._img_key, self._sub_key)
            resp = self._session.request(
                method, url, params=params, data=data, headers=req_headers, timeout=30,
            )
            self._last_request_time = time.time()

        resp.raise_for_status()

        json_data: dict = resp.json()
        code = json_data.get("code", -1)
        if code != 0:
            raise BiliApiError(
                code=code,
                message=json_data.get("message", "unknown error"),
                url=url,
            )

        return json_data.get("data", {})

    def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        sign: bool = False,
    ) -> dict[str, Any]:
        """GET 请求便捷方法。"""
        return self.request("GET", path, params=params, sign=sign)

    def post(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: Any = None,
        sign: bool = False,
    ) -> dict[str, Any]:
        """POST 请求便捷方法。"""
        return self.request("POST", path, params=params, data=data, sign=sign)

    def get_video_info(self, bvid: str, page: int | None = None) -> dict[str, Any]:
        """获取视频元数据，支持指定分P。

        Args:
            bvid: 视频 BV 号。
            page: 分P页码（从 1 开始）。为 None 时获取第一P。
        """
        params: dict[str, Any] = {"bvid": bvid}
        if page is not None:
            params["page"] = page
        return self.get("/web-interface/view", params=params)

    # ─── 收藏夹相关 ──────────────────────────────────────

    def get_favorites_list(self, up_mid: int) -> list[dict[str, Any]]:
        """获取指定用户创建的收藏夹列表（一次返回全部）。"""
        data = self.get(
            "/v3/fav/folder/created/list-all",
            params={"up_mid": up_mid},
            sign=True,
        )
        return data.get("list", [])

    def get_fav_resource_list(
        self,
        fav_id: int,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """获取收藏夹内的视频列表（单页）。"""
        return self.get(
            "/v3/fav/resource/list",
            params={
                "media_id": fav_id,
                "pn": page,
                "ps": min(page_size, 20),
                "platform": "web",
            },
            sign=True,
        )

    def crawl_fav_resources(
        self,
        fav_id: int,
        max_pages: int = 0,
    ) -> list[dict[str, Any]]:
        """爬取收藏夹内所有视频（自动翻页）。

        Returns:
            视频元数据列表，每个元素包含 bvid, title, author, duration 等字段。
        """
        import time as _time

        result: list[dict[str, Any]] = []

        try:
            first_page = self.get_fav_resource_list(fav_id, page=1)
        except Exception:
            return []

        def _get_medias(page_data: dict) -> list[dict]:
            return page_data.get("medias") or page_data.get("media_list") or []

        items = _get_medias(first_page)
        if not items:
            return []

        result.extend(items)
        has_more = first_page.get("has_more", len(items) >= 20)
        page = 2

        while has_more:
            if max_pages > 0 and page > max_pages:
                break

            _time.sleep(0.5)
            try:
                page_data = self.get_fav_resource_list(fav_id, page=page)
            except Exception:
                break

            items = _get_medias(page_data)
            if not items:
                break

            result.extend(items)
            has_more = page_data.get("has_more", len(items) >= 20)
            page += 1

        return result

    @staticmethod
    def extract_video_metadata(item: dict[str, Any]) -> dict[str, Any]:
        """从 API 返回的 media item 提取标准化视频元数据。"""
        return {
            "bvid": item.get("bvid", ""),
            "title": item.get("title", ""),
            "author": (item.get("upper") or item.get("owner") or {}).get("name", ""),
            "author_mid": (item.get("upper") or item.get("owner") or {}).get("mid", 0),
            "duration": item.get("duration", 0),
            "pubdate": item.get("pubdate", 0),
            "intro": item.get("intro", ""),
            "pic": item.get("cover", item.get("pic", "")),
        }

    def close(self) -> None:
        """关闭会话。"""
        self._session.close()
