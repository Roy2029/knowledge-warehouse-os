import { useState } from "react";
import { Link } from "react-router-dom";
import { useCollections, useTopics, useClusterCollection, useUpdateTopic, useMergeTopic, useDeleteTopic, useTopicSources, useRemoveTopicSources, useMoveTopicSources } from "../api/hooks";
import type { Topic } from "../api/types";

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  candidate: { label: "候选", color: "bg-yellow-100 text-yellow-700" },
  accepted: { label: "已接受", color: "bg-green-100 text-green-700" },
  ignored: { label: "已忽略", color: "bg-gray-100 text-gray-500" },
};

export default function TopicsPage() {
  const { data: collections } = useCollections();
  const [selectedCollectionId, setSelectedCollectionId] = useState<string>("");
  const [algorithm, setAlgorithm] = useState<"kmeans" | "hdbscan">("kmeans");
  const [nClusters, setNClusters] = useState("");
  const [minClusterSize, setMinClusterSize] = useState("5");

  const { data: topics, isLoading } = useTopics(selectedCollectionId);
  const clusterMutation = useClusterCollection();
  const updateTopic = useUpdateTopic();
  const mergeTopic = useMergeTopic();
  const deleteTopic = useDeleteTopic();

  // Merge UI state
  const [mergeSource, setMergeSource] = useState<string | null>(null);
  const [mergeTarget, setMergeTarget] = useState("");
  const [renameId, setRenameId] = useState<string | null>(null);
  const [renameName, setRenameName] = useState("");

  const handleCluster = () => {
    if (!selectedCollectionId) return;
    const data: Record<string, unknown> = { algorithm };
    if (algorithm === "kmeans" && nClusters) {
      data.n_clusters = parseInt(nClusters);
    }
    if (algorithm === "hdbscan") {
      data.min_cluster_size = parseInt(minClusterSize) || 5;
    }
    clusterMutation.mutate({ id: selectedCollectionId, data });
  };

  const handleAccept = (id: string) => updateTopic.mutate({ id, status: "accepted" });
  const handleIgnore = (id: string) => updateTopic.mutate({ id, status: "ignored" });

  const handleRename = (id: string) => {
    if (!renameName.trim()) return;
    updateTopic.mutate({ id, name: renameName.trim() });
    setRenameId(null);
    setRenameName("");
  };

  const handleMerge = (sourceId: string) => {
    if (!mergeTarget) return;
    mergeTopic.mutate({ id: sourceId, targetTopicId: mergeTarget });
    setMergeSource(null);
    setMergeTarget("");
  };

  const selectedCollection = collections?.find((c) => c.id === selectedCollectionId);

  return (
    <div>
      <h1 className="text-2xl font-bold mb-6">Topics</h1>

      {/* Collection Selector */}
      <div className="bg-white rounded-lg border p-4 mb-6">
        <div className="flex items-end gap-4 flex-wrap">
          <div className="flex-1 min-w-[200px]">
            <label className="block text-xs text-gray-500 mb-1">选择收藏夹</label>
            <select
              value={selectedCollectionId}
              onChange={(e) => setSelectedCollectionId(e.target.value)}
              className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value="">-- 选择收藏夹 --</option>
              {(collections || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.source_count} 条资料)
                </option>
              ))}
            </select>
          </div>

          {selectedCollectionId && (
            <>
              <div>
                <label className="block text-xs text-gray-500 mb-1">算法</label>
                <select
                  value={algorithm}
                  onChange={(e) => setAlgorithm(e.target.value as "kmeans" | "hdbscan")}
                  className="px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <option value="kmeans">KMeans</option>
                  <option value="hdbscan">HDBSCAN</option>
                </select>
              </div>

              {algorithm === "kmeans" ? (
                <div>
                  <label className="block text-xs text-gray-500 mb-1">聚类数（可选）</label>
                  <input
                    type="number"
                    value={nClusters}
                    onChange={(e) => setNClusters(e.target.value)}
                    placeholder="自动"
                    min={2}
                    max={100}
                    className="w-20 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              ) : (
                <div>
                  <label className="block text-xs text-gray-500 mb-1">最小 cluster 大小</label>
                  <input
                    type="number"
                    value={minClusterSize}
                    onChange={(e) => setMinClusterSize(e.target.value)}
                    min={2}
                    max={100}
                    className="w-20 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              )}

              <button
                onClick={handleCluster}
                disabled={clusterMutation.isPending}
                className="px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-md hover:bg-blue-700 disabled:opacity-50"
              >
                {clusterMutation.isPending ? "聚类中..." : "发现主题"}
              </button>
            </>
          )}
        </div>
      </div>

      {/* Cluster Result */}
      {clusterMutation.isError && (
        <div className="bg-red-50 border border-red-200 text-red-700 rounded-lg p-4 mb-6 text-sm">
          {(clusterMutation.error as Error).message}
        </div>
      )}

      {clusterMutation.isSuccess && clusterMutation.data && (
        <div className="bg-green-50 border border-green-200 text-green-700 rounded-lg p-4 mb-6 text-sm">
          发现 {clusterMutation.data.topics.length} 个主题
          {clusterMutation.data.noise_count > 0 &&
            `，${clusterMutation.data.noise_count} 个文档未归类（noise）`}
        </div>
      )}

      {/* Topic List */}
      {!selectedCollectionId ? (
        <div className="text-center py-16 text-gray-400">
          选择一个收藏夹，然后点击"发现主题"
        </div>
      ) : isLoading ? (
        <div className="text-center py-16 text-gray-400">加载中...</div>
      ) : topics?.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          {selectedCollection
            ? `"${selectedCollection.name}" 暂无主题，点击"发现主题"自动聚类`
            : "暂无主题"}
        </div>
      ) : (
        <div className="grid gap-3">
          {(topics || []).map((topic) => (
            <TopicCard
              key={topic.id}
              topic={topic}
              topics={topics || []}
              onAccept={handleAccept}
              onIgnore={handleIgnore}
              onDelete={(id) => deleteTopic.mutate(id)}
              renameId={renameId}
              renameName={renameName}
              onStartRename={(id, name) => {
                setRenameId(id);
                setRenameName(name);
              }}
              onRenameChange={setRenameName}
              onRenameSubmit={handleRename}
              onCancelRename={() => setRenameId(null)}
              mergeSource={mergeSource}
              mergeTarget={mergeTarget}
              onStartMerge={(id) => setMergeSource(id)}
              onMergeTargetChange={setMergeTarget}
              onMergeSubmit={handleMerge}
              onCancelMerge={() => { setMergeSource(null); setMergeTarget(""); }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

// ---- TopicCard sub-component ----

function TopicCard({
  topic,
  topics,
  onAccept,
  onIgnore,
  onDelete,
  renameId,
  renameName,
  onStartRename,
  onRenameChange,
  onRenameSubmit,
  onCancelRename,
  mergeSource,
  mergeTarget,
  onStartMerge,
  onMergeTargetChange,
  onMergeSubmit,
  onCancelMerge,
}: {
  topic: Topic;
  topics: Topic[];
  onAccept: (id: string) => void;
  onIgnore: (id: string) => void;
  onDelete: (id: string) => void;
  renameId: string | null;
  renameName: string;
  onStartRename: (id: string, name: string) => void;
  onRenameChange: (v: string) => void;
  onRenameSubmit: (id: string) => void;
  onCancelRename: () => void;
  mergeSource: string | null;
  mergeTarget: string;
  onStartMerge: (id: string) => void;
  onMergeTargetChange: (v: string) => void;
  onMergeSubmit: (id: string) => void;
  onCancelMerge: () => void;
}) {
  const statusInfo = STATUS_LABELS[topic.status] || STATUS_LABELS.candidate;
  const isCandidate = topic.status === "candidate";
  const isAccepted = topic.status === "accepted";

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

  const otherTopics = (topics || []).filter(
    (t) => t.id !== topic.id && t.status !== "ignored"
  );

  return (
    <div className={`bg-white rounded-lg border p-5 ${isAccepted ? "border-green-200" : ""}`}>
      <div className="flex items-start justify-between gap-4">
        <div className="flex-1 min-w-0">
          {/* Header */}
          <div className="flex items-center gap-2 mb-1">
            <button
              onClick={() => setExpanded(!expanded)}
              className="text-xs text-gray-400 hover:text-gray-600"
            >
              {expanded ? "▼" : "▶"}
            </button>
            {renameId === topic.id ? (
              <input
                type="text"
                value={renameName}
                onChange={(e) => onRenameChange(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") onRenameSubmit(topic.id);
                  if (e.key === "Escape") onCancelRename();
                }}
                className="flex-1 px-2 py-1 border rounded text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                autoFocus
              />
            ) : (
              <h3 className="text-sm font-medium">{topic.name}</h3>
            )}
            <span className={`text-xs px-2 py-0.5 rounded ${statusInfo.color}`}>
              {statusInfo.label}
            </span>
            <span className="text-xs text-gray-400">
              {topic.document_count} 篇文档
            </span>
          </div>

          {topic.description && (
            <p className="text-xs text-gray-400 mt-1">{topic.description}</p>
          )}
        </div>

        {/* Actions */}
        <div className="flex items-center gap-2 shrink-0">
          {isCandidate && (
            <>
              <button
                onClick={() => onAccept(topic.id)}
                className="px-2 py-1 text-xs bg-green-600 text-white rounded hover:bg-green-700"
              >
                接受
              </button>
              <button
                onClick={() => onIgnore(topic.id)}
                className="px-2 py-1 text-xs bg-gray-400 text-white rounded hover:bg-gray-500"
              >
                忽略
              </button>
              <button
                onClick={() => onDelete(topic.id)}
                className="px-2 py-1 text-xs text-red-600 hover:bg-red-50 rounded"
              >
                删除
              </button>
            </>
          )}
          {isAccepted && (
            <>
              {renameId === topic.id ? (
                <>
                  <button
                    onClick={() => onRenameSubmit(topic.id)}
                    className="px-2 py-1 text-xs bg-blue-600 text-white rounded hover:bg-blue-700"
                  >
                    确定
                  </button>
                  <button
                    onClick={onCancelRename}
                    className="px-2 py-1 text-xs text-gray-500 hover:bg-gray-100 rounded"
                  >
                    取消
                  </button>
                </>
              ) : (
                <button
                  onClick={() => onStartRename(topic.id, topic.name)}
                  className="px-2 py-1 text-xs text-blue-600 hover:bg-blue-50 rounded"
                >
                  重命名
                </button>
              )}

              {mergeSource === topic.id ? (
                <div className="flex items-center gap-1">
                  <select
                    value={mergeTarget}
                    onChange={(e) => onMergeTargetChange(e.target.value)}
                    className="w-32 px-2 py-1 border rounded text-xs focus:outline-none"
                  >
                    <option value="">合并到...</option>
                    {topics
                      .filter((t) => t.id !== topic.id && t.status === "accepted")
                      .map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                  </select>
                  <button
                    onClick={() => onMergeSubmit(topic.id)}
                    disabled={!mergeTarget}
                    className="px-2 py-1 text-xs bg-purple-600 text-white rounded hover:bg-purple-700 disabled:opacity-50"
                  >
                    合并
                  </button>
                  <button
                    onClick={onCancelMerge}
                    className="px-2 py-1 text-xs text-gray-500 hover:bg-gray-100 rounded"
                  >
                    ✕
                  </button>
                </div>
              ) : (
                <button
                  onClick={() => onStartMerge(topic.id)}
                  className="px-2 py-1 text-xs text-purple-600 hover:bg-purple-50 rounded"
                >
                  合并
                </button>
              )}
            </>
          )}
        </div>
      </div>

      {/* Expandable source list */}
      {expanded && (
        <div className="mt-3 border-t pt-3">
          {sourcesLoading ? (
            <p className="text-xs text-gray-400">加载中...</p>
          ) : !sources || sources.length === 0 ? (
            <p className="text-xs text-gray-400">暂无关联资料</p>
          ) : (
            <>
              <div className="max-h-48 overflow-y-auto space-y-1 mb-2">
                {sources.map((s) => (
                  <label
                    key={s.id}
                    className="flex items-center gap-2 px-2 py-1 text-xs hover:bg-purple-50 cursor-pointer rounded"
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
              <div className="flex flex-wrap items-center gap-1 text-xs border-t pt-2">
                <button onClick={selectAll} className="text-blue-600 hover:underline">全选</button>
                <button onClick={() => setSelectedIds(new Set())} className="text-gray-400 hover:underline">取消</button>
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
                    <option key={ot.id} value={ot.id}>{ot.name}</option>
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
