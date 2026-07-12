"""实用工具 API 路由（打开文件夹等）。"""

import platform
import subprocess
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/utils", tags=["utils"])


class OpenFolderRequest(BaseModel):
    path: str


@router.post("/open-folder")
async def open_folder(body: OpenFolderRequest):
    """在系统文件管理器中打开指定路径。"""
    target = Path(body.path).expanduser().resolve()

    if not target.exists():
        # 如果精确路径不存在，尝试找最近的父目录
        parent = target
        while parent != parent.parent:
            if parent.exists():
                target = parent
                break
            parent = parent.parent
        else:
            raise HTTPException(
                status_code=422,
                detail=f"路径不存在: {body.path}",
            )

    target_str = str(target)

    try:
        system = platform.system()
        if system == "Windows":
            subprocess.Popen(["explorer", target_str])
        elif system == "Darwin":
            subprocess.Popen(["open", target_str])
        else:
            subprocess.Popen(["xdg-open", target_str])
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"无法打开文件夹: {exc}",
        )

    return {"message": f"已打开 {target_str}"}
