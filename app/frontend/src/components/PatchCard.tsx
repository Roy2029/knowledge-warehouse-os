import { useState } from "react";
import type { WikiPatch } from "../api/types";

const OP_LABELS: Record<string, { label: string; color: string }> = {
  create: { label: "新建", color: "bg-green-100 text-green-700" },
  update: { label: "更新", color: "bg-blue-100 text-blue-700" },
  link: { label: "关联", color: "bg-purple-100 text-purple-700" },
};

export default function PatchCard({
  patch,
  onAccept,
  onReject,
}: {
  patch: WikiPatch;
  onAccept: () => void;
  onReject: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const op = OP_LABELS[patch.operation] || { label: patch.operation, color: "" };

  return (
    <div className="border rounded-lg p-4">
      <div className="flex items-start justify-between">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className={`text-xs px-2 py-0.5 rounded-full ${op.color}`}>
              {op.label}
            </span>
            <span className="font-medium text-sm">
              {patch.target_page_title || "新页面"}
            </span>
            {patch.source_session_name && (
              <span className="text-xs text-gray-400">
                来自: {patch.source_session_name}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs text-gray-400 mb-2">
            <span>置信度: {(patch.confidence * 100).toFixed(0)}%</span>
            <div className="flex-1 max-w-[100px] bg-gray-200 rounded-full h-1.5">
              <div
                className="bg-blue-500 h-1.5 rounded-full"
                style={{ width: `${patch.confidence * 100}%` }}
              />
            </div>
            <span>
              {new Date(patch.created_at).toLocaleDateString("zh-CN")}
            </span>
          </div>

          {/* 展开预览 */}
          {expanded && patch.proposed_changes && (
            <div className="border-t pt-3 mt-2">
              <pre className="text-xs text-gray-600 whitespace-pre-wrap font-sans bg-gray-50 rounded p-2 max-h-48 overflow-y-auto">
                {JSON.stringify(patch.proposed_changes, null, 2)}
              </pre>
              {patch.evidence_refs && patch.evidence_refs.length > 0 && (
                <div className="mt-2">
                  <span className="text-xs text-gray-500">
                    证据引用: {patch.evidence_refs.length} 条
                  </span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex gap-2 mt-3">
        <button
          onClick={() => setExpanded(!expanded)}
          className="text-xs px-2 py-1 bg-gray-50 text-gray-600 rounded hover:bg-gray-100"
        >
          {expanded ? "收起" : "预览"}
        </button>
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
      </div>
    </div>
  );
}
