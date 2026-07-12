import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  useWikiPages,
  useCreateWikiPage,
  useDeleteWikiPage,
  useWikiPatches,
  useAcceptWikiPatch,
  useRejectWikiPatch,
  useObsidianSync,
  useHealth,
} from "../api/hooks";
import WikiCard from "../components/WikiCard";
import PatchCard from "../components/PatchCard";

const CATEGORIES = [
  "全部",
  "Concepts",
  "Topics",
  "People",
  "Papers",
  "Tools",
  "Projects",
];

export default function WikiListPage() {
  const navigate = useNavigate();
  const [categoryFilter, setCategoryFilter] = useState("");
  const [search, setSearch] = useState("");
  const [view, setView] = useState<"pages" | "patches">("pages");

  const { data: pages, isLoading } = useWikiPages({
    category: categoryFilter || undefined,
    search: search || undefined,
  });
  const { data: patches, isLoading: patchesLoading } = useWikiPatches("pending");
  const createPage = useCreateWikiPage();
  const deletePage = useDeleteWikiPage();
  const acceptPatch = useAcceptWikiPatch();
  const rejectPatch = useRejectWikiPatch();
  const syncObsidian = useObsidianSync();
  const { data: health } = useHealth();

  // Create modal state
  const [showCreate, setShowCreate] = useState(false);
  const [formTitle, setFormTitle] = useState("");
  const [formCategory, setFormCategory] = useState("Concepts");
  const [formSummary, setFormSummary] = useState("");
  const [formBody, setFormBody] = useState("");

  const handleCreate = () => {
    if (!formTitle.trim()) return;
    createPage.mutate(
      {
        title: formTitle.trim(),
        category: formCategory,
        summary: formSummary.trim() || undefined,
        body: formBody.trim() || undefined,
      },
      {
        onSuccess: (data) => {
          setShowCreate(false);
          setFormTitle("");
          setFormSummary("");
          setFormBody("");
          navigate(`/wiki/${data.id}`);
        },
      }
    );
  };

  const pendingCount = patches?.length || 0;

  return (
    <div>
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Wiki</h1>
        {health && !health.llm_configured && (
          <span className="text-xs text-yellow-600 bg-yellow-50 px-2 py-1 rounded">
            ⚠️ LLM 未配置，Patch 生成功能不可用
          </span>
        )}
        <div className="flex gap-2">
          <button
            onClick={() => syncObsidian.mutate()}
            disabled={syncObsidian.isPending}
            className="px-3 py-2 text-sm bg-yellow-50 text-yellow-700 rounded-lg hover:bg-yellow-100 disabled:opacity-50"
          >
            {syncObsidian.isPending ? "同步中..." : "同步到 Obsidian"}
          </button>
          <button
            onClick={() => setShowCreate(true)}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm font-medium"
          >
            + 新建 WikiPage
          </button>
        </div>
      </div>

      {/* 视图切换 + 筛选 */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex gap-2">
          <button
            onClick={() => setView("pages")}
            className={`px-3 py-1 text-sm rounded-full transition-colors ${
              view === "pages"
                ? "bg-blue-600 text-white"
                : "bg-gray-100 text-gray-600 hover:bg-gray-200"
            }`}
          >
            页面
          </button>
          <button
            onClick={() => setView("patches")}
            className={`px-3 py-1 text-sm rounded-full transition-colors relative ${
              view === "patches"
                ? "bg-blue-600 text-white"
                : "bg-gray-100 text-gray-600 hover:bg-gray-200"
            }`}
          >
            待审核
            {pendingCount > 0 && (
              <span className="ml-1 text-xs bg-red-500 text-white px-1.5 py-0.5 rounded-full">
                {pendingCount}
              </span>
            )}
          </button>
        </div>

        {view === "pages" && (
          <div className="flex gap-2 items-center">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索..."
              className="border rounded-lg px-3 py-1.5 text-sm w-48"
            />
          </div>
        )}
      </div>

      {/* 类别筛选 */}
      {view === "pages" && (
        <div className="flex gap-2 mb-4">
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              onClick={() => setCategoryFilter(cat === "全部" ? "" : cat)}
              className={`px-3 py-1 text-sm rounded-full transition-colors ${
                (cat === "全部" && !categoryFilter) || categoryFilter === cat
                  ? "bg-blue-600 text-white"
                  : "bg-gray-100 text-gray-600 hover:bg-gray-200"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      )}

      {/* 新建 WikiPage 弹窗 */}
      {showCreate && (
        <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl p-6 w-full max-w-lg">
            <h2 className="text-lg font-bold mb-4">新建 WikiPage</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  标题 *
                </label>
                <input
                  value={formTitle}
                  onChange={(e) => setFormTitle(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  placeholder="例如：Agent Memory"
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  分类
                </label>
                <select
                  value={formCategory}
                  onChange={(e) => setFormCategory(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                >
                  {CATEGORIES.filter((c) => c !== "全部").map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  摘要
                </label>
                <textarea
                  value={formSummary}
                  onChange={(e) => setFormSummary(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm"
                  rows={2}
                  placeholder="简短定义（1-3 句话）"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  正文（Markdown）
                </label>
                <textarea
                  value={formBody}
                  onChange={(e) => setFormBody(e.target.value)}
                  className="w-full border rounded-lg px-3 py-2 text-sm font-mono"
                  rows={6}
                  placeholder="Markdown 格式的完整内容..."
                />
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
                disabled={!formTitle.trim() || createPage.isPending}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm disabled:opacity-50"
              >
                {createPage.isPending ? "创建中..." : "创建"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Pages 视图 */}
      {view === "pages" && (
        <>
          {isLoading ? (
            <div className="text-gray-400 text-sm py-8 text-center">加载中...</div>
          ) : !pages || pages.length === 0 ? (
            <div className="text-center py-16">
              <p className="text-gray-500 mb-4">还没有 Wiki 页面</p>
              <p className="text-gray-400 text-sm">
                Wiki 是 Agent 的长期记忆层。完成 Study Session 后生成 Wiki Patch，审核通过后这里就会出现知识页面。
              </p>
            </div>
          ) : (
            <div className="grid gap-4">
              {pages.map((p) => (
                <WikiCard
                  key={p.id}
                  page={p}
                  onClick={() => navigate(`/wiki/${p.id}`)}
                  onDelete={() => {
                    if (confirm("确定删除此 WikiPage？")) {
                      deletePage.mutate(p.id);
                    }
                  }}
                />
              ))}
            </div>
          )}
        </>
      )}

      {/* Patches 视图 */}
      {view === "patches" && (
        <>
          {patchesLoading ? (
            <div className="text-gray-400 text-sm py-8 text-center">加载中...</div>
          ) : !patches || patches.length === 0 ? (
            <div className="text-center py-16">
              <p className="text-gray-500 mb-4">没有待审核的 Patch</p>
              <p className="text-gray-400 text-sm">
                在 Study Session 中生成 Wiki Patch，或从 Wiki 页面生成更新建议。
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {patches.map((p) => (
                <PatchCard
                  key={p.id}
                  patch={p}
                  onAccept={() => acceptPatch.mutate(p.id)}
                  onReject={() => rejectPatch.mutate(p.id)}
                />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
