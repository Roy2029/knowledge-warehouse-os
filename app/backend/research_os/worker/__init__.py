"""Worker 包 —— 导入 handler 子模块触发注册。"""

from research_os.worker.handlers import _registry, register, run_handler

# 触发 handler 注册
from research_os.worker import chunk_handler  # noqa: F401
from research_os.worker import embed_handler  # noqa: F401
from research_os.worker import extract_audio_handler  # noqa: F401
from research_os.worker import fetch_handler  # noqa: F401
from research_os.worker import ocr_handler  # noqa: F401
from research_os.worker import parse_handler  # noqa: F401
from research_os.worker import summarize_handler  # noqa: F401
from research_os.worker import subtitle_handler  # noqa: F401
from research_os.worker import transcribe_handler  # noqa: F401
from research_os.worker import xiaohongshu_handler  # noqa: F401

__all__ = ["_registry", "register", "run_handler"]
