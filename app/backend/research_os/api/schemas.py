"""API Pydantic schemas。"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ---------- Collection ----------

class CollectionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    platform: Optional[str] = None
    external_id: Optional[str] = None
    description: Optional[str] = None
    parent_id: Optional[str] = None


class CollectionUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None


class CollectionResponse(BaseModel):
    id: str
    name: str
    platform: Optional[str] = None
    description: Optional[str] = None
    parent_id: Optional[str] = None
    source_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- Source ----------

class SourceCreate(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    collection_id: Optional[str] = None
    tags: Optional[str] = None
    type: Optional[str] = None  # None = 从 URL 自动检测


class SourceUpdate(BaseModel):
    collection_id: Optional[str] = None  # None = 移出 Collection，有值 = 移入
    url: Optional[str] = Field(default=None, min_length=1, max_length=2048)
    title: Optional[str] = None
    author: Optional[str] = None
    tags: Optional[str] = None


class SourceResponse(BaseModel):
    id: str
    type: str
    url: Optional[str] = None
    title: Optional[str] = None
    author: Optional[str] = None
    platform: Optional[str] = None
    collection_id: Optional[str] = None
    tags: Optional[str] = None
    language: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SourceDetailResponse(SourceResponse):
    assets: list["AssetResponse"] = []
    documents: list["DocumentResponse"] = []
    pipeline_jobs: list["JobResponse"] = []


# ---------- Asset ----------

class AssetResponse(BaseModel):
    id: str
    source_id: str
    asset_type: str
    storage_uri: str
    mime_type: Optional[str] = None
    checksum: Optional[str] = None
    size: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Document ----------

class DocumentResponse(BaseModel):
    id: str
    source_id: str
    asset_id: Optional[str] = None
    document_type: str
    title: Optional[str] = None
    language: Optional[str] = None
    parser: Optional[str] = None
    quality_score: Optional[float] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentDetailResponse(DocumentResponse):
    content: Optional[str] = None


# ---------- PipelineJob ----------

class JobResponse(BaseModel):
    id: str
    source_id: str
    job_type: str
    status: str
    priority: int
    attempts: int
    max_attempts: int
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    error_message: Optional[str] = None
    log_path: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Pagination ----------

class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    page_size: int


# ---------- Chunk ----------

class ChunkResponse(BaseModel):
    id: str
    document_id: str
    chunk_index: int
    content: str
    token_count: int
    embedding_model: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------- Search ----------

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4096)
    top_k: int = Field(default=10, ge=1, le=100)
    collection_id: Optional[str] = None
    strategy: str = Field(
        default="hybrid",
        pattern=r"^(hybrid|vector|bm25)$",
    )


class SearchResult(BaseModel):
    chunk_id: str
    document_id: str
    source_id: str
    source_title: Optional[str] = None
    document_title: Optional[str] = None
    content: str  # 截断的 chunk 内容
    score: float
    chunk_index: int


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]


# ---------- Topic ----------

class ClusterRequest(BaseModel):
    algorithm: str = Field(default="kmeans", pattern=r"^(kmeans|hdbscan)$")
    n_clusters: Optional[int] = Field(default=None, ge=2, le=100)
    min_cluster_size: int = Field(default=5, ge=2, le=100)


class TopicResponse(BaseModel):
    id: str
    collection_id: Optional[str] = None
    name: str
    description: Optional[str] = None
    status: str
    merged_into: Optional[str] = None
    document_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TopicDocumentItem(BaseModel):
    document_id: str
    source_id: str
    document_title: Optional[str] = None
    source_title: Optional[str] = None
    chunk_count: int = 0


class TopicDetailResponse(TopicResponse):
    documents: list[TopicDocumentItem] = []


class TopicUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=512)
    description: Optional[str] = None
    status: Optional[str] = Field(default=None, pattern=r"^(accepted|ignored)$")


class TopicMergeRequest(BaseModel):
    target_topic_id: str = Field(..., min_length=1)


class ClusterResponse(BaseModel):
    topics: list[TopicResponse]
    noise_count: int = 0


# ---------- Import Files ----------


class ImportFileItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=512)
    content: str = Field(..., min_length=1)
    mime_type: str = Field(default="text/plain", max_length=128)
    size: int = Field(default=0, ge=0)


class ImportFilesRequest(BaseModel):
    files: list[ImportFileItem] = Field(..., min_length=1, max_length=50)
    collection_id: str = Field(..., min_length=1, max_length=32)


class ImportFilesResponse(BaseModel):
    sources: list[SourceResponse]
    skipped: int = 0
    message: str = ""


class TopicSourceItem(BaseModel):
    id: str
    url: Optional[str] = None
    title: Optional[str] = None
    status: str
    created_at: Optional[datetime] = None


class TopicRemoveSourcesRequest(BaseModel):
    source_ids: list[str] = Field(..., min_length=1)


class TopicMoveSourcesRequest(BaseModel):
    source_ids: list[str] = Field(..., min_length=1)
    target_topic_id: str = Field(..., min_length=1)


# ---------- Study Session ----------


class StudySessionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=512)
    goal: Optional[str] = None
    topic_ids: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)
    collection_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)


class StudySessionAddDocumentsRequest(BaseModel):
    document_ids: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    collection_ids: list[str] = Field(default_factory=list)


class StudySessionUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=512)
    goal: Optional[str] = None
    status: Optional[str] = Field(
        default=None, pattern=r"^(planning|active|synthesizing|completed|archived)$"
    )


class StudySessionTopicRef(BaseModel):
    id: str
    name: str
    document_count: int = 0


class StudySessionDocRef(BaseModel):
    id: str
    title: Optional[str] = None
    source_title: Optional[str] = None


class StudySessionResponse(BaseModel):
    id: str
    name: str
    goal: Optional[str] = None
    status: str
    reading_map: Optional[dict] = None
    synthesis: Optional[str] = None
    topic_count: int = 0
    document_count: int = 0
    note_count: int = 0
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class StudySessionDetailResponse(StudySessionResponse):
    topics: list[StudySessionTopicRef] = []
    documents: list[StudySessionDocRef] = []


# ---------- Knowledge Note ----------


class KnowledgeNoteCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)
    claim: str = Field(..., min_length=1)
    summary: Optional[str] = None
    evidence_refs: Optional[list[dict]] = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class KnowledgeNoteUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=512)
    claim: Optional[str] = None
    summary: Optional[str] = None
    evidence_refs: Optional[list[dict]] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    status: Optional[str] = Field(default=None, pattern=r"^(draft|accepted|rejected|merged)$")


class KnowledgeNoteResponse(BaseModel):
    id: str
    study_session_id: str
    title: str
    claim: str
    summary: Optional[str] = None
    evidence_refs: Optional[list[dict]] = None
    confidence: float
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------- Reading Map ----------


class ReadingMapItem(BaseModel):
    document_id: str
    title: str
    priority: int
    reason: str


class CoreConcept(BaseModel):
    name: str
    description: str
    related_document_ids: list[str] = []


class ReadingMapResponse(BaseModel):
    reading_order: list[ReadingMapItem] = []
    core_concepts: list[CoreConcept] = []
    estimated_reading_time: str = ""
    suggested_approach: str = ""
    generated_at: Optional[str] = None


# ---------- Q&A ----------


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4096)


class EvidenceRef(BaseModel):
    document_id: str
    chunk_id: Optional[str] = None
    quote: Optional[str] = None
    relevance: str = "direct"


class AskResponse(BaseModel):
    answer: str
    evidence_refs: list[EvidenceRef] = []
    confidence: float = 0.0


# ---------- Synthesis ----------


class SynthesisResponse(BaseModel):
    synthesis: str
    generated_at: Optional[str] = None


# ---------- Wiki Page ----------


class WikiPageCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)
    category: str = Field(default="Concepts", max_length=64)
    aliases: Optional[list[str]] = None
    summary: Optional[str] = None
    body: Optional[str] = None
    related_pages: Optional[list[str]] = None
    source_refs: Optional[list[dict]] = None
    knowledge_note_ids: Optional[list[str]] = None


class WikiPageUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=512)
    category: Optional[str] = Field(default=None, max_length=64)
    aliases: Optional[list[str]] = None
    summary: Optional[str] = None
    body: Optional[str] = None
    related_pages: Optional[list[str]] = None
    source_refs: Optional[list[dict]] = None
    knowledge_note_ids: Optional[list[str]] = None


class WikiPageResponse(BaseModel):
    id: str
    title: str
    slug: str
    category: str
    aliases: Optional[list[str]] = None
    summary: Optional[str] = None
    body: Optional[str] = None
    related_pages: Optional[list[str]] = None
    source_refs: Optional[list[dict]] = None
    knowledge_note_ids: Optional[list[str]] = None
    obsidian_path: Optional[str] = None
    last_synced_at: Optional[datetime] = None
    related_note_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WikiPageDetailResponse(WikiPageResponse):
    """WikiPage 详情：含关联 Knowledge Note 和研究 Session 摘要。"""
    related_notes: list[KnowledgeNoteResponse] = []
    related_sessions: list["StudySessionResponse"] = []
    backlinks: list[dict] = []


# ---------- Wiki Patch ----------


class WikiPatchResponse(BaseModel):
    id: str
    target_page_id: Optional[str] = None
    target_page_title: Optional[str] = None
    operation: str
    proposed_changes: Optional[dict] = None
    evidence_refs: Optional[list[dict]] = None
    confidence: float
    source_session_id: Optional[str] = None
    source_session_name: Optional[str] = None
    status: str
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WikiPatchAcceptResponse(BaseModel):
    """接受 Patch 后的响应。"""
    patch_id: str
    operation: str
    page_id: Optional[str] = None  # 创建/更新时返回页面 ID
    message: str


# ---------- Obsidian ----------


class ObsidianSyncResponse(BaseModel):
    synced: int
    deleted: int
    message: str


# ---------- Export ----------


class ExportSourceRequest(BaseModel):
    """单个 Source 导出请求。"""
    target_dir: Optional[str] = None  # 自定义目标目录，为空则用默认


class ExportBatchRequest(BaseModel):
    """批量 Source 导出请求。"""
    source_ids: list[str] = Field(..., min_length=1, max_length=100)
    collection_name: Optional[str] = None  # 提供时在目标目录下创建同名子文件夹
    target_dir: Optional[str] = None


class ExportCollectionRequest(BaseModel):
    """按 Collection 全部导出请求。"""
    collection_id: str
    collection_name: Optional[str] = None
    target_dir: Optional[str] = None


class ExportResponse(BaseModel):
    exported_sources: int = 0
    exported_documents: int = 0
    target_dir: str = ""
    message: str = ""
    errors: list[str] = Field(default_factory=list)
