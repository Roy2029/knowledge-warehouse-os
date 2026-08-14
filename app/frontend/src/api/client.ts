const BASE_URL = "/api";

async function request<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const resp = await fetch(`${BASE_URL}${path}`, {
    headers: { "Content-Type": "application/json", ...options?.headers },
    ...options,
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || resp.statusText);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return resp.json();
}

export const api = {
  // Collections
  createCollection: (data: { name: string; description?: string }) =>
    request<import("./types").Collection>("/collections", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getCollections: () =>
    request<import("./types").Collection[]>("/collections"),

  getCollection: (id: string) =>
    request<import("./types").Collection>(`/collections/${id}`),

  updateCollection: (id: string, data: { name?: string; description?: string }) =>
    request<import("./types").Collection>(`/collections/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  deleteCollection: (id: string) =>
    request<void>(`/collections/${id}`, { method: "DELETE" }),

  // Sources
  createSource: (data: { url: string; collection_id?: string }) =>
    request<import("./types").Source>("/sources", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getSources: (params?: { status?: string; collection_id?: string; page?: number }) => {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (params?.collection_id) search.set("collection_id", params.collection_id);
    if (params?.page) search.set("page", String(params.page));
    const qs = search.toString();
    return request<import("./types").PaginatedResponse<import("./types").Source>>(
      `/sources${qs ? `?${qs}` : ""}`
    );
  },

  getSource: (id: string) =>
    request<import("./types").SourceDetail>(`/sources/${id}`),

  processSource: (id: string) =>
    request<import("./types").PipelineJob>(`/sources/${id}/process`, { method: "POST" }),

  retrySource: (id: string) =>
    request<import("./types").PipelineJob>(`/sources/${id}/retry`, { method: "POST" }),

  getSourceJobs: (id: string) =>
    request<import("./types").PipelineJob[]>(`/sources/${id}/jobs`),

  deleteSource: (id: string) =>
    request<void>(`/sources/${id}`, { method: "DELETE" }),

  updateSource: (id: string, data: { collection_id?: string | null; title?: string; author?: string; tags?: string }) =>
    request<import("./types").Source>(`/sources/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  getSourceDocuments: (id: string) =>
    request<import("./types").Document[]>(`/sources/${id}/documents`),

  getDocument: (id: string) =>
    request<import("./types").DocumentDetail>(`/documents/${id}`),

  getDocumentChunks: (id: string) =>
    request<import("./types").Chunk[]>(`/documents/${id}/chunks`),

  // Search
  search: (data: import("./types").SearchRequest) =>
    request<import("./types").SearchResponse>("/search", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Import files
  importFiles: (data: import("./types").ImportFilesRequest) =>
    request<import("./types").ImportFilesResponse>("/sources/import-files", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Continue processing
  continueSource: (id: string) =>
    request<import("./types").PipelineJob>(`/sources/${id}/continue`, { method: "POST" }),

  // Topics
  clusterCollection: (id: string, data?: import("./types").ClusterRequest) =>
    request<import("./types").ClusterResponse>(`/collections/${id}/cluster`, {
      method: "POST",
      body: JSON.stringify(data || {}),
    }),

  getTopics: (params: { collection_id: string; status?: string }) => {
    const search = new URLSearchParams();
    search.set("collection_id", params.collection_id);
    if (params.status) search.set("status", params.status);
    return request<import("./types").Topic[]>(`/topics?${search.toString()}`);
  },

  getTopic: (id: string) =>
    request<import("./types").TopicDetail>(`/topics/${id}`),

  updateTopic: (id: string, data: { name?: string; description?: string; status?: string }) =>
    request<import("./types").Topic>(`/topics/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  mergeTopic: (id: string, targetTopicId: string) =>
    request<import("./types").Topic>(`/topics/${id}/merge`, {
      method: "POST",
      body: JSON.stringify({ target_topic_id: targetTopicId }),
    }),

  deleteTopic: (id: string) =>
    request<void>(`/topics/${id}`, { method: "DELETE" }),

  getTopicSources: (id: string) =>
    request<import("./types").TopicSourceItem[]>(`/topics/${id}/sources`),

  removeTopicSources: (id: string, sourceIds: string[]) =>
    request<void>(`/topics/${id}/remove-sources`, {
      method: "POST",
      body: JSON.stringify({ source_ids: sourceIds }),
    }),

  moveTopicSources: (id: string, sourceIds: string[], targetTopicId: string) =>
    request<void>(`/topics/${id}/move-sources`, {
      method: "POST",
      body: JSON.stringify({ source_ids: sourceIds, target_topic_id: targetTopicId }),
    }),

  // Study Sessions
  createStudySession: (data: {
    name: string;
    goal?: string;
    topic_ids?: string[];
    document_ids?: string[];
    collection_ids?: string[];
    source_ids?: string[];
  }) =>
    request<import("./types").StudySession>("/study-sessions", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getStudySessions: (status?: string) => {
    const search = new URLSearchParams();
    if (status) search.set("status", status);
    const qs = search.toString();
    return request<import("./types").StudySession[]>(`/study-sessions${qs ? `?${qs}` : ""}`);
  },

  getStudySession: (id: string) =>
    request<import("./types").StudySessionDetail>(`/study-sessions/${id}`),

  updateStudySession: (
    id: string,
    data: { name?: string; goal?: string; status?: string }
  ) =>
    request<import("./types").StudySession>(`/study-sessions/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  deleteStudySession: (id: string) =>
    request<void>(`/study-sessions/${id}`, { method: "DELETE" }),

  addSessionDocuments: (sessionId: string, documentIds: string[], sourceIds: string[] = []) =>
    request<{ added_count: number }>(`/study-sessions/${sessionId}/documents`, {
      method: "POST",
      body: JSON.stringify({ document_ids: documentIds, source_ids: sourceIds }),
    }),

  removeSessionDocument: (sessionId: string, documentId: string) =>
    request<void>(`/study-sessions/${sessionId}/documents/${documentId}`, {
      method: "DELETE",
    }),

  // Reading Map
  generateReadingMap: (id: string) =>
    request<import("./types").ReadingMap>(`/study-sessions/${id}/reading-map`, {
      method: "POST",
    }),

  // Q&A
  askQuestion: (id: string, question: string) =>
    request<import("./types").AskResponse>(`/study-sessions/${id}/ask`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),

  // Synthesis
  generateSynthesis: (id: string) =>
    request<import("./types").SynthesisResponse>(`/study-sessions/${id}/synthesis`, {
      method: "POST",
    }),

  // Knowledge Notes
  getNotes: (sessionId: string, status?: string) => {
    const search = new URLSearchParams();
    if (status) search.set("status", status);
    const qs = search.toString();
    return request<import("./types").KnowledgeNote[]>(
      `/study-sessions/${sessionId}/notes${qs ? `?${qs}` : ""}`
    );
  },

  createNote: (
    sessionId: string,
    data: {
      title: string;
      claim: string;
      summary?: string;
      evidence_refs?: import("./types").EvidenceRef[];
      confidence?: number;
    }
  ) =>
    request<import("./types").KnowledgeNote>(`/study-sessions/${sessionId}/notes`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getNote: (id: string) =>
    request<import("./types").KnowledgeNote>(`/notes/${id}`),

  updateNote: (
    id: string,
    data: {
      title?: string;
      claim?: string;
      summary?: string;
      evidence_refs?: import("./types").EvidenceRef[];
      confidence?: number;
      status?: string;
    }
  ) =>
    request<import("./types").KnowledgeNote>(`/notes/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  deleteNote: (id: string) =>
    request<void>(`/notes/${id}`, { method: "DELETE" }),

  // Wiki Pages
  getWikiPages: (params?: { category?: string; search?: string }) => {
    const search = new URLSearchParams();
    if (params?.category) search.set("category", params.category);
    if (params?.search) search.set("search", params.search);
    const qs = search.toString();
    return request<import("./types").WikiPage[]>(`/wiki/pages${qs ? `?${qs}` : ""}`);
  },

  getWikiPage: (id: string) =>
    request<import("./types").WikiPageDetail>(`/wiki/pages/${id}`),

  createWikiPage: (data: {
    title: string;
    category?: string;
    aliases?: string[];
    summary?: string;
    body?: string;
    related_pages?: string[];
    source_refs?: import("./types").WikiSourceRef[];
    knowledge_note_ids?: string[];
  }) =>
    request<import("./types").WikiPage>("/wiki/pages", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateWikiPage: (
    id: string,
    data: {
      title?: string;
      category?: string;
      aliases?: string[];
      summary?: string;
      body?: string;
      related_pages?: string[];
      source_refs?: import("./types").WikiSourceRef[];
      knowledge_note_ids?: string[];
    }
  ) =>
    request<import("./types").WikiPage>(`/wiki/pages/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  deleteWikiPage: (id: string) =>
    request<void>(`/wiki/pages/${id}`, { method: "DELETE" }),

  // Wiki Patches
  getWikiPatches: (status?: string) => {
    const search = new URLSearchParams();
    if (status) search.set("status", status);
    const qs = search.toString();
    return request<import("./types").WikiPatch[]>(`/wiki/patches${qs ? `?${qs}` : ""}`);
  },

  getWikiPatch: (id: string) =>
    request<import("./types").WikiPatch>(`/wiki/patches/${id}`),

  acceptWikiPatch: (id: string) =>
    request<import("./types").WikiPatchAcceptResult>(`/wiki/patches/${id}/accept`, {
      method: "POST",
    }),

  rejectWikiPatch: (id: string) =>
    request<{ message: string }>(`/wiki/patches/${id}/reject`, {
      method: "POST",
    }),

  generateWikiPatch: (id: string) =>
    request<{ message: string; patches: import("./types").WikiPatch[] }>(
      `/wiki/pages/${id}/generate-patch`,
      { method: "POST" }
    ),

  generateSessionWikiPatches: (sessionId: string) =>
    request<{ message: string; patch_count: number; patches: unknown[] }>(
      `/study-sessions/${sessionId}/generate-wiki-patches`,
      { method: "POST" }
    ),

  // Obsidian Sync
  syncObsidian: () =>
    request<import("./types").ObsidianSyncResult>("/obsidian/sync", {
      method: "POST",
    }),

  syncObsidianPage: (id: string) =>
    request<import("./types").ObsidianSyncResult>(`/obsidian/sync/${id}`, {
      method: "POST",
    }),

  // Bilibili Login
  generateQrcode: () =>
    request<import("./types").QrcodeResponse>("/bilibili/login/qrcode", {
      method: "POST",
    }),

  pollLoginStatus: (qrcodeKey: string) =>
    request<import("./types").LoginStatusResponse>(
      `/bilibili/login/status?qrcode_key=${encodeURIComponent(qrcodeKey)}`
    ),

  checkLogin: () =>
    request<import("./types").LoginCheckResponse>("/bilibili/login/check"),

  logout: () =>
    request<{ message: string }>("/bilibili/login/logout", {
      method: "POST",
    }),

  // Bilibili Favorites
  getFavoritesList: () =>
    request<import("./types").FavoritesListResponse>("/bilibili/favorites"),

  previewFavorites: (favId: number) =>
    request<import("./types").FavoritesPreviewResponse>(
      `/bilibili/favorites/${favId}/preview`
    ),

  importFavorites: (data: import("./types").FavoritesImportRequest) =>
    request<import("./types").FavoritesImportResponse>("/bilibili/favorites/import", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Xiaohongshu Cookie
  setXhsCookie: (cookie: string) =>
    request<import("./types").XhsCookieResponse>("/xhs/cookie", {
      method: "POST",
      body: JSON.stringify({ cookie }),
    }),

  checkXhsCookie: () =>
    request<import("./types").XhsCookieCheckResponse>("/xhs/cookie/check"),

  clearXhsCookie: () =>
    request<import("./types").XhsCookieResponse>("/xhs/cookie", {
      method: "DELETE",
    }),

  // Export
  exportSource: (id: string, targetDir?: string) =>
    request<import("./types").ExportResponse>(`/sources/${id}/export`, {
      method: "POST",
      body: JSON.stringify({ target_dir: targetDir }),
    }),

  exportSourcesBatch: (data: {
    source_ids: string[];
    collection_name?: string;
    target_dir?: string;
  }) =>
    request<import("./types").ExportResponse>("/sources/export-batch", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  exportCollection: (data: import("./types").ExportCollectionRequest) =>
    request<import("./types").ExportResponse>("/sources/export-collection", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // LLM Config
  getLLMConfig: () =>
    request<import('./types').LLMConfigResponse>('/config/llm'),

  setLLMConfig: (data: import('./types').LLMConfigUpdate) =>
    request<import('./types').LLMConfigResponse>('/config/llm', {
      method: 'PUT',
      body: JSON.stringify(data),
    }),

  // Summarize Config
  getSummarizeConfig: () =>
    request<import('./types').SummarizeConfigResponse>('/config/summarize'),

  setSummarizeConfig: (data: import('./types').SummarizeConfigUpdate) =>
    request<import('./types').SummarizeConfigResponse>('/config/summarize', {
      method: 'PUT',
      body: JSON.stringify(data),
    }),

  // Export Dir Config
  getExportDir: () =>
    request<import('./types').ExportDirResponse>('/config/export-dir'),

  setExportDir: (path: string) =>
    request<import('./types').ExportDirResponse>('/config/export-dir', {
      method: 'PUT',
      body: JSON.stringify({ path }),
    }),

  // Open Folder
  openFolder: (path: string) =>
    request<import('./types').OpenFolderResponse>('/utils/open-folder', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
};
