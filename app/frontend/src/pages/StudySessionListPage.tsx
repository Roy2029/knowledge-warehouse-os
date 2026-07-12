import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useStudySessions, useCreateStudySession, useDeleteStudySession, useTopics, useCollections, useSources } from "../api/hooks";
import type { StudySession } from "../api/types";

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  planning: { label: "规划中", color: "bg-blue-100 text-blue-700" },
  active: { label: "进行中", color: "bg-green-100 text-green-700" },
  synthesizing: { label: "总结中", color: "bg-purple-100 text-purple-700" },
  completed: { label: "已完成", color: "bg-gray-100 text-gray-600" },
  archived: { label: "已归档", color: "bg-gray-100 text-gray-400" },
};

const FILTER_OPTIONS = [
  { value: "", label: "全部" },
  { value: "planning", label: "规划中" },
  { value: "active", label: "进行中" },
  { value: "synthesizing", label: "总结中" },
  { value: "completed", label: "已完成" },
];

export default function StudySessionListPage() {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [selectedTopicIds, setSelectedTopicIds] = useState<string[]>([]);
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const [selectedCollectionIds, setSelectedCollectionIds] = useState<string[]>([]);
  const [docSearchTerm, setDocSearchTerm] = useState("");

  const { data: sessions, isLoading } = useStudySessions(statusFilter || undefined);
  const { data: collections } = useCollections();
  const { data: allSources } = useSources({ status: "ready" });
  const createSession = useCreateStudySession();
  const deleteSession = useDeleteStudySession();

  // Load topics from selected collection for the create form
  const [topicCollectionId, setTopicCollectionId] = useState("");
  const { data: topics } = useTopics(topicCollectionId);

  const handleCreate = () => {
    if (!name.trim()) return;
    createSession.mutate(
      {
        name: name.trim(),
        goal: goal.trim() || undefined,
        topic_ids: selectedTopicIds.length > 0 ? selectedTopicIds : undefined,
        source_ids: selectedSourceIds.length > 0 ? selectedSourceIds : undefined,
        collection_ids: selectedCollectionIds.length > 0 ? selectedCollectionIds : undefined,
      },
      {
        onSuccess: (data) => {
          setShowCreate(false);
          setName("");
          setGoal("");
          setSelectedTopicIds([]);
          setSelectedSourceIds([]);
          setSelectedCollectionIds([]);
          setDocSearchTerm("");
          setTopicCollectionId("");
          navigate(`/study/${data.id}`);
        },
      }
    );
  };

  const toggleTopic = (id: string) => {
    setSelectedTopicIds((prev) =>
      prev.includes(id) ? prev.filter((t) => t !== id) : [...prev, id]
    );
  };

  const toggleSource = (id: string) => {
    setSelectedSourceIds((prev) =>
      prev.includes(id) ? prev.filter((d) => d !== id) : [...prev, id]
    );
  };

  const toggleCollection = (id: string) => {
    setSelectedCollectionIds((prev) =>
      prev.includes(id) ? prev.filter((c) => c !== id) : [...prev, id]
    );
  };

  const filteredSources = allSources?.items?.filter((s) => {
    if (!docSearchTerm) return true;
    const term = docSearchTerm.toLowerCase();
    return (
      (s.title && s.title.toLowerCase().includes(term)) ||
      (s.url && s.url.toLowerCase().includes(term))
    );
  });

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Study</h1>
        <button
          onClick={() => setShowCreate(true)}
          className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm font-medium"
        >
          + 新学习项目
        </button>
      </div>

      {/* 筛选按钮 */}
      <div className="flex gap-2 mb-6">
        {FILTER_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            onClick={() => setStatusFilter(opt.value)}
            className={`px-3 py-1 text-sm rounded-full transition-colors ${
              statusFilter === opt.value
                ? "bg-blue-600 text-white"
                : "bg-gray-100 text-gray-600 hover:bg-gray-200"
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {/* 创建表单 */}
      {showCreate && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl p-6 w-full max-w-lg">
            <h2 className="text-lg font-bold mb-4">创建学习项目</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">名称 *</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  placeholder="例如：Agent Memory 研究"
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">目标</label>
                <textarea
                  value={goal}
                  onChange={(e) => setGoal(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  rows={2}
                  placeholder="你想通过这次学习达成什么？"
                />
              </div>
              {/* 选择 Collection 级别 */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  基于 Collection（可选，导入整个 Collection 的所有文档）
                </label>
                {collections && collections.length > 0 ? (
                  <div className="max-h-32 overflow-y-auto border rounded-lg p-2 space-y-1">
                    {collections.map((c) => (
                      <label key={c.id} className="flex items-center gap-2 text-sm cursor-pointer hover:bg-gray-50 px-1 py-0.5 rounded">
                        <input
                          type="checkbox"
                          checked={selectedCollectionIds.includes(c.id)}
                          onChange={() => toggleCollection(c.id)}
                        />
                        <span>{c.name}</span>
                        <span className="text-xs text-gray-400">({c.source_count} 资料)</span>
                      </label>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-gray-400">暂无 Collection</p>
                )}
              </div>

              {/* 选择 Topic 级别 */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  关联 Topic（可选，选择特定 Topic 关联其文档）
                </label>
                <select
                  value={topicCollectionId}
                  onChange={(e) => setTopicCollectionId(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm mb-2"
                >
                  <option value="">选择 Collection 以查看其 Topic</option>
                  {collections?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                {topics && topics.length > 0 && (
                  <div className="max-h-32 overflow-y-auto border rounded-lg p-2 space-y-1">
                    {topics.map((t) => (
                      <label key={t.id} className="flex items-center gap-2 text-sm cursor-pointer hover:bg-gray-50 px-1 py-0.5 rounded">
                        <input
                          type="checkbox"
                          checked={selectedTopicIds.includes(t.id)}
                          onChange={() => toggleTopic(t.id)}
                        />
                        {t.name} ({t.document_count} 文档)
                      </label>
                    ))}
                  </div>
                )}
              </div>

              {/* 直接添加 Source */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  直接添加 Source（可选，{selectedSourceIds.length} 个已选）
                </label>
                <input
                  value={docSearchTerm}
                  onChange={(e) => setDocSearchTerm(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm mb-2"
                  placeholder="搜索 Source（按标题或URL过滤）..."
                />
                {filteredSources && filteredSources.length > 0 && (
                  <div className="max-h-40 overflow-y-auto border rounded-lg p-2 space-y-1">
                    {filteredSources.slice(0, 30).map((s) => (
                      <label
                        key={s.id}
                        className="flex items-center gap-2 text-sm cursor-pointer hover:bg-gray-50 px-1 py-0.5 rounded"
                      >
                        <input
                          type="checkbox"
                          checked={selectedSourceIds.includes(s.id)}
                          onChange={() => toggleSource(s.id)}
                        />
                        <span className="truncate">{s.title || s.url}</span>
                        <span className="text-xs text-gray-400 shrink-0">{s.status}</span>
                      </label>
                    ))}
                    {filteredSources.length > 30 && (
                      <p className="text-xs text-gray-400">...还有 {filteredSources.length - 30} 条</p>
                    )}
                  </div>
                )}
                {docSearchTerm && filteredSources?.length === 0 && (
                  <p className="text-xs text-gray-400">无匹配 Source</p>
                )}
              </div>
            </div>
            <div className="flex justify-end gap-2 mt-6">
              <button
                onClick={() => setShowCreate(false)}
                className="px-4 py-2 text-sm text-gray-600 hover:bg-gray-100 rounded-lg"
              >
                取消
              </button>
              <button
                onClick={handleCreate}
                disabled={!name.trim() || createSession.isPending}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm disabled:opacity-50"
              >
                {createSession.isPending ? "创建中..." : "创建"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 列表 */}
      {isLoading ? (
        <div className="text-gray-400 text-sm py-8 text-center">加载中...</div>
      ) : !sessions || sessions.length === 0 ? (
        <div className="text-center py-16">
          <p className="text-gray-500 mb-4">还没有学习项目</p>
          <p className="text-gray-400 text-sm">
            创建你的第一个学习项目，开始围绕 Topic 进行深度研究。
          </p>
        </div>
      ) : (
        <div className="grid gap-4">
          {sessions.map((s) => (
            <SessionCard
              key={s.id}
              session={s}
              onClick={() => navigate(`/study/${s.id}`)}
              onDelete={() => {
                const extra = s.status !== "planning" && s.note_count > 0
                  ? `该 Session 有 ${s.note_count} 条 Notes，删除后不可恢复。\n\n`
                  : "";
                if (confirm(extra + "确定删除此学习项目？")) {
                  deleteSession.mutate(s.id);
                }
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function SessionCard({
  session,
  onClick,
  onDelete,
}: {
  session: StudySession;
  onClick: () => void;
  onDelete: () => void;
}) {
  const st = STATUS_LABELS[session.status] || {
    label: session.status,
    color: "bg-gray-100 text-gray-600",
  };

  return (
    <div
      onClick={onClick}
      className="border rounded-xl p-5 hover:border-blue-300 hover:shadow-sm cursor-pointer transition-all"
    >
      <div className="flex items-start justify-between">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <h3 className="text-base font-semibold truncate">{session.name}</h3>
            <span className={`text-xs px-2 py-0.5 rounded-full whitespace-nowrap ${st.color}`}>
              {st.label}
            </span>
          </div>
          {session.goal && (
            <p className="text-sm text-gray-500 line-clamp-2 mb-2">{session.goal}</p>
          )}
          <div className="flex gap-4 text-xs text-gray-400">
            <span>{session.topic_count} Topic</span>
            <span>{session.document_count} 文档</span>
            <span>{session.note_count} Note</span>
            <span>{new Date(session.created_at).toLocaleDateString("zh-CN")}</span>
          </div>
        </div>
        <button
          onClick={(e) => {
            e.stopPropagation();
            onDelete();
          }}
          className="text-gray-300 hover:text-red-500 text-sm shrink-0 ml-2"
          title="删除"
        >
          ✕
        </button>
      </div>
    </div>
  );
}
