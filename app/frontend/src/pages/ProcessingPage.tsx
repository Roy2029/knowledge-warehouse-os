import { useSources, useRetrySource } from "../api/hooks";
import type { Source } from "../api/types";
import StatusBadge from "../components/StatusBadge";

const STATUS_GROUPS = [
  { key: "new", label: "待处理", color: "bg-gray-100" },
  { key: "fetching", label: "下载中", color: "bg-blue-100" },
  { key: "fetched", label: "已下载", color: "bg-blue-100" },
  { key: "parsing", label: "解析中", color: "bg-yellow-100" },
  { key: "parsed", label: "已解析", color: "bg-green-100" },
  { key: "chunking", label: "分块中", color: "bg-purple-100" },
  { key: "chunked", label: "已分块", color: "bg-purple-100" },
  { key: "extracting_audio", label: "提取音频中", color: "bg-orange-100" },
  { key: "extracted_audio", label: "已提取音频", color: "bg-orange-100" },
  { key: "transcribing", label: "转写中", color: "bg-cyan-100" },
  { key: "transcribed", label: "已转写", color: "bg-cyan-100" },
  { key: "embedding", label: "向量化中", color: "bg-indigo-100" },
  { key: "indexed", label: "已索引", color: "bg-emerald-100" },
  { key: "failed", label: "失败", color: "bg-red-100" },
];

export default function ProcessingPage() {
  const { data, isLoading } = useSources();

  const sources = data?.items || [];

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Processing</h1>
        {isLoading && (
          <span className="text-sm text-gray-400">刷新中...</span>
        )}
      </div>

      {sources.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          暂无 Source。先去 Inbox 添加 URL。
        </div>
      ) : (
        <div className="space-y-6">
          {STATUS_GROUPS.map((group) => {
            const items = sources.filter((s) => s.status === group.key);
            if (items.length === 0) return null;
            return (
              <SourceGroup
                key={group.key}
                label={group.label}
                sources={items}
              />
            );
          })}
        </div>
      )}
    </div>
  );
}

function SourceGroup({ label, sources }: { label: string; sources: Source[] }) {
  const retrySource = useRetrySource();

  return (
    <div className="bg-white rounded-lg border">
      <div className="px-6 py-3 border-b font-medium text-sm text-gray-500 flex items-center gap-2">
        {label}
        <span className="text-gray-300">({sources.length})</span>
      </div>
      <ul className="divide-y">
        {sources.map((s) => (
          <li key={s.id} className="px-6 py-3 flex items-center justify-between hover:bg-gray-50">
            <div className="min-w-0 flex-1">
              <a
                href={`/sources/${s.id}`}
                className="text-sm font-medium text-blue-600 hover:underline truncate block"
              >
                {s.title || s.url || "(无标题)"}
              </a>
              <p className="text-xs text-gray-400 mt-0.5">
                {new URL(s.url || "about:blank").hostname} · {s.created_at.slice(0, 10)}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge status={s.status} />
              {s.status === "failed" && (
                <button
                  onClick={() => retrySource.mutate(s.id)}
                  disabled={retrySource.isPending}
                  className="px-2 py-1 text-xs text-red-600 border border-red-200 rounded hover:bg-red-50 disabled:opacity-50"
                >
                  重试
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

