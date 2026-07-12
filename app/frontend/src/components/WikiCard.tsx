import type { WikiPage } from "../api/types";

const CATEGORY_COLORS: Record<string, string> = {
  Concepts: "bg-blue-100 text-blue-700",
  Topics: "bg-green-100 text-green-700",
  People: "bg-yellow-100 text-yellow-700",
  Papers: "bg-purple-100 text-purple-700",
  Tools: "bg-orange-100 text-orange-700",
  Projects: "bg-pink-100 text-pink-700",
  Sources: "bg-gray-100 text-gray-600",
};

export default function WikiCard({
  page,
  onClick,
  onDelete,
}: {
  page: WikiPage;
  onClick: () => void;
  onDelete: () => void;
}) {
  const catColor = CATEGORY_COLORS[page.category] || "bg-gray-100 text-gray-600";

  return (
    <div
      onClick={onClick}
      className="border rounded-xl p-5 hover:border-blue-300 hover:shadow-sm cursor-pointer transition-all"
    >
      <div className="flex items-start justify-between">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <h3 className="text-base font-semibold truncate">{page.title}</h3>
            <span
              className={`text-xs px-2 py-0.5 rounded-full whitespace-nowrap ${catColor}`}
            >
              {page.category}
            </span>
          </div>
          {page.summary && (
            <p className="text-sm text-gray-500 line-clamp-2 mb-2">
              {page.summary}
            </p>
          )}
          <div className="flex gap-4 text-xs text-gray-400">
            <span>{page.related_pages?.length || 0} 关联</span>
            <span>{page.related_note_count} Note</span>
            <span>
              {page.last_synced_at ? "已同步" : "未同步"}
            </span>
            <span>
              {new Date(page.updated_at).toLocaleDateString("zh-CN")}
            </span>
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
