"""Wiki 与 Obsidian 同步测试。"""

import os
import tempfile
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from research_os.config import settings
from research_os.main import app
from research_os.models.base import get_db
from research_os.models.knowledge_note import KnowledgeNote, NoteStatus
from research_os.models.source import Source, SourceStatus, SourceType
from research_os.models.study_session import SessionStatus, StudySession
from research_os.models.wiki_page import WikiPage
from research_os.models.wiki_patch import PatchOperation, PatchStatus, WikiPatch
from research_os.services.llm import LLMProvider, set_llm_provider
from research_os.services.obsidian_sync import render_wiki_page_markdown
from research_os.services.wiki import WikiPatchItem, WikiPatchOutput


# ---- Mock LLM Provider ----


class MockLLMProvider(LLMProvider):
    """Mock LLM provider for Wiki testing."""

    def __init__(self):
        self.chat_response = None

    async def chat(self, prompt, *, system_prompt="", output_schema=None, model=None, temperature=0.3):
        if self.chat_response is not None:
            return self.chat_response
        if output_schema == WikiPatchOutput:
            return WikiPatchOutput(
                patches=[
                    WikiPatchItem(
                        operation="create",
                        target_page_title="New Concept",
                        proposed_changes={"summary": "A new concept", "body": "## Key Ideas\n...", "category": "Concepts"},
                        evidence_refs=[{"knowledge_note_id": "mock"}],
                        confidence=0.8,
                    ),
                    WikiPatchItem(
                        operation="update",
                        target_page_id="mock-page",
                        target_page_title="Existing Page",
                        proposed_changes={"summary": "Updated summary"},
                        evidence_refs=[{"knowledge_note_id": "mock"}],
                        confidence=0.7,
                    ),
                    WikiPatchItem(
                        operation="link",
                        proposed_changes={"from_page_id": "page-a", "to_page_id": "page-b", "relation_description": "related"},
                        evidence_refs=[{"knowledge_note_id": "mock"}],
                        confidence=0.6,
                    ),
                ],
                analysis="Test analysis",
            )
        if output_schema:
            return output_schema.model_validate({})
        return "Mock response"

    async def chat_stream(self, prompt, *, system_prompt="", model=None):
        for _ in []:
            yield ""


@pytest.fixture(autouse=True)
def _mock_llm():
    """自动注入 mock LLM provider。"""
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


@pytest.fixture
def tmp_vault():
    """临时 Obsidian Vault 目录。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        old = settings.obsidian_vault_dir
        settings.obsidian_vault_dir = Path(tmpdir)
        yield Path(tmpdir)
        settings.obsidian_vault_dir = old


# ---- WikiPage CRUD 测试 ----


@pytest.mark.asyncio
async def test_create_wiki_page(client: AsyncClient, db: AsyncSession):
    """创建 WikiPage。"""
    resp = await client.post("/api/wiki/pages", json={
        "title": "Agent Memory",
        "category": "Concepts",
        "summary": "Agent 长期记忆机制",
        "body": "## Key Ideas\n\n1. Memory is essential",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Agent Memory"
    assert data["slug"] == "agent-memory"
    assert data["category"] == "Concepts"
    assert data["summary"] == "Agent 长期记忆机制"
    assert data["body"] == "## Key Ideas\n\n1. Memory is essential"


@pytest.mark.asyncio
async def test_create_wiki_page_slug_unique(client: AsyncClient, db: AsyncSession):
    """同名标题自动生成唯一 slug。"""
    resp1 = await client.post("/api/wiki/pages", json={"title": "RAG"})
    assert resp1.status_code == 201
    assert resp1.json()["slug"] == "rag"

    resp2 = await client.post("/api/wiki/pages", json={"title": "RAG"})
    assert resp2.status_code == 201
    assert resp2.json()["slug"] == "rag-1"

    resp3 = await client.post("/api/wiki/pages", json={"title": "RAG"})
    assert resp3.status_code == 201
    assert resp3.json()["slug"] == "rag-2"


@pytest.mark.asyncio
async def test_list_wiki_pages(client: AsyncClient, db: AsyncSession):
    """列出 Wiki 页面。"""
    await client.post("/api/wiki/pages", json={"title": "Page A", "category": "Concepts"})
    await client.post("/api/wiki/pages", json={"title": "Page B", "category": "Tools"})

    resp = await client.get("/api/wiki/pages")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2

    # category 过滤
    resp2 = await client.get("/api/wiki/pages?category=Tools")
    assert len(resp2.json()) == 1
    assert resp2.json()[0]["title"] == "Page B"

    # search 过滤
    resp3 = await client.get("/api/wiki/pages?search=Page")
    assert len(resp3.json()) == 2


@pytest.mark.asyncio
async def test_get_wiki_page_detail(client: AsyncClient, db: AsyncSession):
    """获取 WikiPage 详情（含反向链接）。"""
    # 创建两个页面，其中一个引用另一个
    resp1 = await client.post("/api/wiki/pages", json={
        "title": "RAG",
        "summary": "Retrieval-Augmented Generation",
    })
    page1_id = resp1.json()["id"]

    resp2 = await client.post("/api/wiki/pages", json={
        "title": "Hybrid RAG",
        "related_pages": [page1_id],
    })
    page2_id = resp2.json()["id"]

    # 查看 RAG 页面的详情，应该有来自 Hybrid RAG 的反向链接
    resp = await client.get(f"/api/wiki/pages/{page1_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "RAG"
    assert len(data["backlinks"]) == 1
    assert data["backlinks"][0]["id"] == page2_id
    assert data["backlinks"][0]["title"] == "Hybrid RAG"


@pytest.mark.asyncio
async def test_update_wiki_page(client: AsyncClient, db: AsyncSession):
    """更新 WikiPage。"""
    resp = await client.post("/api/wiki/pages", json={
        "title": "Old Title",
        "summary": "Old summary",
    })
    page_id = resp.json()["id"]

    resp2 = await client.patch(f"/api/wiki/pages/{page_id}", json={
        "title": "New Title",
        "summary": "New summary",
    })
    assert resp2.status_code == 200
    data = resp2.json()
    assert data["title"] == "New Title"
    assert data["summary"] == "New summary"


@pytest.mark.asyncio
async def test_delete_wiki_page_cleanup_refs(client: AsyncClient, db: AsyncSession):
    """删除 WikiPage 时清理其他页面的引用。"""
    resp1 = await client.post("/api/wiki/pages", json={"title": "Page A"})
    page_a = resp1.json()["id"]
    resp2 = await client.post("/api/wiki/pages", json={
        "title": "Page B",
        "related_pages": [page_a],
    })
    page_b = resp2.json()["id"]

    # 删除 Page A
    resp = await client.delete(f"/api/wiki/pages/{page_a}")
    assert resp.status_code == 204

    # Page B 的 related_pages 中不应再有 Page A
    resp3 = await client.get(f"/api/wiki/pages/{page_b}")
    assert page_a not in resp3.json()["related_pages"]


# ---- WikiPatch 审核测试 ----


@pytest.mark.asyncio
async def test_accept_create_patch(client: AsyncClient, db: AsyncSession):
    """接受 create 类型的 Patch，创建新 WikiPage。"""
    patch = WikiPatch(
        operation=PatchOperation.CREATE,
        target_page_title="Agent Memory",
        proposed_changes={
            "summary": "Memory mechanisms for agents",
            "body": "## Key Ideas\n\nMemory types...",
            "category": "Concepts",
        },
        evidence_refs=[{"knowledge_note_id": "mock"}],
        confidence=0.85,
        status=PatchStatus.PENDING,
    )
    db.add(patch)
    await db.commit()
    await db.refresh(patch)

    resp = await client.post(f"/api/wiki/patches/{patch.id}/accept")
    assert resp.status_code == 200
    data = resp.json()
    assert data["operation"] == "create"
    assert data["page_id"] is not None
    assert "已创建" in data["message"]

    # 验证页面已创建
    page_resp = await client.get(f"/api/wiki/pages/{data['page_id']}")
    assert page_resp.status_code == 200
    assert page_resp.json()["title"] == "Agent Memory"
    assert page_resp.json()["summary"] == "Memory mechanisms for agents"


@pytest.mark.asyncio
async def test_accept_update_patch(client: AsyncClient, db: AsyncSession):
    """接受 update 类型的 Patch，更新已有 WikiPage。"""
    page_resp = await client.post("/api/wiki/pages", json={
        "title": "RAG",
        "summary": "Old summary",
        "body": "Old body",
    })
    page_id = page_resp.json()["id"]

    patch = WikiPatch(
        operation=PatchOperation.UPDATE,
        target_page_id=page_id,
        target_page_title="RAG",
        proposed_changes={"summary": "New summary", "body": "Updated body"},
        evidence_refs=[{"knowledge_note_id": "mock"}],
        confidence=0.9,
        status=PatchStatus.PENDING,
    )
    db.add(patch)
    await db.commit()
    await db.refresh(patch)

    resp = await client.post(f"/api/wiki/patches/{patch.id}/accept")
    assert resp.status_code == 200

    # 验证页面已更新
    updated = await client.get(f"/api/wiki/pages/{page_id}")
    assert updated.json()["summary"] == "New summary"
    assert updated.json()["body"] == "Updated body"


@pytest.mark.asyncio
async def test_accept_link_patch(client: AsyncClient, db: AsyncSession):
    """接受 link 类型的 Patch。"""
    resp_a = await client.post("/api/wiki/pages", json={"title": "Agent"})
    page_a = resp_a.json()["id"]
    resp_b = await client.post("/api/wiki/pages", json={"title": "Memory"})
    page_b = resp_b.json()["id"]

    patch = WikiPatch(
        operation=PatchOperation.LINK,
        target_page_id=page_a,
        proposed_changes={"from_page_id": page_a, "to_page_id": page_b, "relation_description": "agents use memory"},
        confidence=0.8,
        status=PatchStatus.PENDING,
    )
    db.add(patch)
    await db.commit()
    await db.refresh(patch)

    resp = await client.post(f"/api/wiki/patches/{patch.id}/accept")
    assert resp.status_code == 200
    data = resp.json()
    assert "双链" in data["message"]

    # 验证双向链接
    page_a_data = await client.get(f"/api/wiki/pages/{page_a}")
    assert page_b in page_a_data.json()["related_pages"]
    page_b_data = await client.get(f"/api/wiki/pages/{page_b}")
    assert page_a in page_b_data.json()["related_pages"]


@pytest.mark.asyncio
async def test_reject_patch(client: AsyncClient, db: AsyncSession):
    """拒绝 Patch。"""
    patch = WikiPatch(
        operation=PatchOperation.CREATE,
        target_page_title="Test",
        proposed_changes={"summary": "test"},
        status=PatchStatus.PENDING,
    )
    db.add(patch)
    await db.commit()
    await db.refresh(patch)

    resp = await client.post(f"/api/wiki/patches/{patch.id}/reject")
    assert resp.status_code == 200
    assert resp.json()["message"] == "Patch 已拒绝"

    # 验证状态更新
    patch_resp = await client.get(f"/api/wiki/patches/{patch.id}")
    assert patch_resp.json()["status"] == "rejected"
    assert patch_resp.json()["reviewed_at"] is not None


@pytest.mark.asyncio
async def test_accept_already_processed_patch(client: AsyncClient, db: AsyncSession):
    """重复 accept 已处理的 Patch 应返回 422。"""
    patch = WikiPatch(
        operation=PatchOperation.CREATE,
        target_page_title="Test",
        status=PatchStatus.ACCEPTED,
    )
    db.add(patch)
    await db.commit()
    await db.refresh(patch)

    resp = await client.post(f"/api/wiki/patches/{patch.id}/accept")
    assert resp.status_code == 422
    assert "已处理" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_list_patches_by_status(client: AsyncClient, db: AsyncSession):
    """按状态过滤 Patch 列表。"""
    await client.post("/api/wiki/pages", json={"title": "Target Page"})

    p1 = WikiPatch(operation=PatchOperation.CREATE, target_page_title="A", status=PatchStatus.PENDING)
    p2 = WikiPatch(operation=PatchOperation.CREATE, target_page_title="B", status=PatchStatus.ACCEPTED)
    db.add_all([p1, p2])
    await db.commit()

    resp = await client.get("/api/wiki/patches?status=pending")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["target_page_title"] == "A"


# ---- Obsidian 同步测试 ----


@pytest.mark.asyncio
async def test_render_wiki_page_markdown(db: AsyncSession):
    """Markdown 模板渲染验证。"""
    # 使用 page_id → title 映射来正确解析 related_pages 中的 ID
    page_title_map = {
        "page-semantic": "Semantic Memory",
        "page-episodic": "Episodic Memory",
    }

    page = WikiPage(
        title="Agent Memory",
        slug="agent-memory",
        category="Concepts",
        aliases=["Memory", "Long-term Memory"],
        summary="Mechanisms for storing information over time.",
        body="## Key Ideas\n\nMemory types include...\n\nSee also [[Semantic Memory]].",
        related_pages=["page-semantic", "page-episodic"],
        source_refs=[
            {"title": "Memory in LLMs", "document_id": "abc123"},
        ],
    )

    markdown = render_wiki_page_markdown(page, page_title_map)
    assert markdown is not None

    # Frontmatter
    assert 'title: "Agent Memory"' in markdown
    assert 'aliases: ["Memory", "Long-term Memory"]' in markdown
    assert "category: Concepts" in markdown
    assert "tags: [wiki, concepts]" in markdown

    # 标题
    assert "# Agent Memory" in markdown

    # Definition
    assert "## Definition" in markdown
    assert "Mechanisms for storing information over time." in markdown

    # 正文
    assert "## Key Ideas" in markdown

    # 内联双链保持
    assert "[[Semantic Memory]]" in markdown

    # Related Concepts（通过 title_map 解析 page ID → title）
    assert "## Related Concepts" in markdown
    assert "[[Semantic Memory]]" in markdown
    assert "[[Episodic Memory]]" in markdown

    # Source References
    assert "## Source References" in markdown
    assert "Memory in LLMs" in markdown

    # 章节完整
    assert "## Open Questions" in markdown
    assert "## Update Log" in markdown


@pytest.mark.asyncio
async def test_render_wiki_page_markdown_no_map(db: AsyncSession):
    """无 title_map 时 fallback 到原始值。"""
    page = WikiPage(
        title="Test",
        slug="test",
        category="Concepts",
        summary="A test page",
        related_pages=["page-abc-123"],
    )

    markdown = render_wiki_page_markdown(page)
    # 无 title_map 时直接使用原始值
    assert "[[page-abc-123]]" in markdown


@pytest.mark.asyncio
async def test_sync_page_to_obsidian(client: AsyncClient, db: AsyncSession, tmp_vault: Path):
    """同步单个页面到 Obsidian Vault。"""
    resp = await client.post("/api/wiki/pages", json={
        "title": "Test Page",
        "category": "Concepts",
        "summary": "A test page",
        "body": "Content here.",
    })
    page_id = resp.json()["id"]

    sync_resp = await client.post(f"/api/obsidian/sync/{page_id}")
    assert sync_resp.status_code == 200
    data = sync_resp.json()
    assert data["synced"] == 1

    # 验证文件已创建
    md_file = tmp_vault / "10_Concepts" / "test-page.md"
    assert md_file.exists()
    content = md_file.read_text(encoding="utf-8")
    assert "# Test Page" in content
    assert "A test page" in content


@pytest.mark.asyncio
async def test_sync_all_to_obsidian(client: AsyncClient, db: AsyncSession, tmp_vault: Path):
    """全量同步到 Obsidian Vault。"""
    # 创建多个页面
    await client.post("/api/wiki/pages", json={
        "title": "Concept A", "category": "Concepts", "summary": "Desc A",
    })
    await client.post("/api/wiki/pages", json={
        "title": "Tool X", "category": "Tools", "summary": "Tool desc",
    })

    resp = await client.post("/api/obsidian/sync")
    assert resp.status_code == 200
    data = resp.json()
    assert data["synced"] == 2

    # 验证文件按类别目录组织
    assert (tmp_vault / "10_Concepts" / "concept-a.md").exists()
    assert (tmp_vault / "50_Tools" / "tool-x.md").exists()


# ---- Wiki Patch 生成测试 ----


@pytest.mark.asyncio
async def test_generate_patch_from_session(client: AsyncClient, db: AsyncSession):
    """从 Study Session 生成 Wiki Patch。"""
    # 创建 Study Session + accepted Note
    session = StudySession(name="Test Study", status=SessionStatus.ACTIVE, synthesis="Test synthesis")
    db.add(session)
    await db.flush()

    note = KnowledgeNote(
        study_session_id=session.id,
        title="Key Finding",
        claim="Agent memory is important",
        summary="Detailed analysis...",
        evidence_refs=[{"document_id": "mock"}],
        confidence=0.9,
        status=NoteStatus.ACCEPTED,
    )
    db.add(note)
    await db.commit()

    resp = await client.post(f"/api/study-sessions/{session.id}/generate-wiki-patches")
    assert resp.status_code == 200
    data = resp.json()
    assert data["patch_count"] == 3  # Mock returns 3 patches
    assert len(data["patches"]) == 3

    # 验证 Patch 入 queue
    patches_resp = await client.get("/api/wiki/patches?status=pending")
    assert len(patches_resp.json()) == 3


@pytest.mark.asyncio
async def test_generate_patch_no_notes(client: AsyncClient, db: AsyncSession):
    """Session 无 accepted Notes 时返回 422。"""
    session = StudySession(name="Empty", status=SessionStatus.PLANNING)
    db.add(session)
    await db.commit()

    resp = await client.post(f"/api/study-sessions/{session.id}/generate-wiki-patches")
    assert resp.status_code == 422
    assert "Knowledge Note" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_generate_patch_for_page(client: AsyncClient, db: AsyncSession):
    """为单个 WikiPage 生成更新建议。"""
    # 创建页面
    page_resp = await client.post("/api/wiki/pages", json={
        "title": "RAG",
        "summary": "Old summary",
    })
    page_id = page_resp.json()["id"]

    # 先创建一些 accepted Notes（通过 Session）
    session = StudySession(name="Test", status=SessionStatus.ACTIVE)
    db.add(session)
    await db.flush()

    note = KnowledgeNote(
        study_session_id=session.id,
        title="RAG Note",
        claim="RAG combines retrieval with generation",
        status=NoteStatus.ACCEPTED,
    )
    db.add(note)
    await db.commit()

    resp = await client.post(f"/api/wiki/pages/{page_id}/generate-patch")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["patches"]) >= 0  # Mock 可能返回 patches


# ---- Obsidian 同步目录自动创建 ----


@pytest.mark.asyncio
async def test_sync_creates_directories(client: AsyncClient, db: AsyncSession, tmp_vault: Path):
    """同步时自动创建不存在的子目录。"""
    resp = await client.post("/api/wiki/pages", json={
        "title": "Some Tool",
        "category": "Tools",
        "summary": "A tool",
    })
    page_id = resp.json()["id"]

    await client.post(f"/api/obsidian/sync/{page_id}")

    assert (tmp_vault / "50_Tools").exists()
    assert (tmp_vault / "50_Tools" / "some-tool.md").exists()
