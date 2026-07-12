import { Link } from "react-router-dom";
import type { SearchResult } from "../api/types";

export default function SearchResultCard({ result }: { result: SearchResult }) {
  return (
    <div className="p-4 border border-gray-200 rounded-lg hover:border-blue-400 hover:shadow-sm transition-all">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          {/* Document 标题 → 跳转文档页 */}
          <Link
            to={`/documents/${result.document_id}`}
            className="text-sm font-medium text-blue-600 hover:underline truncate block"
          >
            {result.document_title || result.source_title || "Untitled"}
          </Link>

          {/* Source 标题 → 跳转 Source 详情页 */}
          {result.source_id && (
            <Link
              to={`/sources/${result.source_id}`}
              className="text-xs text-gray-400 hover:text-blue-500 hover:underline truncate block mt-0.5"
            >
              {result.source_title || result.source_id}
            </Link>
          )}

          <p className="text-sm text-gray-600 mt-2 line-clamp-3">{result.content}</p>
        </div>
        <span className="shrink-0 text-xs font-mono text-blue-600 bg-blue-50 px-2 py-1 rounded">
          {(result.score * 100).toFixed(0)}%
        </span>
      </div>
    </div>
  );
}
