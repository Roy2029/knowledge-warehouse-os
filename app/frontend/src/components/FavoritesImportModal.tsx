import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useFavoritesList, useFavoritesImport } from "../api/hooks";
import type { FavoriteItem } from "../api/types";

interface FavoritesImportModalProps {
  open: boolean;
  onClose: () => void;
}

export default function FavoritesImportModal({ open, onClose }: FavoritesImportModalProps) {
  const navigate = useNavigate();
  const { data: favData, isLoading, error } = useFavoritesList();
  const importMutation = useFavoritesImport();

  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  const [resultCollectionId, setResultCollectionId] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setSelectedIds(new Set());
      setResult(null);
      setResultCollectionId(null);
      setImporting(false);
    }
  }, [open]);

  const toggleFav = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    if (!favData?.favorites) return;
    if (selectedIds.size === favData.favorites.length) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(favData.favorites.map((f) => f.id)));
    }
  };

  const handleImport = async () => {
    if (selectedIds.size === 0) return;
    setImporting(true);
    try {
      const resp = await importMutation.mutateAsync({
        fav_ids: Array.from(selectedIds),
      });
      setResult(resp.message);
      setResultCollectionId(resp.collection_id);
    } catch (err: any) {
      setResult(`导入失败: ${err.message}`);
    }
    setImporting(false);
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
      <div className="bg-white rounded-lg shadow-xl w-[32rem] max-h-[80vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b">
          <h2 className="text-lg font-semibold">导入B站收藏夹</h2>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 text-xl leading-none"
          >
            ✕
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-auto px-6 py-4">
          {isLoading && (
            <p className="text-sm text-gray-400 text-center py-8">加载中...</p>
          )}

          {error && (
            <p className="text-sm text-red-500 text-center py-8">
              加载失败: {(error as Error).message}
            </p>
          )}

          {!isLoading && !error && favData && favData.favorites.length === 0 && (
            <p className="text-sm text-gray-400 text-center py-8">
              暂无收藏夹（可能需要先登录B站并确认账号有创建的收藏夹）
            </p>
          )}

          {!isLoading && !error && favData && favData.favorites.length > 0 && !result && (
            <>
              <div className="flex items-center gap-2 mb-3">
                <input
                  type="checkbox"
                  checked={selectedIds.size === favData.favorites.length}
                  onChange={toggleAll}
                  className="w-4 h-4"
                />
                <label className="text-sm text-gray-500 cursor-pointer" onClick={toggleAll}>
                  全选 ({favData.favorites.length} 个收藏夹)
                </label>
              </div>

              <ul className="space-y-1 max-h-96 overflow-auto">
                {favData.favorites.map((fav: FavoriteItem) => (
                  <li
                    key={fav.id}
                    className="flex items-center gap-2 py-2 px-2 rounded hover:bg-gray-50 cursor-pointer"
                    onClick={() => toggleFav(fav.id)}
                  >
                    <input
                      type="checkbox"
                      checked={selectedIds.has(fav.id)}
                      onChange={() => toggleFav(fav.id)}
                      className="w-4 h-4 shrink-0"
                    />
                    <span className="text-sm flex-1 truncate">{fav.title}</span>
                    <span className="text-xs text-gray-400 shrink-0">
                      {fav.media_count} 个视频
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}

          {result && (
            <div className="py-4 text-center">
              <p
                className={`text-sm font-medium mb-2 ${
                  result.includes("失败") ? "text-red-600" : "text-green-600"
                }`}
              >
                {result}
              </p>
              {resultCollectionId && (
                <button
                  onClick={() => {
                    navigate(`/collections/${resultCollectionId}`);
                    onClose();
                  }}
                  className="px-4 py-2 bg-blue-600 text-white text-sm rounded-md hover:bg-blue-700"
                >
                  查看导入结果
                </button>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        {!result && !isLoading && favData && favData.favorites.length > 0 && (
          <div className="px-6 py-3 border-t flex justify-end">
            <button
              onClick={handleImport}
              disabled={selectedIds.size === 0 || importing}
              className="px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-md hover:bg-blue-700 disabled:opacity-50 transition-colors"
            >
              {importing ? "导入中..." : `导入 (${selectedIds.size})`}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
