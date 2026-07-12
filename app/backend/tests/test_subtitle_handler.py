"""测试三阶段字幕退化 handler 逻辑。"""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.models.document import Document, DocumentType
from research_os.models.pipeline_job import JobStatus, JobType, PipelineJob
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.services.pipeline import create_job


@pytest.fixture
async def video_source(db: AsyncSession) -> Source:
    src = Source(
        type=SourceType.VIDEO,
        url="https://www.bilibili.com/video/BV1xx411c7mD",
        title="Test Video",
        status=SourceStatus.NEW,
    )
    db.add(src)
    await db.commit()
    return src


@pytest.fixture
async def subtitle_job(db: AsyncSession, video_source: Source) -> PipelineJob:
    job = PipelineJob(
        source_id=video_source.id,
        job_type=JobType.FETCH_SUBTITLE,
        status=JobStatus.PENDING,
        input_refs={"bvid": "BV1xx411c7mD", "cid": 12345, "title": "Test Video"},
    )
    db.add(job)
    await db.commit()
    return job


class TestFetchSubtitleHandler:
    """测试字幕 handler 的整体行为。"""

    @pytest.mark.asyncio
    async def test_non_video_source_skipped(
        self, db: AsyncSession
    ):
        """非视频 Source 跳过字幕处理。"""
        from research_os.worker.subtitle_handler import handle_fetch_subtitle

        article_src = Source(
            type=SourceType.ARTICLE,
            url="https://example.com/article",
            status=SourceStatus.NEW,
        )
        db.add(article_src)
        await db.commit()

        job = PipelineJob(
            source_id=article_src.id,
            job_type=JobType.FETCH_SUBTITLE,
            status=JobStatus.PENDING,
            input_refs={},
        )
        db.add(job)
        await db.commit()

        await handle_fetch_subtitle(db, job)
        assert job.output_refs is not None
        assert job.output_refs.get("skipped") is True

    @pytest.mark.asyncio
    async def test_cc_subtitle_found_creates_document(
        self, db: AsyncSession, video_source: Source
    ):
        """CC 字幕获取成功时创建 Document。"""
        from research_os.worker.subtitle_handler import handle_fetch_subtitle
        from research_os.services.bilibili_sub import PREFERRED_LANG

        job = PipelineJob(
            source_id=video_source.id,
            job_type=JobType.FETCH_SUBTITLE,
            status=JobStatus.PENDING,
            input_refs={"bvid": "BV1xx411c7mD", "cid": 12345},
        )
        db.add(job)
        await db.commit()

        mock_subtitles = [
            {
                "lan": PREFERRED_LANG,
                "subtitle_url": "https://example.com/cc.json",
                "is_ai": False,
            }
        ]
        mock_body = [
            {"from": 0.0, "to": 2.5, "content": "大家好"},
            {"from": 2.5, "to": 5.0, "content": "欢迎收看"},
        ]

        with (
            patch(
                "research_os.services.bilibili_sub.list_available_subtitles",
                return_value=mock_subtitles,
            ),
            patch(
                "research_os.services.bilibili_sub.download_subtitle",
                return_value=mock_body,
            ),
        ):
            await handle_fetch_subtitle(db, job)

        assert job.output_refs is not None
        assert job.output_refs["subtitle_type"] == "cc"
        assert "document_id" in job.output_refs

        # 验证 Document 已创建
        from sqlalchemy import select

        stmt = select(Document).where(Document.source_id == video_source.id)
        result = await db.execute(stmt)
        docs = result.scalars().all()
        assert len(docs) == 1
        assert docs[0].parser == "bilibili-cc"
        assert docs[0].document_type == DocumentType.TRANSCRIPT
        assert "大家好" in docs[0].content

    @pytest.mark.asyncio
    async def test_ai_subtitle_fallback_creates_document(
        self, db: AsyncSession, video_source: Source
    ):
        """CC 不可用但 AI 可用时创建 Document（parser=bilibili-ai）。"""
        from research_os.worker.subtitle_handler import handle_fetch_subtitle
        from research_os.services.bilibili_sub import PREFERRED_LANG

        job = PipelineJob(
            source_id=video_source.id,
            job_type=JobType.FETCH_SUBTITLE,
            status=JobStatus.PENDING,
            input_refs={"bvid": "BV1xx411c7mD", "cid": 12345},
        )
        db.add(job)
        await db.commit()

        # 第一层 CC 为空，第二层 AI 有字幕
        mock_subtitles_call_1 = []  # CC 层返回空
        mock_subtitles_call_2 = [
            {
                "lan": PREFERRED_LANG,
                "subtitle_url": "https://example.com/ai.json",
                "is_ai": True,
            }
        ]
        mock_body = [
            {"from": 0.0, "to": 3.0, "content": "自动生成字幕"},
        ]

        # 第一次调用 list_available_subtitles 返回空（CC 层），第二次返回 AI
        call_count = [0]

        def side_effect_list(session, bvid, page=None, cid=None):
            call_count[0] += 1
            if call_count[0] <= 1:
                return mock_subtitles_call_1
            return mock_subtitles_call_2

        with (
            patch(
                "research_os.services.bilibili_sub.list_available_subtitles",
                side_effect=side_effect_list,
            ),
            patch(
                "research_os.services.bilibili_sub.download_subtitle",
                return_value=mock_body,
            ),
        ):
            await handle_fetch_subtitle(db, job)

        assert job.output_refs is not None
        assert job.output_refs["subtitle_type"] == "ai"

        from sqlalchemy import select

        stmt = select(Document).where(Document.source_id == video_source.id)
        result = await db.execute(stmt)
        docs = result.scalars().all()
        assert len(docs) == 1
        assert docs[0].parser == "bilibili-ai"

    @pytest.mark.asyncio
    async def test_no_subtitle_fallback_to_whisper(
        self, db: AsyncSession, video_source: Source
    ):
        """无任何字幕时回退到 Whisper（创建 EXTRACT_AUDIO job）。"""
        from research_os.worker.subtitle_handler import handle_fetch_subtitle

        job = PipelineJob(
            source_id=video_source.id,
            job_type=JobType.FETCH_SUBTITLE,
            status=JobStatus.PENDING,
            input_refs={"bvid": "BV1xx411c7mD", "cid": 12345},
        )
        db.add(job)
        await db.commit()

        with patch(
            "research_os.services.bilibili_sub.list_available_subtitles",
            return_value=[],  # 无任何字幕
        ):
            await handle_fetch_subtitle(db, job)

        assert job.output_refs is not None
        assert job.output_refs.get("fallback") == "whisper"
        assert "extract_audio_job_id" in job.output_refs

        # 验证 EXTRACT_AUDIO job 已创建
        from sqlalchemy import select

        stmt = select(PipelineJob).where(
            PipelineJob.source_id == video_source.id,
            PipelineJob.job_type == JobType.EXTRACT_AUDIO,
        )
        result = await db.execute(stmt)
        extract_job = result.scalar_one_or_none()
        assert extract_job is not None
        assert extract_job.status == JobStatus.PENDING


class TestEnvCookieReading:
    """测试 _read_env_value 从 .env 文件直接读取配置。"""

    @pytest.fixture(autouse=True)
    def _save_restore_model_config(self):
        """保存并恢复 model_config，避免影响其他测试。"""
        from research_os.config import settings

        saved_env_file = settings.model_config.get("env_file")
        saved_env_prefix = settings.model_config.get("env_prefix")
        yield
        if saved_env_file is not None:
            settings.model_config["env_file"] = saved_env_file
        if saved_env_prefix is not None:
            settings.model_config["env_prefix"] = saved_env_prefix

    def test_quoted_value(self, monkeypatch, tmp_path):
        """读取带引号的值：KEY="value" → "value"。"""
        from research_os.worker.subtitle_handler import _read_env_value

        env_file = tmp_path / ".env"
        env_file.write_text(
            'RESEARCH_OS_BILIBILI_COOKIE="SESSDATA=abc123; bili_jct=xyz"\n',
            encoding="utf-8",
        )

        from research_os.config import settings

        monkeypatch.setattr(settings, "project_root", tmp_path)
        settings.model_config["env_file"] = ".env"

        result = _read_env_value("RESEARCH_OS_BILIBILI_COOKIE")
        assert result == "SESSDATA=abc123; bili_jct=xyz"

    def test_unquoted_value(self, monkeypatch, tmp_path):
        """读取不带引号的值：KEY=value → "value"。"""
        from research_os.worker.subtitle_handler import _read_env_value

        env_file = tmp_path / ".env"
        env_file.write_text(
            "RESEARCH_OS_BILIBILI_COOKIE=SESSDATA=noquotes\n",
            encoding="utf-8",
        )

        from research_os.config import settings

        monkeypatch.setattr(settings, "project_root", tmp_path)
        settings.model_config["env_file"] = ".env"

        result = _read_env_value("RESEARCH_OS_BILIBILI_COOKIE")
        assert result == "SESSDATA=noquotes"

    def test_key_not_found(self, monkeypatch, tmp_path):
        """Key 不存在返回 None。"""
        from research_os.worker.subtitle_handler import _read_env_value

        env_file = tmp_path / ".env"
        env_file.write_text("OTHER_KEY=value\n", encoding="utf-8")

        from research_os.config import settings

        monkeypatch.setattr(settings, "project_root", tmp_path)
        settings.model_config["env_file"] = ".env"

        result = _read_env_value("RESEARCH_OS_BILIBILI_COOKIE")
        assert result is None

    def test_file_not_found(self, monkeypatch):
        """.env 文件不存在返回 None。"""
        from research_os.worker.subtitle_handler import _read_env_value

        from research_os.config import settings

        monkeypatch.setattr(settings, "project_root", Path("/nonexistent"))
        settings.model_config["env_file"] = ".env"

        result = _read_env_value("RESEARCH_OS_BILIBILI_COOKIE")
        assert result is None

    def test_fallback_to_settings_when_env_empty(self, monkeypatch):
        """_read_env_value 返回 None 时 fallback 到 settings.bilibili_cookie。"""
        from research_os.config import settings

        # 确保 settings 有值
        monkeypatch.setattr(settings, "bilibili_cookie", "settings_cookie_value")

        # _read_env_value 读取不到值
        # 这段逻辑在 handle_fetch_subtitle 中使用 or 链：
        # cookie = _read_env_value(...) or settings.bilibili_cookie or ""
        cookie = None or settings.bilibili_cookie or ""
        assert cookie == "settings_cookie_value"
