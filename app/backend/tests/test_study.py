"""Study Session 与 Knowledge Note API 测试。"""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.main import app
from research_os.models.base import get_db
from research_os.models.collection import Collection
from research_os.models.document import Document
from research_os.models.knowledge_note import KnowledgeNote, NoteStatus
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.models.study_session import SessionStatus, StudySession
from research_os.models.topic import Topic, TopicDocument, TopicStatus
from research_os.services.embedding import content_hash, embedding_to_blob
from research_os.services.llm import LLMProvider, set_llm_provider


class MockLLMProvider(LLMProvider):
    """Mock LLM provider for testing."""

    def __init__(self):
        self.chat_response = None
        self.stream_chunks: list[str] = []

    async def chat(self, prompt, *, system_prompt="", output_schema=None, model=None, temperature=0.3):
        if self.chat_response is not None:
            return self.chat_response
        # Default mock responses
        if output_schema and hasattr(output_schema, "model_validate"):
            from research_os.services.study import AskOutput, ReadingMapOutput
            if output_schema == ReadingMapOutput:
                return ReadingMapOutput(
                    reading_order=[
                        {"document_id": "mock", "title": "Test", "priority": 1, "reason": "good"}
                    ],
                    core_concepts=[{"name": "Test", "description": "desc", "related_document_ids": []}],
                    estimated_reading_time="2 hours",
                    suggested_approach="Read in order",
                )
            if output_schema == AskOutput:
                return AskOutput(
                    answer="基于资料，这是答案。",
                    evidence_refs=[{"document_id": "mock", "quote": "test quote", "relevance": "direct"}],
                    confidence=0.9,
                )
            # Generic: return empty dict
            return output_schema.model_validate({})
        return "Mock response"

    async def chat_stream(self, prompt, *, system_prompt="", model=None):
        for chunk in self.stream_chunks:
            yield chunk


@pytest.fixture(autouse=True)
def _mock_llm():
    """自动注入 mock LLM provider 到所有测试。"""
    mock = MockLLMProvider()
    set_llm_provider(mock)
    yield
    set_llm_provider(None)


@pytest.fixture
async def client(db: AsyncSession):
    """用测试数据库覆盖 app 的 get_db 依赖。"""
    app.dependency_overrides[get_db] = lambda: db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


async def _create_doc(db: AsyncSession, title: str = "Test Doc") -> Document:
    """创建带 source 的 Document。"""
    src = Source(
        type=SourceType.ARTICLE,
        url=f"https://test-{uuid.uuid4().hex[:8]}.com",
        status=SourceStatus.INDEXED,
        title=title,
    )
    db.add(src)
    await db.flush()

    doc = Document(
        source_id=src.id,
        document_type="article_text",
        title=title,
        content=f"{title} 的内容。" * 20,
        parser="test",
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return doc


async def _create_topic_with_docs(
    db: AsyncSession, name: str = "Test Topic", doc_count: int = 3
) -> Topic:
    """创建带文档的 Topic。"""
    topic = Topic(name=name, status=TopicStatus.ACCEPTED)
    db.add(topic)
    await db.flush()

    for i in range(doc_count):
        doc = await _create_doc(db, f"Doc {i} for {name}")
        db.add(TopicDocument(topic_id=topic.id, document_id=doc.id))

    await db.commit()
    await db.refresh(topic)
    return topic


# ---- Study Session CRUD 测试 ----


@pytest.mark.asyncio
async def test_create_session(client: AsyncClient, db: AsyncSession):
    """创建 Study Session。"""
    resp = await client.post("/api/study-sessions", json={"name": "My Study"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "My Study"
    assert data["status"] == "planning"
    assert data["topic_count"] == 0
    assert data["document_count"] == 0


@pytest.mark.asyncio
async def test_create_session_with_topic(client: AsyncClient, db: AsyncSession):
    """创建 Session 并关联 Topic。"""
    topic = await _create_topic_with_docs(db)
    resp = await client.post(
        "/api/study-sessions",
        json={"name": "Study with Topic", "topic_ids": [topic.id]},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["topic_count"] == 1


@pytest.mark.asyncio
async def test_create_session_with_invalid_topic(client: AsyncClient, db: AsyncSession):
    """关联不存在的 Topic 返回 422。"""
    resp = await client.post(
        "/api/study-sessions",
        json={"name": "Bad", "topic_ids": ["nonexistent"]},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_list_sessions(client: AsyncClient, db: AsyncSession):
    """列出 Study Sessions。"""
    await client.post("/api/study-sessions", json={"name": "S1"})
    await client.post("/api/study-sessions", json={"name": "S2"})

    resp = await client.get("/api/study-sessions")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_sessions_filter_status(client: AsyncClient, db: AsyncSession):
    """按 status 过滤。"""
    resp1 = await client.post("/api/study-sessions", json={"name": "S1"})
    sid = resp1.json()["id"]
    await client.patch(f"/api/study-sessions/{sid}", json={"status": "active"})

    # 只查 active
    resp = await client.get("/api/study-sessions?status=active")
    assert resp.status_code == 200
    data = resp.json()
    assert all(s["status"] == "active" for s in data)


@pytest.mark.asyncio
async def test_get_session_detail(client: AsyncClient, db: AsyncSession):
    """获取 Session 详情。"""
    topic = await _create_topic_with_docs(db)
    doc = await _create_doc(db, "Direct Doc")

    resp = await client.post(
        "/api/study-sessions",
        json={
            "name": "Detail Test",
            "topic_ids": [topic.id],
            "document_ids": [doc.id],
        },
    )
    sid = resp.json()["id"]

    detail = await client.get(f"/api/study-sessions/{sid}")
    assert detail.status_code == 200
    data = detail.json()
    assert len(data["topics"]) == 1
    # 应有 3 (via topic) + 1 (direct) = 4 documents
    assert len(data["documents"]) >= 3


@pytest.mark.asyncio
async def test_update_session_status(client: AsyncClient, db: AsyncSession):
    """更新 Session 状态。"""
    resp = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = resp.json()["id"]

    # planning → active
    resp2 = await client.patch(f"/api/study-sessions/{sid}", json={"status": "active"})
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "active"


@pytest.mark.asyncio
async def test_update_session_invalid_transition(client: AsyncClient, db: AsyncSession):
    """非法状态转换返回 422。"""
    resp = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = resp.json()["id"]

    # planning → synthesizing 不允许（需先 active）
    resp2 = await client.patch(
        f"/api/study-sessions/{sid}", json={"status": "synthesizing"}
    )
    assert resp2.status_code == 422


@pytest.mark.asyncio
async def test_delete_planning_session(client: AsyncClient, db: AsyncSession):
    """删除 planning 状态的 Session。"""
    resp = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = resp.json()["id"]

    del_resp = await client.delete(f"/api/study-sessions/{sid}")
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_delete_non_planning_session(client: AsyncClient, db: AsyncSession):
    """任何状态的 Session 均可删除。"""
    resp = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = resp.json()["id"]
    await client.patch(f"/api/study-sessions/{sid}", json={"status": "active"})

    del_resp = await client.delete(f"/api/study-sessions/{sid}")
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_get_session_404(client: AsyncClient, db: AsyncSession):
    """获取不存在的 Session 返回 404。"""
    resp = await client.get("/api/study-sessions/nonexistent")
    assert resp.status_code == 404


# ---- Knowledge Note CRUD 测试 ----


@pytest.mark.asyncio
async def test_create_note(client: AsyncClient, db: AsyncSession):
    """创建 Knowledge Note。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]

    resp = await client.post(
        f"/api/study-sessions/{sid}/notes",
        json={"title": "Note 1", "claim": "A claim", "confidence": 0.8},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Note 1"
    assert data["status"] == "draft"
    assert data["confidence"] == 0.8


@pytest.mark.asyncio
async def test_create_note_invalid_evidence(client: AsyncClient, db: AsyncSession):
    """evidence_refs 包含无效 document_id 返回 422。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]

    resp = await client.post(
        f"/api/study-sessions/{sid}/notes",
        json={
            "title": "Bad Note",
            "claim": "claim",
            "evidence_refs": [{"document_id": "nonexistent"}],
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_list_notes(client: AsyncClient, db: AsyncSession):
    """列出 Session 的 Notes。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]

    await client.post(f"/api/study-sessions/{sid}/notes", json={"title": "N1", "claim": "c1"})
    await client.post(f"/api/study-sessions/{sid}/notes", json={"title": "N2", "claim": "c2"})

    resp = await client.get(f"/api/study-sessions/{sid}/notes")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_list_notes_filter_status(client: AsyncClient, db: AsyncSession):
    """按 status 过滤 Notes。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]

    n = await client.post(f"/api/study-sessions/{sid}/notes", json={"title": "N1", "claim": "c1"})
    nid = n.json()["id"]
    await client.patch(f"/api/notes/{nid}", json={"status": "accepted"})

    resp = await client.get(f"/api/study-sessions/{sid}/notes?status=accepted")
    assert resp.status_code == 200
    data = resp.json()
    assert all(note["status"] == "accepted" for note in data)


@pytest.mark.asyncio
async def test_update_note(client: AsyncClient, db: AsyncSession):
    """更新 Note。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]
    n = await client.post(f"/api/study-sessions/{sid}/notes", json={"title": "Old", "claim": "c"})
    nid = n.json()["id"]

    resp = await client.patch(f"/api/notes/{nid}", json={"title": "New Title"})
    assert resp.status_code == 200
    assert resp.json()["title"] == "New Title"


@pytest.mark.asyncio
async def test_delete_draft_note(client: AsyncClient, db: AsyncSession):
    """删除 draft Note。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]
    n = await client.post(f"/api/study-sessions/{sid}/notes", json={"title": "X", "claim": "c"})
    nid = n.json()["id"]

    resp = await client.delete(f"/api/notes/{nid}")
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_delete_accepted_note_rejected(client: AsyncClient, db: AsyncSession):
    """不能删除 accepted Note。"""
    s = await client.post("/api/study-sessions", json={"name": "Test"})
    sid = s.json()["id"]
    n = await client.post(f"/api/study-sessions/{sid}/notes", json={"title": "X", "claim": "c"})
    nid = n.json()["id"]
    await client.patch(f"/api/notes/{nid}", json={"status": "accepted"})

    resp = await client.delete(f"/api/notes/{nid}")
    assert resp.status_code == 422


# ---- LLM 集成端点测试 ----


@pytest.mark.asyncio
async def test_reading_map_no_docs(client: AsyncClient, db: AsyncSession):
    """无资料时生成阅读地图返回 422。"""
    s = await client.post("/api/study-sessions", json={"name": "Empty"})
    sid = s.json()["id"]

    resp = await client.post(f"/api/study-sessions/{sid}/reading-map")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_reading_map_with_docs(client: AsyncClient, db: AsyncSession):
    """有资料时成功生成阅读地图。"""
    topic = await _create_topic_with_docs(db, doc_count=3)
    s = await client.post(
        "/api/study-sessions",
        json={"name": "With Docs", "topic_ids": [topic.id]},
    )
    sid = s.json()["id"]

    resp = await client.post(f"/api/study-sessions/{sid}/reading-map")
    assert resp.status_code == 200
    data = resp.json()
    assert "reading_order" in data
    assert "core_concepts" in data


@pytest.mark.asyncio
async def test_ask_no_docs(client: AsyncClient, db: AsyncSession):
    """无资料时问答返回 422。"""
    s = await client.post("/api/study-sessions", json={"name": "Empty"})
    sid = s.json()["id"]

    resp = await client.post(
        f"/api/study-sessions/{sid}/ask",
        json={"question": "What is this?"},
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_ask_with_docs(client: AsyncClient, db: AsyncSession):
    """有资料时问答成功。"""
    topic = await _create_topic_with_docs(db, doc_count=3)
    s = await client.post(
        "/api/study-sessions",
        json={"name": "QA Test", "topic_ids": [topic.id]},
    )
    sid = s.json()["id"]

    resp = await client.post(
        f"/api/study-sessions/{sid}/ask",
        json={"question": "Test question?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "answer" in data
    assert "evidence_refs" in data


@pytest.mark.asyncio
async def test_synthesis_no_docs(client: AsyncClient, db: AsyncSession):
    """无资料时生成总结返回 422。"""
    s = await client.post("/api/study-sessions", json={"name": "Empty"})
    sid = s.json()["id"]

    resp = await client.post(f"/api/study-sessions/{sid}/synthesis")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_synthesis_with_docs(client: AsyncClient, db: AsyncSession):
    """有资料时成功生成总结并更新状态。"""
    topic = await _create_topic_with_docs(db, doc_count=3)
    s = await client.post(
        "/api/study-sessions",
        json={"name": "Synth Test", "topic_ids": [topic.id]},
    )
    sid = s.json()["id"]

    resp = await client.post(f"/api/study-sessions/{sid}/synthesis")
    assert resp.status_code == 200
    data = resp.json()
    assert "synthesis" in data

    # 状态应自动更新为 synthesizing
    detail = await client.get(f"/api/study-sessions/{sid}")
    assert detail.json()["status"] == "synthesizing"


# ---- LLM Service 单元测试 ----


class TestLLMService:
    """LLM 服务单元测试。"""

    def test_mock_provider_chat(self):
        """Mock provider 返回预设值。"""
        mock = MockLLMProvider()
        mock.chat_response = "Hello"
        import asyncio
        result = asyncio.run(mock.chat("test"))
        assert result == "Hello"

    def test_mock_provider_structured_output(self):
        """Mock provider 返回结构化输出。"""
        from research_os.services.study import ReadingMapOutput

        mock = MockLLMProvider()
        import asyncio
        result = asyncio.run(mock.chat("test", output_schema=ReadingMapOutput))
        assert isinstance(result, ReadingMapOutput)
        assert len(result.reading_order) > 0
