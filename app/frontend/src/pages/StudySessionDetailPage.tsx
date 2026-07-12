import { useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import {
  useStudySession,
  useUpdateStudySession,
  useGenerateReadingMap,
  useNotes,
  useCreateNote,
  useUpdateNote,
  useDeleteNote,
  useAskQuestion,
  useGenerateSynthesis,
  useGenerateSessionWikiPatches,
  useAddSessionDocuments,
  useRemoveSessionDocument,
  useSources,
  useHealth,
} from "../api/hooks";
import type { EvidenceRef, KnowledgeNote } from "../api/types";

type Tab = "overview" | "reading-map" | "qa" | "notes";

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  planning: { label: "规划中", color: "bg-blue-100 text-blue-700" },
  active: { label: "进行中", color: "bg-green-100 text-green-700" },
  synthesizing: { label: "总结中", color: "bg-purple-100 text-purple-700" },
  completed: { label: "已完成", color: "bg-gray-100 text-gray-600" },
  archived: { label: "已归档", color: "bg-gray-100 text-gray-400" },
};

const NOTE_STATUS_LABELS: Record<string, { label: string; color: string }> = {
  draft: { label: "草稿", color: "bg-yellow-100 text-yellow-700" },
  accepted: { label: "已确认", color: "bg-green-100 text-green-700" },
  rejected: { label: "已拒绝", color: "bg-red-100 text-red-500" },
  merged: { label: "已合并", color: "bg-blue-100 text-blue-700" },
};

export default function StudySessionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>("overview");

  const { data: session, isLoading, refetch } = useStudySession(id);
  const updateSession = useUpdateStudySession();
  const readingMap = useGenerateReadingMap();
  const synthesis = useGenerateSynthesis();
  const generateWiki = useGenerateSessionWikiPatches();
  const askQA = useAskQuestion();
  const { data: notes, isLoading: notesLoading } = useNotes(id || "");
  const createNote = useCreateNote();
  const updateNote = useUpdateNote();
  const deleteNote = useDeleteNote();
  const addDocs = useAddSessionDocuments();
  const removeDoc = useRemoveSessionDocument();

  // Document management state
  const [showDocManager, setShowDocManager] = useState(false);
  const [docSearchTerm, setDocSearchTerm] = useState("");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const { data: allSourcesData } = useSources({ status: "ready" });
  const { data: health } = useHealth();

  // Note form state
  const [showNoteForm, setShowNoteForm] = useState(false);
  const [noteTitle, setNoteTitle] = useState("");
  const [noteClaim, setNoteClaim] = useState("");
  const [noteSummary, setNoteSummary] = useState("");
  const [noteConfidence, setNoteConfidence] = useState(0.5);

  // QA state
  const [question, setQuestion] = useState("");
  const [qaResult, setQaResult] = useState<{ answer: string; evidence_refs: EvidenceRef[] } | null>(null);
  const [qaLoading, setQaLoading] = useState(false);
  const [qaError, setQaError] = useState<string | null>(null);

  if (isLoading) {
    return <div className="text-gray-400 text-sm py-8 text-center">加载中...</div>;
  }
  if (!session) {
    return <div className="text-red-500 text-sm py-8 text-center">Session 不存在</div>;
  }

  const st = STATUS_LABELS[session.status] || { label: session.status, color: "" };

  const availableTransitions: string[] = [];
  if (session.status === "planning") availableTransitions.push("active");
  if (session.status === "active") availableTransitions.push("synthesizing", "completed");
  if (session.status === "synthesizing") availableTransitions.push("completed");

  const handleStatusChange = (newStatus: string) => {
    updateSession.mutate({ id: id!, status: newStatus }, { onSuccess: () => refetch() });
  };

  const handleGenerateReadingMap = () => {
    readingMap.mutate(id!, { onSuccess: () => refetch() });
  };

  const handleGenerateSynthesis = () => {
    synthesis.mutate(id!, { onSuccess: () => refetch() });
  };

  const handleAsk = () => {
    if (!question.trim()) return;
    setQaLoading(true);
    setQaError(null);
    setQaResult(null);  // 清空上次结果，让用户知道正在处理
    askQA.mutate(
      { id: id!, question: question.trim() },
      {
        onSuccess: (data) => {
          setQaResult(data);
          setQaLoading(false);
        },
        onError: (err) => {
          setQaError(err instanceof Error ? err.message : "问答请求失败，请检查 LLM 配置");
          setQaLoading(false);
        },
      }
    );
  };

  const handleCreateNote = () => {
    if (!noteTitle.trim() || !noteClaim.trim()) return;
    createNote.mutate(
      {
        sessionId: id!,
        title: noteTitle.trim(),
        claim: noteClaim.trim(),
        summary: noteSummary.trim() || undefined,
        confidence: noteConfidence,
      },
      {
        onSuccess: () => {
          setShowNoteForm(false);
          setNoteTitle("");
          setNoteClaim("");
          setNoteSummary("");
          setNoteConfidence(0.5);
        },
      }
    );
  };

  const handleAddDocs = () => {
    if (selectedDocIds.length === 0) return;
    addDocs.mutate(
      { sessionId: id!, sourceIds: selectedDocIds },
      {
        onSuccess: () => {
          setSelectedDocIds([]);
          setDocSearchTerm("");
          refetch();
        },
      }
    );
  };

  const handleRemoveDoc = (docId: string) => {
    removeDoc.mutate(
      { sessionId: id!, documentId: docId },
      { onSuccess: () => refetch() }
    );
  };

  const allSources = allSourcesData?.items || [];
  const searchResults = allSources.filter((s) => {
    if (!docSearchTerm) return true;
    const term = docSearchTerm.toLowerCase();
    return (
      (s.title && s.title.toLowerCase().includes(term)) ||
      (s.url && s.url.toLowerCase().includes(term))
    );
  });

  return (
    <div>
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <button
            onClick={() => navigate("/study")}
            className="text-sm text-blue-600 hover:underline mb-1"
          >
            ← 返回列表
          </button>
          <h1 className="text-2xl font-bold">{session.name}</h1>
          {session.goal && <p className="text-gray-500 mt-1">{session.goal}</p>}
        </div>
        <span className={`text-xs px-2 py-1 rounded-full ${st.color}`}>{st.label}</span>
      </div>

      {/* Tabs */}
      <div className="flex gap-0 border-b mb-6">
        {[
          { key: "overview" as Tab, label: "概览" },
          { key: "reading-map" as Tab, label: "阅读地图" },
          { key: "qa" as Tab, label: "问答" },
          { key: "notes" as Tab, label: `Notes (${session.note_count})` },
        ].map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
              tab === t.key
                ? "border-blue-600 text-blue-600"
                : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {tab === "overview" && (
        <div className="space-y-6">
          {/* 状态管理 */}
          <div>
            <h3 className="text-sm font-medium text-gray-700 mb-2">状态管理</h3>
            <div className="flex gap-2">
              {availableTransitions.map((ts) => (
                <button
                  key={ts}
                  onClick={() => handleStatusChange(ts)}
                  disabled={updateSession.isPending}
                  className="px-3 py-1.5 text-sm bg-blue-50 text-blue-700 rounded-lg hover:bg-blue-100 disabled:opacity-50"
                >
                  {ts === "active" ? "开始学习" : ts === "synthesizing" ? "开始总结" : ts === "completed" ? "标记完成" : ts}
                </button>
              ))}
              {session.status !== "archived" && (
                <button
                  onClick={() => handleStatusChange("archived")}
                  className="px-3 py-1.5 text-sm bg-gray-50 text-gray-500 rounded-lg hover:bg-gray-100"
                >
                  归档
                </button>
              )}
            </div>
          </div>

          {/* 关联 Topic */}
          <div>
            <h3 className="text-sm font-medium text-gray-700 mb-2">
              关联 Topic ({session.topics.length})
            </h3>
            <div className="space-y-2">
              {session.topics.map((t) => (
                <Link
                  key={t.id}
                  to={`/topics`}
                  className="block border rounded-lg px-4 py-2 hover:border-blue-300 text-sm"
                >
                  <span className="font-medium">{t.name}</span>
                  <span className="text-gray-400 ml-2">{t.document_count} 文档</span>
                </Link>
              ))}
            </div>
          </div>

          {/* 关联 Document */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-sm font-medium text-gray-700">
                关联文档 ({session.documents.length})
              </h3>
              <button
                onClick={() => setShowDocManager(true)}
                className="px-2 py-1 text-xs border border-gray-300 rounded hover:bg-gray-50"
              >
                管理文档
              </button>
            </div>
            {session.documents.length > 0 ? (
              <div className="space-y-1">
                {session.documents.slice(0, 10).map((d) => (
                  <Link
                    key={d.id}
                    to={`/documents/${d.id}`}
                    className="block text-sm text-blue-600 hover:underline"
                  >
                    {d.title || "未命名"} {d.source_title && `(${d.source_title})`}
                  </Link>
                ))}
                {session.documents.length > 10 && (
                  <p className="text-xs text-gray-400">...还有 {session.documents.length - 10} 个</p>
                )}
              </div>
            ) : (
              <p className="text-xs text-gray-400">暂无直接关联文档</p>
            )}
          </div>

          {/* Synthesis */}
          {session.synthesis && (
            <div>
              <h3 className="text-sm font-medium text-gray-700 mb-2">阶段总结</h3>
              <div className="border rounded-lg p-4 bg-gray-50 prose prose-sm max-w-none">
                <pre className="whitespace-pre-wrap font-sans text-sm">{session.synthesis}</pre>
              </div>
            </div>
          )}

          {/* LLM 状态提示 */}
          {health && !health.llm_configured && (
            <div className="bg-yellow-50 border border-yellow-200 rounded-lg px-4 py-2 text-sm text-yellow-700">
              ⚠️ LLM 未配置（缺少 API Key），AI 功能（阅读地图、总结、Wiki 生成）将无法使用。
              请在 <code className="bg-yellow-100 px-1 rounded">.env</code> 中设置{' '}
              <code className="bg-yellow-100 px-1 rounded">RESEARCH_OS_LLM_API_KEY</code>。
            </div>
          )}

          {/* 快捷操作 */}
          <div className="flex gap-3 pt-2">
            <button
              onClick={handleGenerateReadingMap}
              disabled={readingMap.isPending}
              className="px-3 py-2 text-sm bg-purple-50 text-purple-700 rounded-lg hover:bg-purple-100 disabled:opacity-50"
            >
              {session.reading_map ? "重新生成阅读地图" : "生成阅读地图"}
            </button>
            <button
              onClick={handleGenerateSynthesis}
              disabled={synthesis.isPending}
              className="px-3 py-2 text-sm bg-orange-50 text-orange-700 rounded-lg hover:bg-orange-100 disabled:opacity-50"
            >
              {session.synthesis ? "重新生成总结" : "生成阶段总结"}
            </button>
            <button
              onClick={() => {
                generateWiki.mutate(id!, {
                  onSuccess: (data) => {
                    alert(
                      `${data.patch_count} 个 Wiki Patch 已生成！\n\n前往 Wiki Patches 页面查看和处理。`
                    );
                  },
                });
              }}
              disabled={generateWiki.isPending}
              className="px-3 py-2 text-sm bg-green-50 text-green-700 rounded-lg hover:bg-green-100 disabled:opacity-50"
            >
              {generateWiki.isPending ? "生成中..." : "生成 Wiki 草稿"}
            </button>
          </div>
          {generateWiki.isSuccess && generateWiki.data && (
            <div className="flex items-center gap-2 text-sm text-green-700 bg-green-50 rounded-lg px-4 py-2">
              <span>{generateWiki.data.patch_count} 个 Patch 已生成</span>
              <Link
                to="/wiki"
                className="text-blue-600 hover:underline font-medium"
              >
                查看 Wiki →
              </Link>
            </div>
          )}
        </div>
      )}

      {tab === "reading-map" && (
        <div className="space-y-6">
          {readingMap.isPending && (
            <div className="text-blue-600 text-sm">正在生成阅读地图...</div>
          )}
          {!session.reading_map && !readingMap.isPending && (
            <div className="text-center py-12">
              <p className="text-gray-500 mb-4">尚未生成阅读地图</p>
              <button
                onClick={handleGenerateReadingMap}
                className="px-4 py-2 bg-purple-600 text-white rounded-lg hover:bg-purple-700 text-sm"
              >
                生成阅读地图
              </button>
            </div>
          )}
          {session.reading_map && (
            <>
              {/* 阅读路线 */}
              {session.reading_map.reading_order &&
                session.reading_map.reading_order.length > 0 && (
                  <div>
                    <h3 className="text-base font-semibold mb-3">推荐阅读路线</h3>
                    <div className="space-y-2">
                      {session.reading_map.reading_order.map((item, i) => (
                        <div
                          key={i}
                          className="border rounded-lg p-4 flex items-start gap-3"
                        >
                          <span className="text-lg font-bold text-purple-500 shrink-0 w-6">
                            {item.priority}
                          </span>
                          <div>
                            <p className="font-medium text-sm">{item.title}</p>
                            <p className="text-xs text-gray-500 mt-0.5">{item.reason}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

              {/* 核心概念 */}
              {session.reading_map.core_concepts &&
                session.reading_map.core_concepts.length > 0 && (
                  <div>
                    <h3 className="text-base font-semibold mb-3">核心概念</h3>
                    <div className="grid gap-3 sm:grid-cols-2">
                      {session.reading_map.core_concepts.map((c, i) => (
                        <div key={i} className="border rounded-lg p-4">
                          <p className="font-medium text-sm">{c.name}</p>
                          <p className="text-xs text-gray-500 mt-1">{c.description}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

              {session.reading_map.suggested_approach && (
                <div className="bg-purple-50 rounded-lg p-4">
                  <h3 className="text-sm font-semibold text-purple-700 mb-1">学习建议</h3>
                  <p className="text-sm text-purple-600">
                    {session.reading_map.suggested_approach}
                  </p>
                </div>
              )}

              <button
                onClick={handleGenerateReadingMap}
                disabled={readingMap.isPending}
                className="text-sm text-blue-600 hover:underline"
              >
                重新生成
              </button>
            </>
          )}
        </div>
      )}

      {tab === "qa" && (
        <div className="space-y-6">
          <div className="flex gap-2">
            <input
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleAsk()}
              placeholder="输入你的问题..."
              className="flex-1 border rounded-lg px-4 py-2 text-sm"
            />
            <button
              onClick={handleAsk}
              disabled={qaLoading || !question.trim()}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm disabled:opacity-50"
            >
              {qaLoading ? "思考中..." : "提问"}
            </button>
          </div>

          {qaError && (
            <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">
              {qaError}
            </div>
          )}
          {qaResult && (
            <div className="border rounded-xl p-5">
              <div className="prose prose-sm max-w-none mb-4">
                <pre className="whitespace-pre-wrap font-sans text-sm">{qaResult.answer}</pre>
              </div>
              {qaResult.evidence_refs && qaResult.evidence_refs.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold text-gray-500 mb-2">证据引用</h4>
                  <div className="space-y-1">
                    {qaResult.evidence_refs.map((ref, i) => (
                      <div key={i} className="text-xs text-gray-500 bg-gray-50 rounded px-3 py-1.5">
                        <Link
                          to={`/documents/${ref.document_id}`}
                          className="text-blue-600 hover:underline font-medium"
                        >
                          {ref.document_id.slice(0, 8)}...
                        </Link>
                        {ref.quote && (
                          <span className="ml-2 italic">"{ref.quote.slice(0, 100)}"</span>
                        )}
                        <span className="ml-2 text-gray-400">({ref.relevance})</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "notes" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-gray-700">Knowledge Notes</h3>
            <button
              onClick={() => setShowNoteForm(true)}
              className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded-lg hover:bg-blue-700"
            >
              新建 Note
            </button>
          </div>

          {/* 新建 Note 表单 */}
          {showNoteForm && (
            <div className="border rounded-lg p-4 bg-gray-50 space-y-3">
              <input
                value={noteTitle}
                onChange={(e) => setNoteTitle(e.target.value)}
                placeholder="标题"
                className="w-full border rounded px-3 py-2 text-sm"
              />
              <textarea
                value={noteClaim}
                onChange={(e) => setNoteClaim(e.target.value)}
                placeholder="核心论点"
                className="w-full border rounded px-3 py-2 text-sm"
                rows={2}
              />
              <textarea
                value={noteSummary}
                onChange={(e) => setNoteSummary(e.target.value)}
                placeholder="详细说明（可选）"
                className="w-full border rounded px-3 py-2 text-sm"
                rows={3}
              />
              <div className="flex items-center gap-2">
                <label className="text-xs text-gray-500">置信度: {noteConfidence}</label>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.1"
                  value={noteConfidence}
                  onChange={(e) => setNoteConfidence(parseFloat(e.target.value))}
                  className="flex-1"
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  onClick={() => setShowNoteForm(false)}
                  className="px-3 py-1.5 text-sm text-gray-600 hover:bg-gray-200 rounded"
                >
                  取消
                </button>
                <button
                  onClick={handleCreateNote}
                  disabled={!noteTitle.trim() || !noteClaim.trim() || createNote.isPending}
                  className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  创建
                </button>
              </div>
            </div>
          )}

          {/* Notes 列表 */}
          {notesLoading ? (
            <div className="text-gray-400 text-sm py-4">加载中...</div>
          ) : !notes || notes.length === 0 ? (
            <div className="text-gray-400 text-sm py-4">暂无 Knowledge Note</div>
          ) : (
            <div className="space-y-3">
              {notes.map((note) => (
                <NoteCard
                  key={note.id}
                  note={note}
                  onAccept={() => updateNote.mutate({ id: note.id, status: "accepted" })}
                  onReject={() => updateNote.mutate({ id: note.id, status: "rejected" })}
                  onDelete={() => {
                    if (confirm("确定删除此 Note？")) deleteNote.mutate(note.id);
                  }}
                />
              ))}
            </div>
          )}
        </div>
      )}

      {/* Document Management Modal */}
      {showDocManager && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl p-6 w-full max-w-lg max-h-[80vh] flex flex-col">
            <h3 className="text-lg font-bold mb-4">管理文档</h3>

            {/* Current documents */}
            <div className="mb-4">
              <h4 className="text-sm font-medium text-gray-700 mb-2">
                已关联 ({session.documents.length})
              </h4>
              <div className="max-h-32 overflow-y-auto space-y-1">
                {session.documents.map((d) => (
                  <div
                    key={d.id}
                    className="flex items-center justify-between text-sm py-1"
                  >
                    <span className="truncate">{d.title || d.id}</span>
                    <button
                      onClick={() => handleRemoveDoc(d.id)}
                      disabled={removeDoc.isPending}
                      className="text-xs text-red-500 hover:underline shrink-0 ml-2"
                    >
                      移除
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Search and add */}
            <div className="border-t pt-4 flex-1 flex flex-col min-h-0">
              <h4 className="text-sm font-medium text-gray-700 mb-2">添加文档</h4>
              <input
                value={docSearchTerm}
                onChange={(e) => setDocSearchTerm(e.target.value)}
                className="w-full border rounded-lg px-3 py-2 text-sm mb-2"
                placeholder="搜索 Source（按标题或URL）..."
              />
              <div className="flex-1 overflow-y-auto border rounded-lg p-2 space-y-1 min-h-[120px]">
                {searchResults.slice(0, 50).map((s) => (
                  <label
                    key={s.id}
                    className="flex items-center gap-2 text-sm cursor-pointer hover:bg-gray-50 px-1 py-0.5 rounded"
                  >
                    <input
                      type="checkbox"
                      checked={selectedDocIds.includes(s.id)}
                      onChange={() => {
                        setSelectedDocIds((prev) =>
                          prev.includes(s.id)
                            ? prev.filter((id) => id !== s.id)
                            : [...prev, s.id]
                        );
                      }}
                    />
                    <span className="truncate">{s.title || s.url}</span>
                  </label>
                ))}
                {searchResults.length === 0 && (
                  <p className="text-xs text-gray-400 py-2 text-center">
                    {docSearchTerm ? "无匹配结果" : "所有 ready 状态的 Source 均已关联"}
                  </p>
                )}
              </div>
            </div>

            <div className="flex justify-between items-center mt-4 pt-4 border-t">
              <span className="text-xs text-gray-400">
                已选 {selectedDocIds.length} 个
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => {
                    setShowDocManager(false);
                    setSelectedDocIds([]);
                    setDocSearchTerm("");
                  }}
                  className="px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-100 rounded-lg"
                >
                  关闭
                </button>
                <button
                  onClick={handleAddDocs}
                  disabled={selectedDocIds.length === 0 || addDocs.isPending}
                  className="px-4 py-1.5 text-sm bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
                >
                  {addDocs.isPending ? "添加中..." : "添加选中"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function NoteCard({
  note,
  onAccept,
  onReject,
  onDelete,
}: {
  note: KnowledgeNote;
  onAccept: () => void;
  onReject: () => void;
  onDelete: () => void;
}) {
  const ns = NOTE_STATUS_LABELS[note.status] || { label: note.status, color: "" };

  return (
    <div className="border rounded-lg p-4">
      <div className="flex items-start justify-between">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <h4 className="font-medium text-sm">{note.title}</h4>
            <span className={`text-xs px-1.5 py-0.5 rounded ${ns.color}`}>{ns.label}</span>
            <span className="text-xs text-gray-400">{(note.confidence * 100).toFixed(0)}%</span>
          </div>
          <p className="text-sm text-gray-700 mb-1">{note.claim}</p>
          {note.summary && (
            <p className="text-xs text-gray-500 line-clamp-2">{note.summary}</p>
          )}
        </div>
      </div>
      {note.status === "draft" && (
        <div className="flex gap-2 mt-3">
          <button
            onClick={onAccept}
            className="text-xs px-2 py-1 bg-green-50 text-green-700 rounded hover:bg-green-100"
          >
            接受
          </button>
          <button
            onClick={onReject}
            className="text-xs px-2 py-1 bg-red-50 text-red-500 rounded hover:bg-red-100"
          >
            拒绝
          </button>
          <button
            onClick={onDelete}
            className="text-xs px-2 py-1 bg-gray-50 text-gray-400 rounded hover:bg-gray-100"
          >
            删除
          </button>
        </div>
      )}
    </div>
  );
}
