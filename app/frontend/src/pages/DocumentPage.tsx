import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useDocument, useDocumentChunks } from "../api/hooks";

export default function DocumentPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { data: doc, isLoading } = useDocument(id);
  const { data: chunks } = useDocumentChunks(id);
  const [showChunks, setShowChunks] = useState(false);

  const handleBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/processing");
  };

  if (isLoading) {
    return <div className="text-center py-16 text-gray-400">加载中...</div>;
  }
  if (!doc) {
    return <div className="text-center py-16 text-gray-400">Document 不存在</div>;
  }

  return (
    <div>
      <button
        onClick={handleBack}
        className="text-sm text-blue-600 hover:underline mb-4 inline-block"
      >
        ← 返回
      </button>

      <h1 className="text-2xl font-bold mb-2">{doc.title || "(无标题)"}</h1>

      <div className="flex gap-4 text-xs text-gray-400 mb-6">
        <span>解析器: {doc.parser || "-"}</span>
        <span>质量评分: {doc.quality_score?.toFixed(2) || "-"}</span>
        <span>语言: {doc.language || "-"}</span>
        <span>类型: {doc.document_type}</span>
      </div>

      <div className="bg-white rounded-lg border p-6 mb-6">
        <article className="prose prose-sm max-w-none text-sm leading-relaxed whitespace-pre-wrap">
          {doc.content || "(无内容)"}
        </article>
      </div>

      {/* Chunks 分块预览 */}
      <div className="bg-white rounded-lg border">
        <button
          onClick={() => setShowChunks(!showChunks)}
          className="w-full flex items-center justify-between px-6 py-3 text-sm font-medium text-gray-500 hover:bg-gray-50 rounded-lg"
        >
          <span>
            分块 ({chunks?.length || 0})
          </span>
          <span className="text-xs text-gray-400">{showChunks ? "▲" : "▼"}</span>
        </button>
        {showChunks && (
          <div className="border-t">
            {!chunks || chunks.length === 0 ? (
              <p className="text-sm text-gray-400 px-6 py-4">暂无分块数据</p>
            ) : (
              <div className="divide-y max-h-96 overflow-y-auto">
                {chunks.map((chunk) => (
                  <div key={chunk.id} className="px-6 py-3 text-sm">
                    <div className="flex items-center gap-2 mb-1">
                      <span className="text-xs font-medium text-gray-500 bg-gray-100 px-1.5 py-0.5 rounded">
                        [{chunk.chunk_index}]
                      </span>
                      <span className="text-xs text-gray-400">
                        {chunk.token_count} tokens
                      </span>
                    </div>
                    <p className="text-gray-600 text-xs line-clamp-3">
                      {chunk.content.slice(0, 100)}
                      {chunk.content.length > 100 ? "..." : ""}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
