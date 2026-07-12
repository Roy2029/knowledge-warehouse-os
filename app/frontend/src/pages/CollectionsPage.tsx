import { useState } from "react";
import { Link } from "react-router-dom";
import { useCollections, useCreateCollection } from "../api/hooks";

export default function CollectionsPage() {
  const { data: collections, isLoading } = useCollections();
  const createCollection = useCreateCollection();
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      await createCollection.mutateAsync({
        name: name.trim(),
        description: description.trim() || undefined,
      });
      setName("");
      setDescription("");
      setShowForm(false);
    } catch (_) {
      // error shown via mutation state
    }
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Collections</h1>
        <button
          onClick={() => setShowForm(!showForm)}
          className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700"
        >
          {showForm ? "取消" : "新建收藏夹"}
        </button>
      </div>

      {/* New Collection Form */}
      {showForm && (
        <form
          onSubmit={handleCreate}
          className="bg-white rounded-lg border p-6 mb-6"
        >
          <div className="flex gap-3 mb-3">
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="收藏夹名称"
              className="flex-1 px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
              autoFocus
            />
            <button
              type="submit"
              disabled={createCollection.isPending || !name.trim()}
              className="px-4 py-2 bg-blue-600 text-white text-sm font-medium rounded-md hover:bg-blue-700 disabled:opacity-50"
            >
              {createCollection.isPending ? "创建中..." : "创建"}
            </button>
          </div>
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="描述（可选）"
            className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          {createCollection.isError && (
            <p className="text-sm text-red-600 mt-2">
              {(createCollection.error as Error).message}
            </p>
          )}
        </form>
      )}

      {/* Collection List */}
      {isLoading ? (
        <div className="text-center py-16 text-gray-400">加载中...</div>
      ) : collections?.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          暂无收藏夹，点击上方按钮创建
        </div>
      ) : (
        <div className="grid gap-3">
          {(collections || []).map((c) => (
            <Link
              key={c.id}
              to={`/collections/${c.id}`}
              className="bg-white rounded-lg border p-5 hover:border-blue-300 hover:shadow-sm transition-all block"
            >
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-medium text-blue-600">
                    {c.name}
                  </h3>
                  {c.description && (
                    <p className="text-xs text-gray-400 mt-1">{c.description}</p>
                  )}
                </div>
                <span className="text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded">
                  {c.source_count} 条资料
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
