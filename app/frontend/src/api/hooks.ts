import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { Chunk, ClusterRequest, Collection, DocumentDetail, PaginatedResponse, PipelineJob, Source, SourceDetail, Topic, TopicDetail } from "./types";

// ---------- Collections ----------

export function useCollections() {
  return useQuery<Collection[]>({
    queryKey: ["collections"],
    queryFn: api.getCollections,
  });
}

export function useCollection(id: string | undefined) {
  return useQuery<Collection>({
    queryKey: ["collections", id],
    queryFn: () => api.getCollection(id!),
    enabled: !!id,
  });
}

export function useCreateCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.createCollection,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["collections"] }),
  });
}

export function useUpdateCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; description?: string }) =>
      api.updateCollection(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["collections"] });
    },
  });
}

export function useDeleteCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteCollection(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["collections"] });
    },
  });
}

// ---------- Sources ----------

export function useSources(params?: { status?: string; collection_id?: string; page?: number }) {
  return useQuery<PaginatedResponse<Source>>({
    queryKey: ["sources", params],
    queryFn: () => api.getSources(params),
    refetchInterval: params?.status === "new" || !params?.status ? 2000 : false,
  });
}

export function useSource(id: string | undefined) {
  return useQuery<SourceDetail>({
    queryKey: ["sources", id],
    queryFn: () => api.getSource(id!),
    enabled: !!id,
    refetchInterval: 2000,
  });
}

export function useCreateSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.createSource,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
  });
}

export function useProcessSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.processSource,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
  });
}

export function useUpdateSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; collection_id?: string | null; title?: string; author?: string; tags?: string }) =>
      api.updateSource(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
  });
}

export function useRetrySource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.retrySource,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
  });
}

export function useImportFiles() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.importFiles,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["collections"] });
    },
  });
}


// ---------- Bilibili Login ----------

export function useLoginCheck() {
  return useQuery<import("./types").LoginCheckResponse>({
    queryKey: ["bilibili-login"],
    queryFn: api.checkLogin,
    staleTime: 30000,
  });
}

export function useGenerateQrcode() {
  return useMutation({
    mutationFn: api.generateQrcode,
  });
}

export function usePollLoginStatus() {
  return useMutation({
    mutationFn: (qrcodeKey: string) => api.pollLoginStatus(qrcodeKey),
  });
}

export function useBilibiliLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.generateQrcode,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["bilibili-login"] });
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.logout,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["bilibili-login"] });
    },
  });
}

// ---------- Bilibili Favorites ----------

export function useFavoritesList() {
  return useQuery<import("./types").FavoritesListResponse>({
    queryKey: ["bilibili-favorites"],
    queryFn: api.getFavoritesList,
    staleTime: 60000,
  });
}

export function useFavoritesImport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.importFavorites,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["collections"] });
    },
  });
}

// ---------- Xiaohongshu Cookie ----------

export function useCheckXhsCookie() {
  return useQuery<import("./types").XhsCookieCheckResponse>({
    queryKey: ["xhs-cookie"],
    queryFn: api.checkXhsCookie,
    staleTime: 30000,
  });
}

export function useSetXhsCookie() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (cookie: string) => api.setXhsCookie(cookie),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["xhs-cookie"] });
    },
  });
}

export function useClearXhsCookie() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.clearXhsCookie(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["xhs-cookie"] });
    },
  });
}

// ---------- Export ----------

export function useExportSource() {
  return useMutation({
    mutationFn: ({ id, targetDir }: { id: string; targetDir?: string }) =>
      api.exportSource(id, targetDir),
  });
}

export function useExportSourcesBatch() {
  return useMutation({
    mutationFn: (data: {
      source_ids: string[];
      collection_name?: string;
      target_dir?: string;
    }) => api.exportSourcesBatch(data),
  });
}

export function useExportCollection() {
  return useMutation({
    mutationFn: (data: {
      collection_id: string;
      collection_name?: string;
      target_dir?: string;
    }) => api.exportCollection(data),
  });
}

// ---------- Export Dir Config ----------

export function useExportDir() {
  return useQuery<import("./types").ExportDirResponse>({
    queryKey: ["export-dir"],
    queryFn: api.getExportDir,
    staleTime: 60000,
  });
}

export function useSetExportDir() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (path: string) => api.setExportDir(path),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["export-dir"] });
    },
  });
}

// ---------- LLM Config ----------

export function useLLMConfig() {
  return useQuery<import("./types").LLMConfigResponse>({
    queryKey: ["llm-config"],
    queryFn: api.getLLMConfig,
    staleTime: 60000,
  });
}

export function useSetLLMConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: import("./types").LLMConfigUpdate) => api.setLLMConfig(data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["llm-config"] });
    },
  });
}

// ---------- Summarize Config ----------

export function useSummarizeConfig() {
  return useQuery<import("./types").SummarizeConfigResponse>({
    queryKey: ["summarize-config"],
    queryFn: api.getSummarizeConfig,
    staleTime: 60000,
  });
}

export function useSetSummarizeConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: import("./types").SummarizeConfigUpdate) =>
      api.setSummarizeConfig(data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["summarize-config"] });
    },
  });
}

// ---------- Open Folder ----------

export function useOpenFolder() {
  return useMutation({
    mutationFn: (path: string) => api.openFolder(path),
  });
}

export function useDeleteSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteSource(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
      qc.invalidateQueries({ queryKey: ["collections"] });
    },
  });
}

// ---------- Documents ----------

export function useDocument(id: string | undefined) {
  return useQuery<DocumentDetail>({
    queryKey: ["documents", id],
    queryFn: () => api.getDocument(id!),
    enabled: !!id,
  });
}

// ---------- Jobs ----------

export function useSourceJobs(sourceId: string | undefined) {
  return useQuery<PipelineJob[]>({
    queryKey: ["sources", sourceId, "jobs"],
    queryFn: () => api.getSourceJobs(sourceId!),
    enabled: !!sourceId,
  });
}

// ---------- Chunks ----------

export function useDocumentChunks(documentId: string | undefined) {
  return useQuery<Chunk[]>({
    queryKey: ["documents", documentId, "chunks"],
    queryFn: () => api.getDocumentChunks(documentId!),
    enabled: !!documentId,
  });
}

// ---------- Search ----------

export function useSearch() {
  return useMutation({
    mutationFn: api.search,
  });
}

// ---------- Continue ----------

export function useContinueSource() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.continueSource,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
  });
}

// ---------- Topics ----------

export function useTopics(collectionId: string, status?: string) {
  return useQuery<Topic[]>({
    queryKey: ["topics", collectionId, status],
    queryFn: () => api.getTopics({ collection_id: collectionId, status }),
    enabled: !!collectionId,
  });
}

export function useTopic(id: string | undefined) {
  return useQuery<TopicDetail>({
    queryKey: ["topics", id],
    queryFn: () => api.getTopic(id!),
    enabled: !!id,
  });
}

export function useClusterCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data?: ClusterRequest }) =>
      api.clusterCollection(id, data),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["topics", variables.id] });
    },
  });
}

export function useUpdateTopic() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; description?: string; status?: string }) =>
      api.updateTopic(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["topics"] });
    },
  });
}

export function useMergeTopic() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, targetTopicId }: { id: string; targetTopicId: string }) =>
      api.mergeTopic(id, targetTopicId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["topics"] });
    },
  });
}

export function useDeleteTopic() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteTopic(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["topics"] });
    },
  });
}

export function useTopicSources(topicId: string | undefined) {
  return useQuery<import("./types").TopicSourceItem[]>({
    queryKey: ["topics", topicId, "sources"],
    queryFn: () => api.getTopicSources(topicId!),
    enabled: !!topicId,
  });
}

export function useRemoveTopicSources() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ topicId, sourceIds }: { topicId: string; sourceIds: string[] }) =>
      api.removeTopicSources(topicId, sourceIds),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["topics", variables.topicId, "sources"] });
      qc.invalidateQueries({ queryKey: ["topics"] });
    },
  });
}

export function useMoveTopicSources() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ topicId, sourceIds, targetTopicId }: { topicId: string; sourceIds: string[]; targetTopicId: string }) =>
      api.moveTopicSources(topicId, sourceIds, targetTopicId),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["topics", variables.topicId, "sources"] });
      qc.invalidateQueries({ queryKey: ["topics"] });
    },
  });
}

// ---------- Study Sessions ----------

export function useStudySessions(status?: string) {
  return useQuery<import("./types").StudySession[]>({
    queryKey: ["study-sessions", status],
    queryFn: () => api.getStudySessions(status),
  });
}

export function useStudySession(id: string | undefined) {
  return useQuery<import("./types").StudySessionDetail>({
    queryKey: ["study-sessions", id],
    queryFn: () => api.getStudySession(id!),
    enabled: !!id,
  });
}

export function useCreateStudySession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: { name: string; goal?: string; topic_ids?: string[]; document_ids?: string[]; collection_ids?: string[]; source_ids?: string[] }) =>
      api.createStudySession(data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["study-sessions"] });
    },
  });
}

export function useUpdateStudySession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; name?: string; goal?: string; status?: string }) =>
      api.updateStudySession(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["study-sessions"] });
    },
  });
}

export function useDeleteStudySession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteStudySession(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["study-sessions"] });
    },
  });
}

export function useAddSessionDocuments() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, documentIds, sourceIds }: { sessionId: string; documentIds?: string[]; sourceIds?: string[] }) =>
      api.addSessionDocuments(sessionId, documentIds || [], sourceIds || []),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["study-sessions", variables.sessionId] });
      qc.invalidateQueries({ queryKey: ["study-sessions"] });
    },
  });
}

export function useRemoveSessionDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, documentId }: { sessionId: string; documentId: string }) =>
      api.removeSessionDocument(sessionId, documentId),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["study-sessions", variables.sessionId] });
      qc.invalidateQueries({ queryKey: ["study-sessions"] });
    },
  });
}

// ---------- Reading Map ----------

export function useGenerateReadingMap() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.generateReadingMap(id),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ["study-sessions", id] });
    },
  });
}

// ---------- Q&A ----------

export function useAskQuestion() {
  return useMutation({
    mutationFn: ({ id, question }: { id: string; question: string }) =>
      api.askQuestion(id, question),
  });
}

// ---------- Synthesis ----------

export function useGenerateSynthesis() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.generateSynthesis(id),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ["study-sessions", id] });
    },
  });
}

// ---------- Knowledge Notes ----------

export function useNotes(sessionId: string, status?: string) {
  return useQuery<import("./types").KnowledgeNote[]>({
    queryKey: ["notes", sessionId, status],
    queryFn: () => api.getNotes(sessionId, status),
    enabled: !!sessionId,
  });
}

export function useCreateNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      sessionId,
      ...data
    }: {
      sessionId: string;
      title: string;
      claim: string;
      summary?: string;
      evidence_refs?: import("./types").EvidenceRef[];
      confidence?: number;
    }) => api.createNote(sessionId, data),
    onSuccess: (_data, variables) => {
      qc.invalidateQueries({ queryKey: ["notes", variables.sessionId] });
      qc.invalidateQueries({ queryKey: ["study-sessions"] });
    },
  });
}

export function useUpdateNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      ...data
    }: {
      id: string;
      title?: string;
      claim?: string;
      summary?: string;
      evidence_refs?: import("./types").EvidenceRef[];
      confidence?: number;
      status?: string;
    }) => api.updateNote(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });
}

export function useDeleteNote() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteNote(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notes"] });
    },
  });
}

// ---------- Wiki Pages ----------

export function useWikiPages(params?: { category?: string; search?: string }) {
  return useQuery<import("./types").WikiPage[]>({
    queryKey: ["wiki-pages", params],
    queryFn: () => api.getWikiPages(params),
  });
}

export function useWikiPage(id: string | undefined) {
  return useQuery<import("./types").WikiPageDetail>({
    queryKey: ["wiki-pages", id],
    queryFn: () => api.getWikiPage(id!),
    enabled: !!id,
  });
}

export function useCreateWikiPage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.createWikiPage,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-pages"] });
    },
  });
}

export function useUpdateWikiPage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...data }: { id: string; title?: string; category?: string; aliases?: string[]; summary?: string; body?: string; related_pages?: string[]; source_refs?: import("./types").WikiSourceRef[]; knowledge_note_ids?: string[] }) =>
      api.updateWikiPage(id, data),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-pages"] });
    },
  });
}

export function useDeleteWikiPage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteWikiPage(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-pages"] });
    },
  });
}

// ---------- Wiki Patches ----------

export function useWikiPatches(status?: string) {
  return useQuery<import("./types").WikiPatch[]>({
    queryKey: ["wiki-patches", status],
    queryFn: () => api.getWikiPatches(status),
  });
}

export function useAcceptWikiPatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.acceptWikiPatch(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-patches"] });
      qc.invalidateQueries({ queryKey: ["wiki-pages"] });
    },
  });
}

export function useRejectWikiPatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.rejectWikiPatch(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-patches"] });
    },
  });
}

export function useGenerateWikiPatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.generateWikiPatch(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-patches"] });
    },
  });
}

export function useGenerateSessionWikiPatches() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: string) => api.generateSessionWikiPatches(sessionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-patches"] });
    },
  });
}

// ---------- Health ----------

export function useHealth() {
  return useQuery<{ status: string; version: string; llm_configured: boolean }>({
    queryKey: ["health"],
    queryFn: () => fetch("/api/health").then((r) => r.json()),
    staleTime: 30000,
  });
}

// ---------- Obsidian ----------

export function useObsidianSync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.syncObsidian(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wiki-pages"] });
    },
  });
}

export function useObsidianSyncPage() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.syncObsidianPage(id),
    onSuccess: (_data, id) => {
      qc.invalidateQueries({ queryKey: ["wiki-pages", id] });
    },
  });
}
