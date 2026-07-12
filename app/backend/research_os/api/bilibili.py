"""B站 API 路由 —— 扫码登录 + 收藏夹导入。

登录流程使用 B 站 passport API（非官方 OAuth），
Cookie 持久化到 RESEARCH_OS_BILIBILI_COOKIE 配置项。
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import qrcode
import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.base import get_db
from research_os.models.collection import Collection
from research_os.models.pipeline_job import JobType
from research_os.models.source import Source, SourceType
from research_os.services.bilibili_api import BiliSession
from research_os.services.pipeline import create_job

logger = logging.getLogger(__name__)

router = APIRouter(tags=["bilibili"])

# ─── 常量 ──────────────────────────────────────────────────

GENERATE_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"

REQUIRED_COOKIE_KEYS = (
    "SESSDATA",
    "bili_jct",
    "DedeUserID",
    "DedeUserID__ckMd5",
    "sid",
)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


# ─── 辅助函数 ──────────────────────────────────────────────


def _update_env(key: str, value: str) -> None:
    """将键值对写入 .env 文件（更新或追加）。"""
    env_path = Path(settings.model_config.get("env_file", ".env"))
    if not env_path.is_absolute():
        env_path = settings.project_root / env_path

    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
        if f"{key}=" in content:
            content = re.sub(
                rf"^{key}=.*",
                f'{key}="{value}"',
                content,
                flags=re.MULTILINE,
            )
        else:
            content += f'\n{key}="{value}"\n'
    else:
        content = f'{key}="{value}"\n'

    env_path.write_text(content, encoding="utf-8")


def _extract_cookie_from_session(session: requests.Session) -> str:
    """从 requests.Session 中提取关键 Cookie 字段。"""
    parts = []
    for key in REQUIRED_COOKIE_KEYS:
        val = session.cookies.get(key, domain=".bilibili.com")
        if val:
            parts.append(f"{key}={val}")
    return "; ".join(parts)


# ─── Schemas ───────────────────────────────────────────────


class QrcodeResponse(BaseModel):
    qrcode_key: str
    qrcode_image: str  # base64 PNG


class LoginStatusResponse(BaseModel):
    status: int  # 86101=未扫码, 86090=已扫码, 0=成功, 86038=过期
    message: str


class LoginCheckResponse(BaseModel):
    logged_in: bool
    uname: Optional[str] = None
    avatar: Optional[str] = None
    uid: Optional[int] = None
    created_at: Optional[str] = None  # 登录时间（ISO 8601）
    expires_in_days: int = 0  # 预估剩余有效天数（B站 SESSDATA 约 30 天有效期）


class FavoriteItem(BaseModel):
    id: int
    title: str
    media_count: int


class FavoritesListResponse(BaseModel):
    favorites: list[FavoriteItem]


class FavoritePreviewItem(BaseModel):
    bvid: str
    title: str
    author: str
    duration: int  # 秒


class FavoritesPreviewResponse(BaseModel):
    fav_id: int
    fav_title: str
    videos: list[FavoritePreviewItem]
    total: int


class FavoritesImportRequest(BaseModel):
    fav_ids: list[int] = Field(..., min_length=1, max_length=20)
    collection_name: Optional[str] = None  # 为空则用收藏夹标题


class FavoritesImportResponse(BaseModel):
    collection_id: str
    total: int
    new: int
    skipped: int
    message: str


# ─── 登录端点 ──────────────────────────────────────────────


@router.post("/bilibili/login/qrcode", response_model=QrcodeResponse)
async def generate_qrcode():
    """生成 B站扫码登录二维码。"""
    session = requests.Session()
    session.headers.update({
        "User-Agent": DEFAULT_UA,
        "Referer": "https://www.bilibili.com/",
    })

    try:
        resp = session.get(GENERATE_URL, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"获取二维码失败: {e}")

    if data.get("code") != 0:
        raise HTTPException(
            status_code=502,
            detail=f"B站 API 错误: {data.get('message', '未知错误')}",
        )

    inner = data["data"]
    qrcode_key = inner["qrcode_key"]
    qrcode_url = inner["url"]

    # 生成二维码图片 → base64
    img = qrcode.make(qrcode_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    qrcode_image = base64.b64encode(buf.read()).decode()

    return QrcodeResponse(qrcode_key=qrcode_key, qrcode_image=qrcode_image)


@router.get("/bilibili/login/status", response_model=LoginStatusResponse)
async def poll_login_status(qrcode_key: str):
    """轮询扫码状态。"""
    session = requests.Session()
    session.headers.update({
        "User-Agent": DEFAULT_UA,
        "Referer": "https://www.bilibili.com/",
    })

    try:
        resp = session.get(
            POLL_URL,
            params={"qrcode_key": qrcode_key},
            timeout=15,
        )
        resp.raise_for_status()
        body = resp.json()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"轮询失败: {e}")

    if body.get("code") != 0:
        raise HTTPException(
            status_code=502,
            detail=f"轮询错误: {body.get('message', '未知错误')}",
        )

    inner_code = body["data"].get("code", -1)
    message = body["data"].get("message", "")

    status_labels = {
        86101: "等待扫码",
        86090: "已扫码，请在手机上确认登录",
        0: "登录成功",
        86038: "二维码已过期",
    }
    display_msg = status_labels.get(inner_code, message or f"状态码: {inner_code}")

    # 登录成功后提取 Cookie 并持久化
    if inner_code == 0:
        cookie_str = _extract_cookie_from_session(session)
        if cookie_str:
            _update_env("RESEARCH_OS_BILIBILI_COOKIE", cookie_str)
            # 同步更新内存中的 settings
            settings.bilibili_cookie = cookie_str
            # 记录登录时间戳
            now_ts = str(int(time.time()))
            _update_env("RESEARCH_OS_BILIBILI_LOGIN_AT", now_ts)
            settings.bilibili_login_at = now_ts
            logger.info("B站登录成功，Cookie 已保存（时间戳: %s）", now_ts)

    return LoginStatusResponse(status=inner_code, message=display_msg)


@router.get("/bilibili/login/check", response_model=LoginCheckResponse)
async def check_login():
    """检查当前 B站登录态及有效期。"""
    cookie = settings.bilibili_cookie
    if not cookie:
        return LoginCheckResponse(logged_in=False)

    # 计算预估剩余天数（B站 SESSDATA 有效期通常约 30 天）
    login_at = getattr(settings, "bilibili_login_at", None)
    created_at = None
    expires_in_days = 0
    if login_at:
        try:
            login_ts = int(login_at)
            created_at = datetime.fromtimestamp(login_ts, tz=timezone.utc).isoformat()
            elapsed_days = (time.time() - login_ts) / 86400
            expires_in_days = max(0, int(30 - elapsed_days))
        except (ValueError, OSError):
            pass

    try:
        session = BiliSession(cookie)
        nav_data = session.get("/web-interface/nav", sign=False)
        session.close()
        return LoginCheckResponse(
            logged_in=True,
            uname=nav_data.get("uname", ""),
            avatar=nav_data.get("face", ""),
            uid=nav_data.get("mid", 0),
            created_at=created_at,
            expires_in_days=expires_in_days,
        )
    except Exception:
        return LoginCheckResponse(
            logged_in=False,
            created_at=created_at,
            expires_in_days=0,
        )


@router.post("/bilibili/login/logout")
async def logout():
    """清除 B站 Cookie。"""
    _update_env("RESEARCH_OS_BILIBILI_COOKIE", "")
    _update_env("RESEARCH_OS_BILIBILI_LOGIN_AT", "")
    settings.bilibili_cookie = None
    settings.bilibili_login_at = None
    return {"message": "已退出登录"}


# ─── 收藏夹端点 ────────────────────────────────────────────


def _get_bili_session() -> BiliSession:
    """获取已认证的 B站 API 会话，未登录时抛 401。"""
    cookie = settings.bilibili_cookie
    if not cookie:
        raise HTTPException(status_code=401, detail="请先登录B站")
    return BiliSession(cookie)


@router.get("/bilibili/favorites", response_model=FavoritesListResponse)
async def get_favorites():
    """获取当前用户创建的收藏夹列表。"""
    bili = _get_bili_session()
    try:
        nav_data = bili.get("/web-interface/nav", sign=False)
        uid = nav_data.get("mid", 0)
        if not uid:
            raise HTTPException(status_code=400, detail="无法获取用户 UID")

        data = bili.get(
            "/v3/fav/folder/created/list-all",
            params={"up_mid": uid},
            sign=True,
        )
        favs = data.get("list", [])
        return FavoritesListResponse(
            favorites=[
                FavoriteItem(
                    id=f["id"],
                    title=f.get("title", ""),
                    media_count=f.get("media_count", 0),
                )
                for f in favs
            ]
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"获取收藏夹失败: {e}")
    finally:
        bili.close()


@router.get("/bilibili/favorites/{fav_id}/preview", response_model=FavoritesPreviewResponse)
async def preview_favorites(fav_id: int):
    """预览收藏夹内容（首页）。"""
    bili = _get_bili_session()
    try:
        data = bili.get(
            "/v3/fav/resource/list",
            params={
                "media_id": fav_id,
                "pn": 1,
                "ps": 20,
                "platform": "web",
            },
            sign=True,
        )

        info = data.get("info", {}) if isinstance(data, dict) else {}
        fav_title = info.get("title", f"收藏夹 {fav_id}")
        total = info.get("media_count", 0)

        medias = data.get("medias") or data.get("media_list") or []

        return FavoritesPreviewResponse(
            fav_id=fav_id,
            fav_title=fav_title,
            videos=[
                FavoritePreviewItem(
                    bvid=m.get("bvid", ""),
                    title=m.get("title", ""),
                    author=(m.get("upper") or m.get("owner") or {}).get("name", ""),
                    duration=m.get("duration", 0),
                )
                for m in medias
            ],
            total=total,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"预览收藏夹失败: {e}")
    finally:
        bili.close()


@router.post("/bilibili/favorites/import", response_model=FavoritesImportResponse)
async def import_favorites(
    req: FavoritesImportRequest,
    db: AsyncSession = Depends(get_db),
):
    """导入 B站收藏夹：创建 Collection → 翻页爬取 → BV 去重 → 批量创建 Source → 触发 Pipeline。"""
    bili = _get_bili_session()

    try:
        nav_data = bili.get("/web-interface/nav", sign=False)
        uid = nav_data.get("mid", 0)
        if not uid:
            raise HTTPException(status_code=400, detail="无法获取用户 UID")

        # 获取收藏夹列表（用于标题）
        fav_list_data = bili.get(
            "/v3/fav/folder/created/list-all",
            params={"up_mid": uid},
            sign=True,
        )
        fav_map = {f["id"]: f for f in fav_list_data.get("list", [])}

        total_videos = 0
        new_count = 0
        skipped_count = 0
        collection_id = ""

        for fav_id in req.fav_ids:
            fav_info = fav_map.get(fav_id, {})
            fav_title = fav_info.get("title", f"收藏夹 {fav_id}")

            # 翻页爬取视频列表
            videos = _crawl_fav_resources(bili, fav_id)

            if not videos:
                continue

            # BV 号去重
            bvids = [v["bvid"] for v in videos if v.get("bvid")]
            existing_bvids: set[str] = set()
            if bvids:
                stmt = select(Source.bvid).where(
                    Source.bvid.in_(bvids),
                    Source.bvid.isnot(None),
                )
                result = await db.execute(stmt)
                existing_bvids = {row[0] for row in result}

            # 创建 Collection（使用第一个 fav_id 的收藏夹，或用户指定的名称）
            if not collection_id:
                col_name = req.collection_name or fav_title
                collection = Collection(
                    name=col_name,
                    platform="bilibili",
                )
                db.add(collection)
                await db.commit()
                await db.refresh(collection)
                collection_id = collection.id

            # 批量创建 Source
            for v in videos:
                total_videos += 1
                bvid = v.get("bvid", "")
                if bvid and bvid in existing_bvids:
                    skipped_count += 1
                    continue

                source = Source(
                    type=SourceType.VIDEO,
                    url=f"https://www.bilibili.com/video/{bvid}" if bvid else "",
                    title=v.get("title", "")[:512],
                    author=v.get("author", "")[:255],
                    platform="bilibili",
                    bvid=bvid or None,
                    collection_id=collection_id,
                    tags=json.dumps({"fav_id": fav_id, "fav_title": fav_title}, ensure_ascii=False),
                )
                db.add(source)
                new_count += 1

        await db.commit()

        # 触发 Pipeline：为每个新 Source 创建 FETCH job
        if new_count > 0:
            stmt = (
                select(Source)
                .where(
                    Source.collection_id == collection_id,
                    Source.status == "new",
                )
                .limit(new_count + 10)
            )
            result = await db.execute(stmt)
            new_sources = list(result.scalars().all())

            for src in new_sources:
                # 视频 Source 走 FETCH → EXTRACT_AUDIO → TRANSCRIBE → SUMMARIZE
                await create_job(db, src.id, JobType.FETCH)

            await db.commit()

        message = f"导入完成：共 {total_videos} 个视频，新增 {new_count}，跳过 {skipped_count}（已存在）"
        logger.info(message)

        return FavoritesImportResponse(
            collection_id=collection_id,
            total=total_videos,
            new=new_count,
            skipped=skipped_count,
            message=message,
        )

    except Exception as e:
        logger.exception("收藏夹导入失败")
        raise HTTPException(status_code=502, detail=f"导入失败: {e}")
    finally:
        bili.close()


def _crawl_fav_resources(bili: BiliSession, fav_id: int) -> list[dict]:
    """爬取收藏夹内所有视频（自动翻页）。"""
    result: list[dict] = []

    # 第一页
    try:
        data = bili.get(
            "/v3/fav/resource/list",
            params={"media_id": fav_id, "pn": 1, "ps": 20, "platform": "web"},
            sign=True,
        )
    except Exception:
        return []

    medias = data.get("medias") or data.get("media_list") or []
    if not medias:
        return []

    for m in medias:
        result.append({
            "bvid": m.get("bvid", ""),
            "title": m.get("title", ""),
            "author": (m.get("upper") or m.get("owner") or {}).get("name", ""),
            "duration": m.get("duration", 0),
        })

    # 翻页
    has_more = data.get("has_more", len(medias) >= 20)
    page = 2
    while has_more:
        time.sleep(0.5)
        try:
            data = bili.get(
                "/v3/fav/resource/list",
                params={"media_id": fav_id, "pn": page, "ps": 20, "platform": "web"},
                sign=True,
            )
        except Exception:
            break

        medias = data.get("medias") or data.get("media_list") or []
        if not medias:
            break

        for m in medias:
            result.append({
                "bvid": m.get("bvid", ""),
                "title": m.get("title", ""),
                "author": (m.get("upper") or m.get("owner") or {}).get("name", ""),
                "duration": m.get("duration", 0),
            })

        has_more = data.get("has_more", len(medias) >= 20)
        page += 1

    return result
