export interface Collection {
  id: string;
  name: string;
  platform?: string;
  description?: string;
  parent_id?: string;
  source_count: number;
  created_at: string;
  updated_at: string;
}

export interface Source {
  id: string;
  type: string;
  url?: string;
  title?: string;
  author?: string;
  platform?: string;
  collection_id?: string;
  tags?: string;
  language?: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface Asset {
  id: string;
  source_id: string;
  asset_type: string;
  storage_uri: string;
  mime_type?: string;
  checksum?: string;
  size?: number;
  created_at: string;
}

export interface Document {
  id: string;
  source_id: string;
  asset_id?: string;
  document_type: string;
  title?: string;
  language?: string;
  parser?: string;
  quality_score?: number;
  created_at: string;
}

export interface DocumentDetail extends Document {
  content?: string;
}

export interface PipelineJob {
  id: string;
  source_id: string;
  job_type: string;
  status: string;
  priority: number;
  attempts: number;
  max_attempts: number;
  started_at?: string;
  finished_at?: string;
  error_message?: string;
  log_path?: string;
  created_at: string;
}

export interface SourceDetail extends Source {
  assets: Asset[];
  documents: Document[];
  pipeline_jobs: PipelineJob[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Chunk {
  id: string;
  document_id: string;
  chunk_index: number;
  content: string;
  token_count: number;
  embedding_model?: string;
  created_at: string;
}

export interface SearchRequest {
  query: string;
  top_k?: number;
  collection_id?: string;
  strategy?: "hybrid" | "vector" | "bm25";
}

// ---------- Import Files ----------

export interface ImportFileItem {
  name: string;
  content: string;
  mime_type: string;
  size: number;
}

export interface ImportFilesRequest {
  files: ImportFileItem[];
  collection_id: string;
}

export interface ImportFilesResponse {
  sources: Source[];
  skipped: number;
  message: string;
}

export interface SearchResult {
  chunk_id: string;
  document_id: string;
  source_id: string;
  source_title?: string;
  document_title?: string;
  content: string;
  score: number;
  chunk_index: number;
}

export interface SearchResponse {
  query: string;
  results: SearchResult[];
}

// ---------- Topic ----------

export interface Topic {
  id: string;
  collection_id?: string;
  name: string;
  description?: string;
  status: string;
  merged_into?: string;
  document_count: number;
  created_at?: string;
  updated_at?: string;
}

export interface TopicDocumentItem {
  document_id: string;
  source_id: string;
  document_title?: string;
  source_title?: string;
  chunk_count: number;
}

export interface TopicDetail extends Topic {
  documents: TopicDocumentItem[];
}

export interface ClusterRequest {
  algorithm?: "kmeans" | "hdbscan";
  n_clusters?: number;
  min_cluster_size?: number;
}

export interface ClusterResponse {
  topics: Topic[];
  noise_count: number;
}

export interface TopicSourceItem {
  id: string;
  url?: string;
  title?: string;
  status: string;
  created_at?: string;
}

// ---------- Study Session ----------

export interface StudySession {
  id: string;
  name: string;
  goal?: string;
  status: string;
  reading_map?: ReadingMap;
  synthesis?: string;
  topic_count: number;
  document_count: number;
  note_count: number;
  completed_at?: string;
  created_at: string;
  updated_at: string;
}

export interface StudySessionTopicRef {
  id: string;
  name: string;
  document_count: number;
}

export interface StudySessionDocRef {
  id: string;
  title?: string;
  source_title?: string;
}

export interface StudySessionDetail extends StudySession {
  topics: StudySessionTopicRef[];
  documents: StudySessionDocRef[];
}

export interface ReadingMapItem {
  document_id: string;
  title: string;
  priority: number;
  reason: string;
}

export interface CoreConcept {
  name: string;
  description: string;
  related_document_ids: string[];
}

export interface ReadingMap {
  reading_order: ReadingMapItem[];
  core_concepts: CoreConcept[];
  estimated_reading_time: string;
  suggested_approach: string;
  generated_at?: string;
}

export interface KnowledgeNote {
  id: string;
  study_session_id: string;
  title: string;
  claim: string;
  summary?: string;
  evidence_refs?: EvidenceRef[];
  confidence: number;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface EvidenceRef {
  document_id: string;
  chunk_id?: string;
  quote?: string;
  relevance: string;
}

export interface AskRequest {
  question: string;
}

export interface AskResponse {
  answer: string;
  evidence_refs: EvidenceRef[];
  confidence: number;
}

export interface SynthesisResponse {
  synthesis: string;
  generated_at?: string;
}

// ---------- Wiki Page ----------

export interface WikiPage {
  id: string;
  title: string;
  slug: string;
  category: string;
  aliases?: string[];
  summary?: string;
  body?: string;
  related_pages?: string[];
  source_refs?: WikiSourceRef[];
  knowledge_note_ids?: string[];
  obsidian_path?: string;
  last_synced_at?: string;
  related_note_count: number;
  created_at: string;
  updated_at: string;
}

export interface WikiSourceRef {
  document_id?: string;
  source_id?: string;
  title?: string;
  source_title?: string;
}

export interface WikiPageDetail extends WikiPage {
  related_notes: KnowledgeNote[];
  related_sessions: { id: string; name: string; status: string }[];
  backlinks: { id: string; title: string; slug: string }[];
}

// ---------- Wiki Patch ----------

export interface WikiPatch {
  id: string;
  target_page_id?: string;
  target_page_title?: string;
  operation: "create" | "update" | "link";
  proposed_changes?: Record<string, unknown>;
  evidence_refs?: EvidenceRef[];
  confidence: number;
  source_session_id?: string;
  source_session_name?: string;
  status: "pending" | "accepted" | "rejected";
  reviewed_at?: string;
  created_at: string;
  updated_at: string;
}

export interface WikiPatchAcceptResult {
  patch_id: string;
  operation: string;
  page_id?: string;
  message: string;
}

// ---------- Obsidian ----------

export interface ObsidianSyncResult {
  synced: number;
  deleted: number;
  message: string;
}

// ---------- Bilibili Login ----------

export interface QrcodeResponse {
  qrcode_key: string;
  qrcode_image: string;  // base64 PNG
}

export interface LoginStatusResponse {
  status: number;  // 86101=未扫码, 86090=已扫码, 0=成功, 86038=过期
  message: string;
}

export interface LoginCheckResponse {
  logged_in: boolean;
  uname?: string;
  avatar?: string;
  uid?: number;
  created_at?: string;
  expires_in_days: number;
}

// ---------- Bilibili Favorites ----------

export interface FavoriteItem {
  id: number;
  title: string;
  media_count: number;
}

export interface FavoritesListResponse {
  favorites: FavoriteItem[];
}

export interface FavoritePreviewItem {
  bvid: string;
  title: string;
  author: string;
  duration: number;
}

export interface FavoritesPreviewResponse {
  fav_id: number;
  fav_title: string;
  videos: FavoritePreviewItem[];
  total: number;
}

export interface FavoritesImportRequest {
  fav_ids: number[];
  collection_name?: string;
}

export interface FavoritesImportResponse {
  collection_id: string;
  total: number;
  new: number;
  skipped: number;
  message: string;
}

// ---------- Xiaohongshu Cookie ----------

export interface XhsCookieResponse {
  message: string;
}

export interface XhsCookieCheckResponse {
  configured: boolean;
  valid?: boolean;
  detail: string;
}

// ---------- Export ----------

export interface ExportResponse {
  exported_sources: number;
  exported_documents: number;
  target_dir: string;
  message: string;
  errors: string[];
}

export interface ExportCollectionRequest {
  collection_id: string;
  collection_name?: string;
  target_dir?: string;
}

// ---------- LLM Config ----------

export interface LLMConfigResponse {
  api_key: string;
  base_url: string;
  model: string;
  provider: string;
}

export interface LLMConfigUpdate {
  api_key?: string;
  base_url?: string;
  model?: string;
}

// ---------- Summarize Config ----------

export interface SummarizeConfigResponse {
  enabled: boolean;
  prompt_style: string;
  api_key: string;
  base_url: string;
  model: string;
  max_tokens_per_chunk: number;
}

export interface SummarizeConfigUpdate {
  enabled?: boolean;
  prompt_style?: string;
  api_key?: string;
  base_url?: string;
  model?: string;
  max_tokens_per_chunk?: number;
}

// ---------- Export Dir Config ----------

export interface ExportDirResponse {
  export_dir: string;
}

// ---------- Open Folder ----------

export interface OpenFolderResponse {
  message: string;
}
