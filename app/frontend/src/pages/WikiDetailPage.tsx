import { useState } from "react";
import { useParams, useNavigate, Link } from "react-router-dom";
import {
  useWikiPage,
  useUpdateWikiPage,
  useDeleteWikiPage,
  useGenerateWikiPatch,
  useObsidianSyncPage,
} from "../api/hooks";

const CATEGORIES = ["Concepts", "Topics", "People", "Papers", "Tools", "Projects", "Sources"];

export default function WikiDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const { data: page, isLoading } = useWikiPage(id);
  const updatePage = useUpdateWikiPage();
  const deletePage = useDeleteWikiPage();
  const generatePatch = useGenerateWikiPatch();
  const syncPage = useObsidianSyncPage();

  // 编辑状态
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editCategory, setEditCategory] = useState("Concepts");
  const [editSummary, setEditSummary] = useState("");
  const [editBody, setEditBody] = useState("");

  if (isLoading) {
    return <div className="text-gray-400 text-sm py-8 text-center">加载中...</div>;
  }
  if (!page) {
    return <div className="text-red-500 text-sm py-8 text-center">WikiPage 不存在</div>;
  }

  const handleEdit = () => {
    setEditTitle(page.title);
    setEditCategory(page.category);
    setEditSummary(page.summary || "");
    setEditBody(page.body || "");
    setEditing(true);
  };

  const handleSave = () => {
    if (!editTitle.trim()) return;
    updatePage.mutate(
      {
        id: id!,
        title: editTitle.trim(),
        category: editCategory,
        summary: editSummary.trim() || undefined,
        body: editBody.trim() || undefined,
      },
      {
        onSuccess: () => setEditing(false),
      }
    );
  };

  const handleDelete = () => {
    if (confirm("确定删除此 WikiPage？")) {
      deletePage.mutate(id!, {
        onSuccess: () => navigate("/wiki"),
      });
    }
  };

  const handleGeneratePatch = () => {
    generatePatch.mutate(id!);
  };

  const handleSync = () => {
    syncPage.mutate(id!);
  };

  // 简单 Markdown 转 HTML（粗体、标题、列表、链接）
  const renderMarkdown = (text: string) => {
    let html = text
      .replace(/### (.+)/g, "<h3 class='text-base font-semibold mt-4 mb-2'>$1</h3>")
      .replace(/## (.+)/g, "<h2 class='text-lg font-semibold mt-6 mb-2'>$1</h2>")
      .replace(/# (.+)/g, "<h1 class='text-xl font-bold mt-6 mb-3'>$1</h1>")
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/\[\[(.+?)\]\]/g, '<span class="text-purple-600 font-medium">[[$1]]</span>')
      .replace(/\[(.+?)\]\((.+?)\)/g, '<a href="$2" class="text-blue-600 hover:underline">$1</a>')
      .replace(/^- (.+)/gm, "<li class='ml-4 text-sm'>$1</li>")
      .replace(/\n\n/g, "</p><p class='text-sm mb-2'>")
      .replace(/\n/g, "<br/>");
    return `<p class='text-sm mb-2'>${html}</p>`;
  };

  return (
    <div>
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <button
            onClick={() => navigate("/wiki")}
            className="text-sm text-blue-600 hover:underline mb-1"
          >
            ← 返回 Wiki
          </button>
          <h1 className="text-2xl font-bold">{page.title}</h1>
          <span className="text-xs text-gray-500">
            slug: {page.slug} · 分类: {page.category}
          </span>
        </div>
        <div className="flex gap-2">
          <button
            onClick={handleSync}
            disabled={syncPage.isPending}
            className="px-3 py-1.5 text-sm bg-yellow-50 text-yellow-700 rounded-lg hover:bg-yellow-100 disabled:opacity-50"
          >
            {syncPage.isPending ? "同步中..." : "同步到 Obsidian"}
          </button>
          <button
            onClick={handleGeneratePatch}
            disabled={generatePatch.isPending}
            className="px-3 py-1.5 text-sm bg-purple-50 text-purple-700 rounded-lg hover:bg-purple-100 disabled:opacity-50"
          >
            {generatePatch.isPending ? "生成中..." : "生成更新建议"}
          </button>
          {!editing && (
            <>
              <button
                onClick={handleEdit}
                className="px-3 py-1.5 text-sm bg-blue-50 text-blue-700 rounded-lg hover:bg-blue-100"
              >
                编辑
              </button>
              <button
                onClick={handleDelete}
                className="px-3 py-1.5 text-sm bg-red-50 text-red-500 rounded-lg hover:bg-red-100"
              >
                删除
              </button>
            </>
          )}
        </div>
      </div>

      {/* 编辑模式 */}
      {editing && (
        <div className="border rounded-xl p-6 bg-gray-50 mb-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">标题</label>
            <input
              value={editTitle}
              onChange={(e) => setEditTitle(e.target.value)}
              className="w-full border rounded-lg px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">分类</label>
            <select
              value={editCategory}
              onChange={(e) => setEditCategory(e.target.value)}
              className="w-full border rounded-lg px-3 py-2 text-sm"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">摘要</label>
            <textarea
              value={editSummary}
              onChange={(e) => setEditSummary(e.target.value)}
              className="w-full border rounded-lg px-3 py-2 text-sm"
              rows={2}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              正文（Markdown）
            </label>
            <textarea
              value={editBody}
              onChange={(e) => setEditBody(e.target.value)}
              className="w-full border rounded-lg px-3 py-2 text-sm font-mono"
              rows={12}
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              onClick={() => setEditing(false)}
              className="px-4 py-2 text-sm text-gray-600 hover:bg-gray-200 rounded-lg"
            >
              取消
            </button>
            <button
              onClick={handleSave}
              disabled={!editTitle.trim() || updatePage.isPending}
              className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm disabled:opacity-50"
            >
              {updatePage.isPending ? "保存中..." : "保存"}
            </button>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        {/* 主内容区 */}
        <div className="lg:col-span-2 space-y-6">
          {/* 摘要 */}
          {page.summary && (
            <div className="border rounded-xl p-5 bg-blue-50">
              <h3 className="text-sm font-semibold text-blue-600 mb-1">Definition</h3>
              <p className="text-sm text-blue-800">{page.summary}</p>
            </div>
          )}

          {/* 正文 */}
          {page.body && (
            <div className="border rounded-xl p-5">
              <div
                className="prose prose-sm max-w-none"
                dangerouslySetInnerHTML={{ __html: renderMarkdown(page.body) }}
              />
            </div>
          )}

          {/* 关联概念 */}
          {page.related_pages && page.related_pages.length > 0 && (
            <div>
              <h3 className="text-sm font-medium text-gray-700 mb-2">
                Related Concepts
              </h3>
              <div className="flex flex-wrap gap-2">
                {page.related_pages.map((rp) => (
                  <span
                    key={rp}
                    className="text-xs px-3 py-1 bg-purple-50 text-purple-700 rounded-full"
                  >
                    [[{rp}]]
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* 侧边栏 Meta */}
        <div className="space-y-4">
          {/* 同步状态 */}
          <div className="border rounded-xl p-4">
            <h4 className="text-xs font-semibold text-gray-500 mb-2">Obsidian 同步</h4>
            {page.last_synced_at ? (
              <div>
                <span className="text-xs text-green-600">✓ 已同步</span>
                <p className="text-xs text-gray-400 mt-1">
                  {new Date(page.last_synced_at).toLocaleString("zh-CN")}
                </p>
                {page.obsidian_path && (
                  <p className="text-xs text-gray-400 truncate">{page.obsidian_path}</p>
                )}
              </div>
            ) : (
              <span className="text-xs text-yellow-600">未同步</span>
            )}
          </div>

          {/* 关联 Knowledge Notes */}
          <div className="border rounded-xl p-4">
            <h4 className="text-xs font-semibold text-gray-500 mb-2">
              关联 Notes ({page.related_notes?.length || 0})
            </h4>
            {page.related_notes && page.related_notes.length > 0 ? (
              <div className="space-y-2">
                {page.related_notes.slice(0, 5).map((note) => (
                  <div key={note.id} className="text-xs">
                    <Link
                      to={`/study/${note.study_session_id}`}
                      className="text-blue-600 hover:underline font-medium"
                    >
                      {note.title}
                    </Link>
                    <span className="text-gray-400 ml-1">
                      ({(note.confidence * 100).toFixed(0)}%)
                    </span>
                  </div>
                ))}
                {page.related_notes.length > 5 && (
                  <p className="text-xs text-gray-400">
                    ...还有 {page.related_notes.length - 5} 条
                  </p>
                )}
              </div>
            ) : (
              <p className="text-xs text-gray-400">暂无关联 Note</p>
            )}
          </div>

          {/* 关联 Sessions */}
          <div className="border rounded-xl p-4">
            <h4 className="text-xs font-semibold text-gray-500 mb-2">
              关联 Sessions ({page.related_sessions?.length || 0})
            </h4>
            {page.related_sessions && page.related_sessions.length > 0 ? (
              <div className="space-y-1">
                {page.related_sessions.map((s) => (
                  <Link
                    key={s.id}
                    to={`/study/${s.id}`}
                    className="block text-xs text-blue-600 hover:underline"
                  >
                    {s.name}
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-xs text-gray-400">暂无关联 Session</p>
            )}
          </div>

          {/* 反向链接 */}
          <div className="border rounded-xl p-4">
            <h4 className="text-xs font-semibold text-gray-500 mb-2">
              反向链接 ({page.backlinks?.length || 0})
            </h4>
            {page.backlinks && page.backlinks.length > 0 ? (
              <div className="space-y-1">
                {page.backlinks.map((bl) => (
                  <Link
                    key={bl.id}
                    to={`/wiki/${bl.id}`}
                    className="block text-xs text-purple-600 hover:underline"
                  >
                    [[{bl.title}]]
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-xs text-gray-400">暂无反向链接</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
