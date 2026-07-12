import { useState } from "react";
import { Link } from "react-router-dom";
import { useSources, useCollections, useDeleteSource, useUpdateSource } from "../api/hooks";
import StatusBadge from "../components/StatusBadge";

const TYPE_OPTIONS = [
  { value: "", label: "全部类型" },
  { value: "article", label: "文章" },
  { value: "video", label: "视频" },
  { value: "audio", label: "音频" },
];

const STATUS_OPTIONS = [
  { value: "", label: "全部状态" },
  { value: "indexed", label: "已索引" },
  { value: "fetching", label: "抓取中" },
  { value: "parsed", label: "已解析" },
  { value: "failed", label: "失败" },
  { value: "new", label: "新建" },
  { value: "chunking", label: "分块中" },
  { value: "embedding", label: "向量化中" },
];

const SORT_OPTIONS = [
  { value: "date", label: "按日期" },
  { value: "title", label: "按标题" },
  { value: "status", label: "按状态" },
];

export default function LibraryPage() {
  const [page, setPage] = useState(1);
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sortBy, setSortBy] = useState("date");
  const [batchMode, setBatchMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [migrateTargetId, setMigrateTargetId] = useState("");

  const { data: sourcesData } = useSources({ page });
  const { data: collections } = useCollections();
  const deleteSource = useDeleteSource();
  const updateSource = useUpdateSource();

  const sources = sourcesData?.items || [];
  const total = sourcesData?.total || 0;
  const totalPages = Math.max(1, Math.ceil(total / 20));

  // Client-side filtering
  let filtered = sources;
  if (typeFilter) filtered = filtered.filter((s) => s.type === typeFilter);
  if (statusFilter) filtered = filtered.filter((s) => s.status === statusFilter);

  // Client-side sorting
  const sorted = [...filtered].sort((a, b) => {
    switch (sortBy) {
      case "title":
        return (a.title || a.url || "").localeCompare(b.title || b.url || "");
      case "status": {
        const statusOrder = ["indexed", "fetching", "parsed", "failed", "chunking", "embedding", "new"];
        return statusOrder.indexOf(a.status) - statusOrder.indexOf(b.status);
      }
      case "date":
      default:
        return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    }
  });

  // --- Selection helpers ---
  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAll = () => {
    setSelectedIds(new Set(sorted.map((s) => s.id)));
  };

  const clearSelection = () => setSelectedIds(new Set());

  const toggleBatchMode = () => {
    setBatchMode(!batchMode);
    if (batchMode) {
      // Exiting batch mode: reset selections
      setSelectedIds(new Set());
      setMigrateTargetId("");
    }
  };

  // --- Batch delete ---
  const handleBatchDelete = async () => {
    let count = 0;
    for (const id of selectedIds) {
      try {
        await deleteSource.mutateAsync(id);
        count++;
      } catch {
        // continue
      }
    }
    setSelectedIds(new Set());
    setShowDeleteConfirm(false);
  };

  // --- Batch migrate ---
  const handleBatchMigrate = async () => {
    if (!migrateTargetId) return;
    let count = 0;
    for (const id of selectedIds) {
      try {
        await updateSource.mutateAsync({ id, collection_id: migrateTargetId });
        count++;
      } catch {
        // continue
      }
    }
    setSelectedIds(new Set());
    setMigrateTargetId("");
  };

  return (
    <div>
      <div className="mb-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold">资料浏览</h1>
            <p className="text-sm text-gray-500 mt-1">
              浏览所有已保存的资料。收藏夹管理请前往{" "}
              <Link to="/collections" className="text-blue-600 hover:underline">
                Collections
              </Link>
              。
            </p>
          </div>
          <button
            onClick={toggleBatchMode}
            className={`px-3 py-1.5 text-sm border rounded transition-colors ${
              batchMode
                ? "bg-orange-50 border-orange-300 text-orange-700"
                : "border-gray-300 text-gray-600 hover:bg-gray-50"
            }`}
          >
            {batchMode ? "退出批量管理" : "批量管理"}
          </button>
        </div>
      </div>

      {/* Filter bar */}
      <div className="flex items-center gap-4 mb-4 flex-wrap">
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-500">类型:</span>
          <select
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value);
              setPage(1);
            }}
            className="text-xs border rounded px-2 py-1"
          >
            {TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-500">状态:</span>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="text-xs border rounded px-2 py-1"
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-gray-500">排序:</span>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="text-xs border rounded px-2 py-1"
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
        <span className="text-xs text-gray-400">
          共 {total} 条资料{typeFilter || statusFilter ? ` (筛选后 ${sorted.length} 条)` : ""}
        </span>

        {/* Batch action buttons */}
        {batchMode && (
          <div className="flex items-center gap-2 ml-auto">
            <button
              onClick={selectAll}
              className="text-xs text-blue-600 hover:underline"
            >
              全选
            </button>
            <button
              onClick={clearSelection}
              className="text-xs text-gray-400 hover:underline"
            >
              取消
            </button>
            {selectedIds.size > 0 && (
              <>
                <span className="text-xs text-gray-500">已选 {selectedIds.size}</span>
                <button
                  onClick={() => setShowDeleteConfirm(true)}
                  className="px-2 py-1 text-xs text-red-600 border border-red-200 rounded hover:bg-red-50"
                >
                  批量删除
                </button>
                <select
                  value={migrateTargetId}
                  onChange={(e) => setMigrateTargetId(e.target.value)}
                  className="text-xs border rounded px-2 py-1"
                >
                  <option value="">迁移到...</option>
                  {collections?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <button
                  onClick={handleBatchMigrate}
                  disabled={!migrateTargetId || updateSource.isPending}
                  className="px-2 py-1 text-xs text-purple-600 border border-purple-200 rounded hover:bg-purple-50 disabled:opacity-50"
                >
                  迁移
                </button>
              </>
            )}
          </div>
        )}
      </div>

      {/* Batch delete confirmation modal */}
      {showDeleteConfirm && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-lg shadow-xl p-6 w-full max-w-md">
            <h3 className="text-lg font-medium mb-2">确认批量删除</h3>
            <p className="text-sm text-gray-600">
              你确定要删除选中的{" "}
              <span className="font-medium text-red-600">{selectedIds.size}</span>{" "}
              条资料及其所有关联数据吗？此操作不可撤销。
            </p>
            <div className="flex justify-end gap-2 mt-6">
              <button
                onClick={() => setShowDeleteConfirm(false)}
                className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50"
              >
                取消
              </button>
              <button
                onClick={handleBatchDelete}
                disabled={deleteSource.isPending}
                className="px-3 py-1.5 text-sm bg-red-600 text-white rounded hover:bg-red-700 disabled:opacity-50"
              >
                {deleteSource.isPending ? "删除中..." : "确认删除"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Sources list */}
      {sorted.length === 0 ? (
        <div className="bg-white rounded-lg border px-6 py-8 text-center text-gray-400 text-sm">
          {typeFilter || statusFilter ? "无匹配的资料" : "暂无资料"}
        </div>
      ) : (
        <div className="bg-white rounded-lg border divide-y">
          {sorted.map((s) => (
            <div
              key={s.id}
              className={`flex items-center justify-between px-6 py-3 hover:bg-gray-50 ${
                batchMode && selectedIds.has(s.id) ? "bg-blue-50" : ""
              }`}
            >
              {batchMode && (
                <input
                  type="checkbox"
                  checked={selectedIds.has(s.id)}
                  onChange={() => toggleSelect(s.id)}
                  className="mr-3 shrink-0"
                />
              )}
              <Link
                to={`/sources/${s.id}`}
                className="min-w-0 flex-1"
                onClick={(e) => {
                  if (batchMode) {
                    e.preventDefault();
                    toggleSelect(s.id);
                  }
                }}
              >
                <p className="text-sm font-medium text-blue-600 truncate">
                  {s.title || s.url || "(无标题)"}
                </p>
                <p className="text-xs text-gray-400 mt-0.5 truncate">{s.url}</p>
              </Link>
              <StatusBadge status={s.status} />
            </div>
          ))}
        </div>
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-2 mt-4">
          <button
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
            className="px-3 py-1 text-sm border rounded hover:bg-gray-50 disabled:opacity-30"
          >
            ← 上一页
          </button>
          <span className="text-sm text-gray-500">
            {page} / {totalPages}
          </span>
          <button
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={page >= totalPages}
            className="px-3 py-1 text-sm border rounded hover:bg-gray-50 disabled:opacity-30"
          >
            下一页 →
          </button>
        </div>
      )}
    </div>
  );
}
