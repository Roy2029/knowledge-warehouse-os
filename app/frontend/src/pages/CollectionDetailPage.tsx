import { useRef, useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import {
  useCollection,
  useSources,
  useUpdateCollection,
  useDeleteCollection,
  useUpdateSource,
  useTopics,
  useClusterCollection,
  useTopicSources,
  useRemoveTopicSources,
  useMoveTopicSources,
  useImportFiles,
  useExportSourcesBatch,
  useExportCollection,
  useOpenFolder,
} from "../api/hooks";
import type { ImportFileItem, Source } from "../api/types";
import StatusBadge from "../components/StatusBadge";

const SUPPORTED_EXTENSIONS = [".md", ".txt", ".html", ".htm"];
const MAX_FILE_SIZE = 10 * 1024 * 1024; // 10MB

function readFileAsText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file);
  });
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function TopicClusterCard({
  topic,
  otherTopics,
}: {
  topic: { id: string; name: string; document_count: number };
  otherTopics: { id: string; name: string }[];
}) {
  const [expanded, setExpanded] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [moveTargetId, setMoveTargetId] = useState("");

  const { data: sources, isLoading: sourcesLoading } = useTopicSources(
    expanded ? topic.id : undefined
  );
  const removeSources = useRemoveTopicSources();
  const moveSources = useMoveTopicSources();

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAll = () => {
    if (sources) setSelectedIds(new Set(sources.map((s) => s.id)));
  };

  const clearSelection = () => setSelectedIds(new Set());

  const handleRemove = () => {
    if (selectedIds.size === 0) return;
    removeSources.mutate(
      { topicId: topic.id, sourceIds: [...selectedIds] },
      { onSuccess: () => setSelectedIds(new Set()) }
    );
  };

  const handleMove = () => {
    if (selectedIds.size === 0 || !moveTargetId) return;
    moveSources.mutate(
      {
        topicId: topic.id,
        sourceIds: [...selectedIds],
        targetTopicId: moveTargetId,
      },
      {
        onSuccess: () => {
          setSelectedIds(new Set());
          setMoveTargetId("");
        },
      }
    );
  };

  return (
    <div className="border rounded">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center justify-between px-3 py-2 text-sm hover:bg-purple-50 rounded transition-colors"
      >
        <div className="flex items-center gap-1 min-w-0">
          <span className="text-xs text-gray-400">{expanded ? "▼" : "▶"}</span>
          <span className="font-medium text-gray-700 truncate">{topic.name}</span>
          <span className="text-xs text-gray-400 shrink-0">({topic.document_count})</span>
        </div>
      </button>
      {expanded && (
        <div className="border-t bg-gray-50">
          {sourcesLoading ? (
            <p className="text-xs text-gray-400 px-3 py-2">加载中...</p>
          ) : !sources || sources.length === 0 ? (
            <p className="text-xs text-gray-400 px-3 py-2">暂无关联资料</p>
          ) : (
            <>
              <div className="max-h-48 overflow-y-auto">
                {sources.map((s) => (
                  <label
                    key={s.id}
                    className="flex items-center gap-2 px-3 py-1.5 text-xs hover:bg-purple-50 cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={selectedIds.has(s.id)}
                      onChange={() => toggleSelect(s.id)}
                      className="shrink-0"
                    />
                    <Link
                      to={`/sources/${s.id}`}
                      className="text-blue-600 hover:underline truncate min-w-0"
                      onClick={(e) => e.stopPropagation()}
                    >
                      {s.title || s.url || s.id}
                    </Link>
                    <span
                      className={`inline-block px-1 py-0.5 text-[10px] rounded-full shrink-0 ${
                        s.status === "ready" || s.status === "indexed"
                          ? "bg-green-100 text-green-600"
                          : s.status === "failed"
                          ? "bg-red-100 text-red-600"
                          : "bg-gray-100 text-gray-500"
                      }`}
                    >
                      {s.status}
                    </span>
                  </label>
                ))}
              </div>
              {/* Action bar */}
              <div className="flex flex-wrap items-center gap-1 px-3 py-2 border-t bg-white text-xs">
                <button onClick={selectAll} className="text-blue-600 hover:underline">
                  全选
                </button>
                <button onClick={clearSelection} className="text-gray-400 hover:underline">
                  取消
                </button>
                <button
                  onClick={handleRemove}
                  disabled={selectedIds.size === 0 || removeSources.isPending}
                  className="text-red-600 hover:underline disabled:opacity-50"
                >
                  移出
                </button>
                <select
                  value={moveTargetId}
                  onChange={(e) => setMoveTargetId(e.target.value)}
                  className="border rounded px-1 py-0.5 text-xs"
                >
                  <option value="">迁移到...</option>
                  {otherTopics.map((ot) => (
                    <option key={ot.id} value={ot.id}>
                      {ot.name}
                    </option>
                  ))}
                </select>
                <button
                  onClick={handleMove}
                  disabled={selectedIds.size === 0 || !moveTargetId || moveSources.isPending}
                  className="text-purple-600 hover:underline disabled:opacity-50"
                >
                  执行
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

export default function CollectionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const { data: collection, isLoading } = useCollection(id);
  const [page, setPage] = useState(1);
  const { data: sourcesData } = useSources({ collection_id: id, page });
  const { data: allSourcesData } = useSources({ page: 1 });
  const { data: topics } = useTopics(id || "", "candidate");

  const updateCollection = useUpdateCollection();
  const deleteCollection = useDeleteCollection();
  const updateSource = useUpdateSource();
  const clusterCollection = useClusterCollection();
  const importFiles = useImportFiles();
  const exportSourcesBatch = useExportSourcesBatch();
  const exportCollection = useExportCollection();
  const openFolder = useOpenFolder();

  const fileInputRef = useRef<HTMLInputElement>(null);

  const [showEdit, setShowEdit] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [showAddSource, setShowAddSource] = useState(false);
  const [addSourceId, setAddSourceId] = useState("");

  // --- Import folder state ---
  const [importFilesList, setImportFilesList] = useState<ImportFileItem[]>([]);
  const [showImportPreview, setShowImportPreview] = useState(false);
  const [importResult, setImportResult] = useState<string | null>(null);
  const [exportResult, setExportResult] = useState<string | null>(null);
  const [exportDir, setExportDir] = useState<string | null>(null);

  // --- Batch export state ---
  const [batchMode, setBatchMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAll = () => {
    setSelectedIds(new Set(sources.map((s) => s.id)));
  };

  const clearSelection = () => setSelectedIds(new Set());

  const toggleBatchMode = () => {
    if (batchMode) {
      setSelectedIds(new Set());
    }
    setBatchMode(!batchMode);
  };

  const handleBatchExport = async () => {
    if (selectedIds.size === 0) return;
    try {
      const result = await exportSourcesBatch.mutateAsync({
        source_ids: [...selectedIds],
        collection_name: collection?.name,
      });
      setExportResult(result.message);
      setExportDir(result.target_dir);
      setSelectedIds(new Set());
    } catch (_) {
      // error shown via mutation state
    }
  };

  const handleExportAll = async () => {
    if (!collection) return;
    try {
      const result = await exportCollection.mutateAsync({
        collection_id: collection.id,
        collection_name: collection.name,
      });
      setExportResult(result.message);
      setExportDir(result.target_dir);
    } catch (_) {
      // error shown via mutation state
    }
  };

  if (isLoading) {
    return <div className="text-center py-16 text-gray-400">加载中...</div>;
  }
  if (!collection) {
    return (
      <div className="text-center py-16 text-gray-400">
        收藏夹不存在
        <div className="mt-4">
          <Link to="/collections" className="text-blue-600 hover:underline">
            ← 返回 Collections
          </Link>
        </div>
      </div>
    );
  }

  const sources: Source[] = sourcesData?.items || [];
  const totalSources = sourcesData?.total || sources.length;
  const totalPages = Math.max(1, Math.ceil(totalSources / (sourcesData?.page_size || 20)));
  const allSources: Source[] = allSourcesData?.items || [];
  const uncollectedSources = allSources.filter((s) => !s.collection_id);

  // --- Edit handlers ---
  const handleStartEdit = () => {
    setEditName(collection.name);
    setEditDesc(collection.description || "");
    setShowEdit(true);
  };

  const handleSaveEdit = async () => {
    if (!editName.trim()) return;
    try {
      await updateCollection.mutateAsync({
        id: collection.id,
        name: editName.trim(),
        description: editDesc.trim() || undefined,
      });
      setShowEdit(false);
    } catch (_) {
      // error shown via mutation state
    }
  };

  // --- Delete handler ---
  const handleDelete = async () => {
    try {
      await deleteCollection.mutateAsync(collection.id);
      navigate("/collections");
    } catch (_) {
      // error shown via mutation state
    }
  };

  // --- Source remove handler ---
  const handleRemoveSource = async (sourceId: string) => {
    try {
      await updateSource.mutateAsync({ id: sourceId, collection_id: null });
    } catch (_) {}
  };

  // --- Source add handler ---
  const handleAddSource = async () => {
    if (!addSourceId) return;
    try {
      await updateSource.mutateAsync({
        id: addSourceId,
        collection_id: collection.id,
      });
      setAddSourceId("");
      setShowAddSource(false);
    } catch (_) {}
  };

  // --- Cluster handler ---
  const handleCluster = async () => {
    try {
      await clusterCollection.mutateAsync({
        id: collection.id,
        data: { algorithm: "kmeans" },
      });
    } catch (_) {}
  };

  // --- Folder import handlers ---
  const handleImportClick = () => {
    fileInputRef.current?.click();
  };

  const handleFilesSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files;
    if (!fileList || fileList.length === 0) return;

    const files: ImportFileItem[] = [];
    const skippedLarge: string[] = [];
    const skippedUnsupported: string[] = [];

    for (let i = 0; i < fileList.length; i++) {
      const file = fileList[i];
      const ext = "." + file.name.split(".").pop()?.toLowerCase();

      if (!SUPPORTED_EXTENSIONS.includes(ext)) {
        skippedUnsupported.push(file.name);
        continue;
      }

      if (file.size > MAX_FILE_SIZE) {
        skippedLarge.push(file.name);
        continue;
      }

      try {
        const content = await readFileAsText(file);
        files.push({
          name: file.name,
          content,
          mime_type: file.type || "text/plain",
          size: file.size,
        });
      } catch {
        // skip unreadable files
      }
    }

    // Show summary of skipped files
    if (skippedLarge.length > 0 || skippedUnsupported.length > 0) {
      const msgs: string[] = [];
      if (skippedUnsupported.length > 0) {
        msgs.push(`${skippedUnsupported.length} 个不支持的文件类型`);
      }
      if (skippedLarge.length > 0) {
        msgs.push(`${skippedLarge.length} 个文件超过 10MB 限制`);
      }
      alert(`⚠️ 已跳过:\n${msgs.join("\n")}`);
    }

    if (files.length === 0) {
      alert("没有可导入的文件。支持的格式: .md, .txt, .html");
      return;
    }

    setImportResult(null);
    setImportFilesList(files);
    setShowImportPreview(true);

    // Reset file input so same folder can be re-selected
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleImportConfirm = async () => {
    try {
      const result = await importFiles.mutateAsync({
        files: importFilesList,
        collection_id: collection.id,
      });
      setImportResult(result.message);
      setShowImportPreview(false);
      setImportFilesList([]);
    } catch (_) {}
  };

  const handleImportCancel = () => {
    setShowImportPreview(false);
    setImportFilesList([]);
  };

  return (
    <div>
      {/* Hidden file input for folder import */}
      <input
        ref={fileInputRef}
        type="file"
        // @ts-expect-error webkitdirectory is non-standard but widely supported
        webkitdirectory=""
        multiple
        onChange={handleFilesSelected}
        className="hidden"
      />

      {/* Top navigation */}
      <Link
        to="/collections"
        className="text-sm text-blue-600 hover:underline mb-4 inline-block"
      >
        ← 返回 Collections
      </Link>

      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <h1 className="text-2xl font-bold">{collection.name}</h1>
        <div className="flex gap-2">
          <button
            onClick={handleStartEdit}
            className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50"
          >
            编辑
          </button>
          <button
            onClick={() => setShowDeleteConfirm(true)}
            className="px-3 py-1.5 text-sm text-red-600 border border-red-200 rounded hover:bg-red-50"
          >
            删除
          </button>
        </div>
      </div>

      {/* Info bar */}
      <div className="text-sm text-gray-500 mb-6 flex flex-wrap gap-x-6 gap-y-1">
        {collection.description && <span>{collection.description}</span>}
        <span>
          创建于 {collection.created_at?.slice(0, 10)}
        </span>
        <span>
          <span className="font-medium text-gray-700">{collection.source_count}</span> 条资料
        </span>
        <span>
          <span className="font-medium text-gray-700">{topics?.length || 0}</span> 个主题
        </span>
      </div>

      {/* Edit modal */}
      {showEdit && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg shadow-xl p-6 w-full max-w-md">
            <h3 className="text-lg font-medium mb-4">编辑收藏夹</h3>
            <div className="space-y-3">
              <div>
                <label className="block text-sm text-gray-600 mb-1">名称</label>
                <input
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-sm text-gray-600 mb-1">描述</label>
                <input
                  type="text"
                  value={editDesc}
                  onChange={(e) => setEditDesc(e.target.value)}
                  className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 mt-6">
              <button
                onClick={() => setShowEdit(false)}
                className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50"
              >
                取消
              </button>
              <button
                onClick={handleSaveEdit}
                disabled={updateCollection.isPending || !editName.trim()}
                className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
              >
                {updateCollection.isPending ? "保存中..." : "保存"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Delete confirm modal */}
      {showDeleteConfirm && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg shadow-xl p-6 w-full max-w-md">
            <h3 className="text-lg font-medium mb-2">确认删除</h3>
            <p className="text-sm text-gray-600">
              你确定要删除「{collection.name}」吗？{collection.source_count > 0 && (
                <span className="text-red-600 font-medium">
                  该收藏夹包含 {collection.source_count} 条资料，删除后将解除关联，但资料本身不会被删除。
                </span>
              )}
            </p>
            <div className="flex justify-end gap-2 mt-6">
              <button
                onClick={() => setShowDeleteConfirm(false)}
                className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50"
              >
                取消
              </button>
              <button
                onClick={handleDelete}
                disabled={deleteCollection.isPending}
                className="px-3 py-1.5 text-sm bg-red-600 text-white rounded hover:bg-red-700 disabled:opacity-50"
              >
                {deleteCollection.isPending ? "删除中..." : "确认删除"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Import preview modal */}
      {showImportPreview && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg shadow-xl p-6 w-full max-w-lg">
            <h3 className="text-lg font-medium mb-2">确认导入</h3>
            <p className="text-sm text-gray-500 mb-4">
              将导入 <span className="font-medium text-gray-700">{importFilesList.length}</span> 个文件
              到「{collection.name}」
            </p>
            <div className="max-h-64 overflow-y-auto border rounded mb-4">
              {importFilesList.map((f, i) => (
                <div
                  key={i}
                  className="flex items-center justify-between px-3 py-2 text-xs border-b last:border-b-0"
                >
                  <span className="truncate flex-1 min-w-0 font-medium">{f.name}</span>
                  <span className="text-gray-400 shrink-0 ml-2">{formatFileSize(f.size)}</span>
                </div>
              ))}
            </div>
            <div className="flex justify-end gap-2">
              <button
                onClick={handleImportCancel}
                className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50"
              >
                取消
              </button>
              <button
                onClick={handleImportConfirm}
                disabled={importFiles.isPending}
                className="px-3 py-1.5 text-sm bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-50"
              >
                {importFiles.isPending ? "导入中..." : "确认导入"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Import result toast */}
      {importResult && (
        <div className="mb-4 px-4 py-3 bg-green-50 border border-green-200 rounded text-sm text-green-700 flex items-center justify-between">
          <span>{importResult}</span>
          <button
            onClick={() => setImportResult(null)}
            className="text-green-500 hover:text-green-700 ml-2"
          >
            ✕
          </button>
        </div>
      )}

      {/* Export result toast */}
      {exportResult && (
        <div className="mb-4 px-4 py-3 bg-green-50 border border-green-200 rounded text-sm text-green-700 flex items-center justify-between">
          <span>{exportResult}</span>
          <div className="flex items-center gap-2 ml-2">
            {exportDir && (
              <button
                onClick={() => openFolder.mutate(exportDir)}
                disabled={openFolder.isPending}
                className="px-2 py-1 text-xs bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-50"
              >
                {openFolder.isPending ? "打开中..." : "📂 打开文件夹"}
              </button>
            )}
            <button
              onClick={() => { setExportResult(null); setExportDir(null); }}
              className="text-green-500 hover:text-green-700"
            >
              ✕
            </button>
          </div>
        </div>
      )}

      {/* Main content: Sources + Topics sidebar */}
      <div className="flex gap-6">
        {/* Sources list — 2/3 */}
        <div className="flex-1 min-w-0">
          <div className="bg-white rounded-lg border">
            <div className="flex items-center justify-between px-6 py-4 border-b">
              <div className="flex items-center gap-3">
                <h2 className="text-sm font-medium text-gray-500">
                  资料 ({totalSources})
                </h2>
                {/* Pagination controls */}
                {totalPages > 1 && (
                  <div className="flex items-center gap-1 text-xs">
                    <button
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      disabled={page <= 1}
                      className="px-2 py-1 border rounded hover:bg-gray-50 disabled:opacity-30 disabled:cursor-not-allowed"
                    >
                      ← 上一页
                    </button>
                    <span className="text-gray-400 px-1">
                      {page} / {totalPages}
                    </span>
                    <button
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      disabled={page >= totalPages}
                      className="px-2 py-1 border rounded hover:bg-gray-50 disabled:opacity-30 disabled:cursor-not-allowed"
                    >
                      下一页 →
                    </button>
                  </div>
                )}
              </div>
              <div className="flex gap-2">
                {/* 全部导出 */}
                {!batchMode && totalSources > 0 && (
                  <button
                    onClick={handleExportAll}
                    disabled={exportCollection.isPending}
                    className="px-3 py-1.5 text-sm border border-green-300 text-green-700 rounded hover:bg-green-50 disabled:opacity-50"
                    title="将 Collection 中所有资料一键导出"
                  >
                    {exportCollection.isPending ? "导出中..." : "全部导出"}
                  </button>
                )}
                <button
                  onClick={toggleBatchMode}
                  className={`px-3 py-1.5 text-sm border rounded hover:bg-gray-50 ${
                    batchMode
                      ? "border-blue-400 text-blue-600 bg-blue-50"
                      : "border-gray-300 text-gray-600"
                  }`}
                >
                  {batchMode ? "退出批量管理" : "批量管理"}
                </button>
                <button
                  onClick={handleImportClick}
                  disabled={importFiles.isPending}
                  className="px-3 py-1.5 text-sm border border-green-300 text-green-700 rounded hover:bg-green-50 disabled:opacity-50"
                >
                  {importFiles.isPending ? "导入中..." : "导入文件夹"}
                </button>
                {!batchMode && (
                  <button
                    onClick={() => setShowAddSource(true)}
                    className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700"
                  >
                    添加资料
                  </button>
                )}
              </div>
            </div>

            {/* Add source selector */}
            {showAddSource && (
              <div className="px-6 py-4 border-b bg-blue-50">
                <label className="block text-sm text-gray-600 mb-2">
                  选择未归类的资料添加到本收藏夹：
                </label>
                <div className="flex gap-2">
                  <select
                    value={addSourceId}
                    onChange={(e) => setAddSourceId(e.target.value)}
                    className="flex-1 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">-- 选择资料 --</option>
                    {uncollectedSources.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title || s.url} ({s.platform || "unknown"})
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={handleAddSource}
                    disabled={!addSourceId || updateSource.isPending}
                    className="px-3 py-2 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                  >
                    添加
                  </button>
                  <button
                    onClick={() => setShowAddSource(false)}
                    className="px-3 py-2 text-sm border border-gray-300 rounded hover:bg-gray-50"
                  >
                    取消
                  </button>
                </div>
                {uncollectedSources.length === 0 && (
                  <p className="text-xs text-gray-400 mt-2">
                    无未归类资料，
                    <Link to="/inbox" className="text-blue-600 hover:underline">
                      去 Inbox 导入
                    </Link>
                  </p>
                )}
              </div>
            )}

            {/* Batch action bar */}
            {batchMode && selectedIds.size > 0 && (
              <div className="px-6 py-3 border-b bg-blue-50 flex items-center gap-3 text-sm">
                <span className="text-gray-600">
                  已选 {selectedIds.size} / {sources.length} 项
                </span>
                <button
                  onClick={selectAll}
                  className="px-2 py-1 text-xs text-blue-600 hover:underline"
                >
                  全选
                </button>
                <button
                  onClick={clearSelection}
                  className="px-2 py-1 text-xs text-gray-500 hover:underline"
                >
                  取消
                </button>
                <div className="flex-1" />
                <button
                  onClick={handleBatchExport}
                  disabled={exportSourcesBatch.isPending}
                  className="px-3 py-1.5 text-xs text-green-600 border border-green-300 rounded hover:bg-green-50 disabled:opacity-50"
                >
                  {exportSourcesBatch.isPending ? "导出中..." : `导出选中 (${selectedIds.size})`}
                </button>
              </div>
            )}

            {/* Source rows */}
            {sources.length === 0 ? (
              <p className="text-sm text-gray-400 text-center py-12">
                暂无资料
                {!showAddSource && (
                  <>
                    {" "}—
                    <Link to="/inbox" className="text-blue-600 hover:underline ml-1">
                      去 Inbox 导入
                    </Link>
                  </>
                )}
              </p>
            ) : (
              <div>
                {sources.map((s) => (
                  <div
                    key={s.id}
                    className={`flex items-center justify-between px-6 py-3 border-b last:border-b-0 hover:bg-gray-50 ${
                      batchMode && selectedIds.has(s.id) ? "bg-blue-50" : ""
                    }`}
                  >
                    <div className="flex items-center flex-1 min-w-0">
                      {batchMode && (
                        <input
                          type="checkbox"
                          checked={selectedIds.has(s.id)}
                          onChange={() => toggleSelect(s.id)}
                          className="mr-3 shrink-0 w-4 h-4"
                        />
                      )}
                      <div className="flex-1 min-w-0">
                        <Link
                          to={`/sources/${s.id}`}
                          onClick={(e) => {
                            if (batchMode) {
                              e.preventDefault();
                              toggleSelect(s.id);
                            }
                          }}
                          className="text-sm font-medium text-blue-600 hover:underline truncate block"
                        >
                          {s.title || s.url || "(无标题)"}
                        </Link>
                        <div className="flex gap-3 text-xs text-gray-400 mt-0.5">
                          <StatusBadge status={s.status} />
                          <span>{s.platform || "unknown"}</span>
                          <span>
                            {s.created_at?.slice(0, 10)}
                          </span>
                        </div>
                      </div>
                    </div>
                    {!batchMode && (
                      <button
                        onClick={() => handleRemoveSource(s.id)}
                        disabled={updateSource.isPending}
                        className="ml-4 px-2 py-1 text-xs text-red-600 border border-red-200 rounded hover:bg-red-50 disabled:opacity-50"
                      >
                        移除
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Topics sidebar — 1/3 */}
        <div className="w-80 shrink-0">
          <div className="bg-white rounded-lg border p-6">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-sm font-medium text-gray-500">
                主题 ({topics?.length || 0})
              </h2>
              <button
                onClick={handleCluster}
                disabled={
                  clusterCollection.isPending || sources.length === 0
                }
                className="px-2 py-1 text-xs text-purple-600 border border-purple-200 rounded hover:bg-purple-50 disabled:opacity-50"
                title="触发聚类以生成主题"
              >
                {clusterCollection.isPending ? "聚类中..." : "触发聚类"}
              </button>
            </div>
            {!topics || topics.length === 0 ? (
              <div className="text-xs text-gray-400">
                {sources.length === 0
                  ? "暂无资料，无法生成主题"
                  : "暂无主题，点击上方「触发聚类」按钮使用 AI 自动发现主题"}
              </div>
            ) : (
              <div className="space-y-1">
                {topics.map((t) => (
                  <TopicClusterCard
                    key={t.id}
                    topic={t}
                    otherTopics={topics.filter((ot) => ot.id !== t.id)}
                  />
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
