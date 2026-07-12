import { useState } from "react";
import { useSearch } from "../api/hooks";
import SearchResultCard from "../components/SearchResultCard";
import type { SearchResponse } from "../api/types";

const STRATEGY_OPTIONS = [
  { value: "hybrid", label: "混合检索" },
  { value: "vector", label: "向量检索" },
  { value: "bm25", label: "关键词检索" },
];

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [strategy, setStrategy] = useState<"hybrid" | "vector" | "bm25">("hybrid");
  const search = useSearch();
  const [results, setResults] = useState<SearchResponse | null>(null);

  const handleSearch = async () => {
    if (!query.trim()) return;
    const data = await search.mutateAsync({
      query: query.trim(),
      strategy,
    });
    setResults(data);
  };

  return (
    <div>
      <h1 className="text-2xl font-bold text-gray-900 mb-6">Search</h1>

      {/* 搜索框 + 策略选择 */}
      <div className="flex gap-2 mb-8">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
          placeholder="Search your documents..."
          className="flex-1 px-4 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent"
          autoFocus
        />
        <select
          value={strategy}
          onChange={(e) => setStrategy(e.target.value as typeof strategy)}
          className="px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
          title="检索策略"
        >
          {STRATEGY_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <button
          onClick={handleSearch}
          disabled={search.isPending || !query.trim()}
          className="px-6 py-2 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          {search.isPending ? "Searching..." : "Search"}
        </button>
      </div>

      {/* 空状态 */}
      {!results && !search.isPending && (
        <div className="text-center text-gray-400 py-16">
          <p className="text-lg">Enter a query to search your documents</p>
          <p className="text-sm mt-1">
            Semantic search across all indexed documents
          </p>
        </div>
      )}

      {/* 加载中 */}
      {search.isPending && (
        <div className="text-center text-gray-400 py-16">
          <p>Searching...</p>
        </div>
      )}

      {/* 搜索结果 */}
      {results && (
        <div>
          <p className="text-sm text-gray-500 mb-4">
            {results.results.length > 0
              ? `Found ${results.results.length} result${results.results.length > 1 ? "s" : ""} for "${results.query}"`
              : `No results found for "${results.query}"`}
          </p>

          {results.results.length === 0 && (
            <div className="text-center text-gray-400 py-16">
              <p className="text-lg">No matching documents found</p>
              <p className="text-sm mt-1">
                Try different keywords or index more documents first
              </p>
            </div>
          )}

          <div className="space-y-3">
            {results.results.map((r) => (
              <SearchResultCard key={r.chunk_id} result={r} />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
