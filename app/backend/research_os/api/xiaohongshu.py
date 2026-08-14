"""小红书 API 路由 —— Cookie 管理。

提供手动配置、验证和清除小红书 Cookie 的 REST 端点。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.models.base import get_db
from research_os.services.xiaohongshu import (
    MainResponseClass,
    classify_main_response,
    get_governor,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["xiaohongshu"])

# 小红书 Cookie 必需字段
_REQUIRED_COOKIE_KEYS = ("a1", "web_session")
# 检查探针：首页无需 xsec_token（笔记 URL 必须带 token，裸 URL 会被 404 拦截）。
# 有效 cookie 会返回 200 且含 __INITIAL_STATE__；失效则跳转登录页。
_XHS_CHECK_URL = "https://www.xiaohongshu.com/"

# ─── Schemas ───────────────────────────────────────────────


class SetCookieRequest(BaseModel):
    cookie: str = Field(
        ...,
        min_length=1,
        max_length=32768,
        description='小红书 Cookie 字符串，支持 "key=value; key=value" 或 Chrome tab 分隔格式',
    )


class CookieResponse(BaseModel):
    message: str


class CookieCheckResponse(BaseModel):
    configured: bool
    valid: bool | None = None
    detail: str = ""


# ─── Cookie 格式转换 ──────────────────────────────────────


def _convert_chrome_tab_format(raw: str) -> str:
    """将 Chrome 开发者工具复制的 tab 分隔 Cookie 转为 key=value; 格式。

    Chrome 导出格式（一行一条 cookie）：
        key1\tvalue1\tdomain\tpath\texpiry\thttpOnly\tsecure\tsameSite\tpriority
        key2\tvalue2\tdomain\tpath\texpiry\thttpOnly\tsecure\tsameSite\tpriority
        或单行：key1=value1; key2=value2

    如果是 key=value 格式则原样返回。
    """
    raw = raw.strip()

    # 检查是否已经是 key=value; 格式（最快路径）
    if "=" in raw and not re.search(r"^[^\t=]+\t", raw):
        # 可能是 key=value; key=value 格式，也可能混入了换行
        parts = raw.replace("\n", ";").replace("\r", "").split(";")
        pairs = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if "=" in part:
                k, _, v = part.partition("=")
                pairs.append(f"{k.strip()}={v.strip()}")
        if pairs:
            return "; ".join(pairs)

    # Chrome tab 分隔格式（每条或多条）
    # 按行分割，每行: key\tvalue\t...
    lines = raw.splitlines()
    pairs = []
    seen_keys = set()
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if "\t" in line:
            fields = line.split("\t")
            key = fields[0].strip()
            value = fields[1].strip() if len(fields) > 1 else ""
            if key and value and key not in seen_keys:
                seen_keys.add(key)
                pairs.append(f"{key}={value}")
        elif "=" in line:
            # 单行 key=value 但中间有换行被 splitlines 拆开了
            k, _, v = line.partition("=")
            k = k.strip()
            v = v.strip()
            if k and v and k not in seen_keys:
                seen_keys.add(k)
                pairs.append(f"{k}={v}")

    if pairs:
        return "; ".join(pairs)

    return raw


# ─── 辅助函数 ──────────────────────────────────────────────


def _update_env(key: str, value: str) -> None:
    """将键值对写入 .env 文件（更新或追加）。

    注意：value 必须为单行字符串，不包含换行符。
    """
    # 确保 value 是单行（移除可能的残留换行和多余空格）
    value = value.strip().replace("\n", "").replace("\r", "")

    env_path_str: str = settings.model_config.get("env_file", ".env")  # type: ignore[arg-type]
    env_path = Path(env_path_str)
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


def _validate_cookie_format(cookie_str: str) -> bool:
    """验证 Cookie 字符串是否包含必需的字段。"""
    cookie_str = cookie_str.strip()
    if not cookie_str:
        return False
    for key in _REQUIRED_COOKIE_KEYS:
        if key not in cookie_str:
            logger.warning("XHS Cookie missing required key: %s", key)
            return False
    return True


def _parse_cookie_str(cookie_str: str) -> dict[str, str]:
    """将 Cookie 字符串解析为字典。

    支持 "key=value; key=value" 格式以及换行分隔格式。
    """
    cookies: dict[str, str] = {}

    # 先用换行分隔
    raw = cookie_str.replace("\r\n", "\n").replace("\r", "\n")
    parts = raw.replace("\n", ";").split(";")

    for part in parts:
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            key, _, value = part.partition("=")
            cookies[key.strip()] = value.strip()
    return cookies


# ─── 端点 ──────────────────────────────────────────────────


@router.post("/xhs/cookie", response_model=CookieResponse)
async def set_xhs_cookie(body: SetCookieRequest):
    """设置小红书 Cookie。

    验证格式后持久化到 .env 文件并更新运行时配置。
    支持粘贴 Chrome 开发者工具中的 tab 分隔格式。
    """
    cookie_str = body.cookie.strip()

    # 自动转换 Chrome tab 分隔格式为 key=value; 格式
    converted = _convert_chrome_tab_format(cookie_str)

    logger.info("Cookie conversion: %d chars -> %d chars", len(cookie_str), len(converted))

    if not _validate_cookie_format(converted):
        raise HTTPException(
            status_code=400,
            detail=f"Cookie 格式无效，需要包含以下字段: {', '.join(_REQUIRED_COOKIE_KEYS)}。"
                   f"请确保从 Chrome 开发者工具 → Application → Cookies → "
                   f"xiaohongshu.com 将全部 cookie 复制完整（需要同时包含 a1 和 web_session）",
        )

    # 写入 .env（单行格式）
    _update_env("RESEARCH_OS_XHS_COOKIE", converted)

    # 更新运行时配置
    settings.xhs_cookie = converted

    logger.info("XHS Cookie 已配置（%d 字符，%d 个键）", len(converted), len(_parse_cookie_str(converted)))
    return CookieResponse(message="小红书 Cookie 已保存")


@router.get("/xhs/cookie/check", response_model=CookieCheckResponse)
async def check_xhs_cookie(db: AsyncSession = Depends(get_db)):
    """检查小红书 Cookie 配置和有效性。

    请求经主站治理器（main_acquire）放行：串行 + 随机间隔 + 配额，并用
    curl_cffi 伪造浏览器指纹。命中风控 / 404 重定向一律提示"重新配置
    Cookie"（升级为告警而非静默判定），且不消耗任何爬取任务的重试机会。
    """
    cookie_str = settings.xhs_cookie

    if not cookie_str:
        return CookieCheckResponse(
            configured=False,
            valid=None,
            detail="未配置小红书 Cookie",
        )

    # 检查格式
    if not _validate_cookie_format(cookie_str):
        return CookieCheckResponse(
            configured=True,
            valid=False,
            detail="Cookie 格式不完整（缺少必需字段 a1 和/或 web_session）",
        )

    # 统计 cookie 数量
    cookies = _parse_cookie_str(cookie_str)
    cookie_count = len(cookies)

    # 经治理器放行（配额不足则本次不校验，也不计入任何 job 重试）
    governor = get_governor()
    permit = await governor.main_acquire(db)
    if permit.deferred:
        return CookieCheckResponse(
            configured=True,
            valid=None,
            detail="小红书请求配额已满，暂无法校验，请稍后再试",
        )

    status, html, final_url = await governor.fetch_main(_XHS_CHECK_URL, cookies)
    cls = classify_main_response(status, html, final_url)

    if cls == MainResponseClass.NETWORK_ERROR:
        return CookieCheckResponse(
            configured=True,
            valid=None,
            detail="检查超时/网络错误，小红书可能暂时不可达",
        )

    if cls == MainResponseClass.BLOCKED:
        logger.warning("XHS cookie check hit anti-bot signal")
        return CookieCheckResponse(
            configured=True,
            valid=False,
            detail="Cookie 失效或触发风控（403/验证页/风控重定向），请重新配置 Cookie",
        )

    if cls == MainResponseClass.NOT_FOUND:
        return CookieCheckResponse(
            configured=True,
            valid=False,
            detail="Cookie 无效或已过期（重定向到 404 页面），请重新配置 Cookie",
        )

    # OK：确认拿到登录态首页（__INITIAL_STATE__ 存在且未跳转登录页）
    has_initial_state = "__INITIAL_STATE__" in html
    has_title = re.search(r"<title>(?!小红书 - 你访问的页面不见了)", html)
    redirected_to_login = "login.xiaohongshu.com" in (final_url or "").lower()
    if redirected_to_login:
        return CookieCheckResponse(
            configured=True,
            valid=False,
            detail="Cookie 失效或已过期（重定向到登录页），请重新配置 Cookie",
        )
    if status == 200 and has_title and has_initial_state:
        detail = f"Cookie 有效（{cookie_count} 个键，首页含 __INITIAL_STATE__）"
        return CookieCheckResponse(
            configured=True,
            valid=True,
            detail=detail,
        )

    return CookieCheckResponse(
        configured=True,
        valid=False,
        detail=f"请求返回异常状态码 {status}（{cookie_count} 个键），请重新配置 Cookie",
    )


@router.delete("/xhs/cookie", response_model=CookieResponse)
async def clear_xhs_cookie():
    """清除小红书 Cookie。"""
    _update_env("RESEARCH_OS_XHS_COOKIE", "")
    settings.xhs_cookie = None

    logger.info("XHS Cookie 已清除")
    return CookieResponse(message="小红书 Cookie 已清除")
