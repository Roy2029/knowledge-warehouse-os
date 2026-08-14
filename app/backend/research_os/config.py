"""应用配置管理，支持环境变量和 .env 文件。"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（基于本文件位置算出的绝对路径）
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
# .env 文件绝对路径 —— 确保 Settings 和 _update_env() 读写同一文件
_ENV_FILE = str(_PROJECT_ROOT / ".env")


class Settings(BaseSettings):
    """Research OS 全局配置。"""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        env_prefix="RESEARCH_OS_",
        extra="ignore",
    )

    # 项目根目录
    project_root: Path = _PROJECT_ROOT

    # 数据目录（绝对路径）
    data_dir: Path = Path(__file__).parent.parent.parent.parent / "data"

    # SQLite 数据库路径（使用绝对路径避免工作目录问题）
    @property
    def database_url(self) -> str:
        db_path = self.data_dir / "research_os.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite+aiosqlite:///{db_path.as_posix()}"

    # 同步数据库 URL（Alembic 使用）
    @property
    def sync_database_url(self) -> str:
        db_path = self.data_dir / "research_os.db"
        return f"sqlite:///{db_path.as_posix()}"

    # 文件存储
    @property
    def assets_dir(self) -> Path:
        return self.data_dir / "assets"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "documents"

    # Worker 配置
    worker_poll_interval: float = 1.0  # 轮询间隔（秒）
    worker_lock_timeout: int = 5 * 60  # 锁超时（秒），默认 5 分钟
    job_max_attempts: int = 3  # Job 最大重试次数
    job_retry_delay: int = 60  # 重试延迟（秒）

    # Web
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # LLM
    llm_provider: str = "openai"
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o"

    # Embedding
    embedding_provider: str = "local"  # "local" | "openai"
    embedding_api_key: str | None = None
    embedding_base_url: str | None = None
    embedding_model: str = "bge-small-zh"
    embedding_local_model_path: str = "./bge-small-zh"  # local provider 的模型路径
    embedding_device: str | None = None  # None=auto, "cpu", "cuda", "cuda:0"

    # Obsidian
    obsidian_vault_dir: Path = Path("data/obsidian_vault")

    # Crawler (爬取策略)
    cookies: str | None = None  # JSON 格式: {"zhihu.com": "cookie_string", ...}
    bilibili_cookie: str | None = None  # B站登录 Cookie，扫码后自动写入 .env（RESEARCH_OS_BILIBILI_COOKIE）
    bilibili_login_at: str | None = None  # 登录时间戳，用于估算有效期
    xhs_cookie: str | None = None  # 小红书 Cookie，手动配置后写入 .env（RESEARCH_OS_XHS_COOKIE）

    # Whisper (语音转写)
    whisper_model_dir: str | None = None  # 本地模型目录路径，如 D:/models/whisper-small-ct2
    whisper_model_size: str = "small"  # tiny/base/small/medium/large-v3
    whisper_device: str = "cuda"  # "cuda" | "cpu"
    whisper_compute_type: str = "int8_float16"  # int8_float16 / float16 / int8
    # GPU 资源调度
    gpu_parallel_limit: int = 1  # GPU 任务最大并行数

    # Export
    export_dir: Path = Path("~/Research OS Exports")

    # Video Summarization
    video_summarize_enabled: bool = True  # 是否启用 LLM 总结
    video_summarize_prompt_style: str = "detailed"  # 提示词风格: detailed / concise / bullet
    video_summarize_api_key: str | None = None  # 独立 API Key，为空则用全局 llm_api_key
    video_summarize_base_url: str | None = None  # 独立 Base URL，为空则用全局 llm_base_url
    video_summarize_model: str = ""  # 为空则使用默认 LLM model
    video_summarize_max_tokens_per_chunk: int = 128000
    video_summarize_merge_max_chunks: int = 3  # 每次合并最多 3 个片段

    # Chunking
    chunk_size: int = 500
    chunk_overlap: int = 100

    # ── 小红书反反爬访问治理 ──
    xhs_main_interval_range: tuple[float, float] = (3.0, 7.0)  # 主站请求常规间隔（秒）
    xhs_main_long_pause_range: tuple[float, float] = (10.0, 20.0)  # 偶发长 pause 间隔（秒）
    xhs_long_pause_probability: float = 0.15  # 长 pause 出现概率
    xhs_cdn_concurrency: int = 4  # CDN 图片并发上限
    xhs_cdn_image_interval_range: tuple[float, float] = (0.1, 0.3)  # 图片间间隔（秒）
    xhs_daily_quota: int = 400  # 每日主站请求上限
    xhs_hourly_quota: int = 150  # 每小时主站请求上限
    xhs_block_cooldown_hours: int = 4  # 命中风控后暂停批次的冷却时长（小时）


settings = Settings()
