import { useState } from "react";
import { Link } from "react-router-dom";
import {
  useCollections,
  useCreateSource,
  useSources,
  useLoginCheck,
  useLogout,
  useCheckXhsCookie,
  useSetXhsCookie,
  useClearXhsCookie,
} from "../api/hooks";
import StatusBadge from "../components/StatusBadge";
import BilibiliLoginModal from "../components/BilibiliLoginModal";
import FavoritesImportModal from "../components/FavoritesImportModal";

interface BatchResult {
  url: string;
  success: boolean;
  sourceId?: string;
  reason?: string;
}

export default function InboxPage() {
  const [tab, setTab] = useState<"single" | "batch">("single");
  const [url, setUrl] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const { data: collections } = useCollections();
  const { data: sourcesData } = useSources();
  const createSource = useCreateSource();

  // Batch import state
  const [batchText, setBatchText] = useState("");
  const [batchCollectionId, setBatchCollectionId] = useState("");
  const [batchProgress, setBatchProgress] = useState({ current: 0, total: 0 });
  const [batchResults, setBatchResults] = useState<BatchResult[] | null>(null);
  const [batchRunning, setBatchRunning] = useState(false);

  // Bilibili state
  const [showLoginModal, setShowLoginModal] = useState(false);
  const [showFavModal, setShowFavModal] = useState(false);
  const { data: loginCheck } = useLoginCheck();
  const logout = useLogout();

  // Xiaohongshu state
  const [xhsCookieInput, setXhsCookieInput] = useState("");
  const [showXhsInput, setShowXhsInput] = useState(false);
  const { data: xhsCookieCheck, refetch: refetchXhsCookie } = useCheckXhsCookie();
  const setXhsCookie = useSetXhsCookie();
  const clearXhsCookie = useClearXhsCookie();

  // --- Single import handler ---
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!url.trim()) return;
    try {
      await createSource.mutateAsync({
        url: url.trim(),
        collection_id: collectionId || undefined,
      });
      setUrl("");
    } catch (_) {
      // error handled by mutation state
    }
  };

  // --- Batch import handler ---
  const parseUrls = (text: string): string[] => {
    return text
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.length > 0)
      .filter((line, i, arr) => arr.indexOf(line) === i); // deduplicate
  };

  const handleBatchImport = async () => {
    const urls = parseUrls(batchText);
    if (urls.length === 0) return;

    setBatchRunning(true);
    setBatchProgress({ current: 0, total: urls.length });
    setBatchResults(null);

    const results: BatchResult[] = [];

    for (let i = 0; i < urls.length; i++) {
      const u = urls[i];
      setBatchProgress({ current: i + 1, total: urls.length });
      try {
        // Basic URL validation
        try {
          new URL(u);
        } catch {
          results.push({ url: u, success: false, reason: "无效格式" });
          continue;
        }

        const created = await createSource.mutateAsync({
          url: u,
          collection_id: batchCollectionId || undefined,
        });
        results.push({ url: u, success: true, sourceId: created.id });
      } catch (err: any) {
        const msg = err?.message || "未知错误";
        if (msg.includes("already exists") || msg.includes("409")) {
          results.push({ url: u, success: false, reason: "已存在" });
        } else if (msg.includes("network") || msg.includes("fetch")) {
          results.push({ url: u, success: false, reason: "网络错误" });
        } else {
          results.push({ url: u, success: false, reason: msg });
        }
      }
    }

    setBatchResults(results);
    setBatchRunning(false);
    if (results.some((r) => r.success)) {
      setBatchText("");
    }
  };

  const recentSources = sourcesData?.items?.slice(0, 10) || [];
  const validUrlCount = parseUrls(batchText).length;
  const batchSuccessCount = batchResults?.filter((r) => r.success).length || 0;
  const batchFailCount = batchResults?.filter((r) => !r.success).length || 0;

  return (
    <div>
      <h1 className="text-2xl font-bold mb-6">Inbox</h1>

      {/* Tab Switcher */}
      <div className="flex gap-0 mb-6 border-b">
        <button
          onClick={() => setTab("single")}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
            tab === "single"
              ? "border-blue-600 text-blue-600"
              : "border-transparent text-gray-400 hover:text-gray-600"
          }`}
        >
          单链接
        </button>
        <button
          onClick={() => setTab("batch")}
          className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
            tab === "batch"
              ? "border-blue-600 text-blue-600"
              : "border-transparent text-gray-400 hover:text-gray-600"
          }`}
        >
          批量导入
        </button>
      </div>

      {/* Single URL Form */}
      {tab === "single" && (
        <form onSubmit={handleSubmit} className="bg-white rounded-lg border p-6 mb-8">
          <div className="flex gap-3 mb-3">
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="输入网页 URL..."
              className="flex-1 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
            <select
              value={collectionId}
              onChange={(e) => setCollectionId(e.target.value)}
              className="px-3 py-2 border rounded-md text-sm bg-white"
            >
              <option value="">无收藏夹</option>
              {collections?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={createSource.isPending}
              className="px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-md hover:bg-blue-700 disabled:opacity-50 transition-colors"
            >
              {createSource.isPending ? "添加中..." : "添加"}
            </button>
          </div>
          {createSource.isError && (
            <p className="text-sm text-red-600">{(createSource.error as Error).message}</p>
          )}
          {createSource.isSuccess && (
            <p className="text-sm text-green-600">Source 已创建</p>
          )}
        </form>
      )}

      {/* Batch Import Form */}
      {tab === "batch" && (
        <div className="bg-white rounded-lg border p-6 mb-8">
          <div className="mb-3">
            <textarea
              value={batchText}
              onChange={(e) => setBatchText(e.target.value)}
              placeholder="每行一个 URL，支持粘贴多行..."
              rows={8}
              className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
              disabled={batchRunning}
            />
            <p className="text-xs text-gray-400 mt-1">
              {validUrlCount > 0
                ? `识别到 ${validUrlCount} 条有效 URL`
                : batchText.trim()
                ? "请输入至少一条 URL"
                : "每行输入一个 URL"}
            </p>
          </div>

          <div className="flex gap-3 items-center">
            <select
              value={batchCollectionId}
              onChange={(e) => setBatchCollectionId(e.target.value)}
              className="px-3 py-2 border rounded-md text-sm bg-white"
              disabled={batchRunning}
            >
              <option value="">无收藏夹</option>
              {collections?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <button
              onClick={handleBatchImport}
              disabled={validUrlCount === 0 || batchRunning}
              className="px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-md hover:bg-blue-700 disabled:opacity-50 transition-colors"
            >
              {batchRunning
                ? `导入中 ${batchProgress.current}/${batchProgress.total}...`
                : "批量导入"}
            </button>
          </div>

          {/* Progress bar */}
          {batchRunning && (
            <div className="mt-4">
              <div className="w-full bg-gray-200 rounded-full h-2">
                <div
                  className="bg-blue-600 h-2 rounded-full transition-all duration-300"
                  style={{
                    width: `${batchProgress.total > 0 ? (batchProgress.current / batchProgress.total) * 100 : 0}%`,
                  }}
                />
              </div>
              <p className="text-xs text-gray-400 mt-1">
                正在导入 {batchProgress.current}/{batchProgress.total}
              </p>
            </div>
          )}

          {/* Results summary */}
          {batchResults && !batchRunning && (
            <div className="mt-4 p-4 bg-gray-50 rounded-md">
              <p className="text-sm font-medium mb-2">
                导入完成：成功{" "}
                <span className="text-green-600 font-bold">{batchSuccessCount}</span>{" "}
                条，失败{" "}
                <span className="text-red-600 font-bold">{batchFailCount}</span>{" "}
                条
              </p>
              {batchResults
                .filter((r) => !r.success)
                .slice(0, 10)
                .map((r, i) => (
                  <div
                    key={i}
                    className="text-xs text-red-600 flex items-center gap-2 py-0.5"
                  >
                    <span className="text-gray-400 shrink-0">✗</span>
                    <span className="truncate">{r.url}</span>
                    <span className="text-gray-400">{r.reason}</span>
                  </div>
                ))}
              {batchFailCount > 10 && (
                <p className="text-xs text-gray-400 mt-1">
                  ...以及其他 {batchFailCount - 10} 条失败
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {/* B站 Section */}
      <div className="bg-white rounded-lg border p-4 mb-8">
        <h2 className="text-sm font-medium text-gray-500 mb-3">B站同步</h2>
        <div className="flex items-center gap-3">
          {loginCheck?.logged_in ? (
            <>
              <div className="flex flex-col">
                <span className="text-sm text-green-600 font-medium">
                  ✓ 已登录: {loginCheck.uname || "B站用户"}
                </span>
                {loginCheck.expires_in_days <= 7 && loginCheck.expires_in_days > 0 && (
                  <span className="text-xs text-orange-500">
                    ⚠ 登录态预计 {loginCheck.expires_in_days} 天后过期，建议重新登录
                  </span>
                )}
                {loginCheck.expires_in_days === 0 && (
                  <span className="text-xs text-red-500">
                    ⚠ 登录态可能已过期，请重新登录
                  </span>
                )}
              </div>
              <button
                onClick={() => setShowFavModal(true)}
                className="px-3 py-1.5 bg-pink-600 text-white text-sm rounded-md hover:bg-pink-700 transition-colors"
              >
                导入收藏夹
              </button>
              <button
                onClick={() => {
                  logout.mutateAsync().catch(() => {});
                }}
                className="px-3 py-1.5 text-sm text-gray-500 hover:text-red-500 transition-colors"
              >
                退出登录
              </button>
              <button
                onClick={() => setShowLoginModal(true)}
                className="px-3 py-1.5 text-sm text-blue-600 border border-blue-200 rounded hover:bg-blue-50 transition-colors"
              >
                重新登录
              </button>
            </>
          ) : (
            <button
              onClick={() => setShowLoginModal(true)}
              className="px-3 py-1.5 bg-pink-600 text-white text-sm rounded-md hover:bg-pink-700 transition-colors"
            >
              B站登录
            </button>
          )}
        </div>
      </div>

      {/* 小红书 Section */}
      <div className="bg-white rounded-lg border p-4 mb-8">
        <h2 className="text-sm font-medium text-gray-500 mb-3">小红书同步</h2>

        {/* Cookie 状态 */}
        <div className="mb-3">
          {xhsCookieCheck?.configured ? (
            <div className="flex items-center gap-3">
              <span className={`text-sm font-medium ${xhsCookieCheck.valid ? "text-green-600" : "text-orange-500"}`}>
                {xhsCookieCheck.valid ? "✓ Cookie 已配置" : "⚠ Cookie 可能无效"}
              </span>
              {xhsCookieCheck.detail && (
                <span className="text-xs text-gray-400">{xhsCookieCheck.detail}</span>
              )}
            </div>
          ) : (
            <span className="text-sm text-gray-400">未配置 Cookie（无需 Cookie 也可尝试爬取）</span>
          )}
        </div>

        {/* Cookie 配置 */}
        {showXhsInput ? (
          <div className="space-y-2">
            <textarea
              value={xhsCookieInput}
              onChange={(e) => setXhsCookieInput(e.target.value)}
              placeholder="从浏览器开发者工具复制 Cookie 字符串..."
              rows={3}
              className="w-full px-3 py-2 border rounded-md text-xs font-mono focus:outline-none focus:ring-2 focus:ring-blue-500 resize-y"
            />
            <div className="flex gap-2">
              <button
                onClick={async () => {
                  await setXhsCookie.mutateAsync(xhsCookieInput);
                  setXhsCookieInput("");
                  setShowXhsInput(false);
                  refetchXhsCookie();
                }}
                disabled={!xhsCookieInput.trim() || setXhsCookie.isPending}
                className="px-3 py-1.5 bg-red-500 text-white text-sm rounded-md hover:bg-red-600 disabled:opacity-50 transition-colors"
              >
                {setXhsCookie.isPending ? "保存中..." : "保存 Cookie"}
              </button>
              <button
                onClick={() => {
                  setShowXhsInput(false);
                  setXhsCookieInput("");
                }}
                className="px-3 py-1.5 text-sm text-gray-500 hover:text-gray-700 transition-colors"
              >
                取消
              </button>
            </div>
            {setXhsCookie.isError && (
              <p className="text-xs text-red-600">{(setXhsCookie.error as Error).message}</p>
            )}
          </div>
        ) : (
          <div className="flex gap-2">
            <button
              onClick={() => setShowXhsInput(true)}
              className="px-3 py-1.5 bg-red-500 text-white text-sm rounded-md hover:bg-red-600 transition-colors"
            >
              {xhsCookieCheck?.configured ? "更新 Cookie" : "配置 Cookie"}
            </button>
            {xhsCookieCheck?.configured && (
              <button
                onClick={async () => {
                  await clearXhsCookie.mutateAsync();
                  refetchXhsCookie();
                }}
                className="px-3 py-1.5 text-sm text-gray-500 hover:text-red-500 transition-colors"
              >
                清除 Cookie
              </button>
            )}
          </div>
        )}

        {/* 使用提示 */}
        <p className="text-xs text-gray-400 mt-3">
          在浏览器中打开 xiaohongshu.com 并登录，然后按 F12 → 应用/Application → Cookie →
          复制全部 Cookie 字符串粘贴到上方。支持 <code className="bg-gray-100 px-1 rounded">xiaohongshu.com/explore/</code>{" "}
          链接导入，无需 Cookie 也可尝试爬取公开笔记。
        </p>
      </div>

      {/* Recent Sources */}
      <div className="bg-white rounded-lg border">
        <div className="px-6 py-3 border-b font-medium text-sm text-gray-500">
          最近添加
        </div>
        {recentSources.length === 0 ? (
          <div className="px-6 py-8 text-center text-gray-400 text-sm">
            暂无资料，在上方粘贴 URL 开始
          </div>
        ) : (
          <ul className="divide-y">
            {recentSources.map((s) => (
              <li key={s.id} className="px-6 py-3 flex items-center justify-between hover:bg-gray-50">
                <div className="min-w-0 flex-1">
                  <Link
                    to={`/sources/${s.id}`}
                    className="text-sm font-medium text-blue-600 hover:underline truncate block"
                  >
                    {s.title || s.url || "(无标题)"}
                  </Link>
                  <p className="text-xs text-gray-400 mt-0.5 truncate">{s.url}</p>
                </div>
                <StatusBadge status={s.status} />
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Modals */}
      <BilibiliLoginModal
        open={showLoginModal}
        onClose={() => setShowLoginModal(false)}
      />
      <FavoritesImportModal
        open={showFavModal}
        onClose={() => setShowFavModal(false)}
      />
    </div>
  );
}

