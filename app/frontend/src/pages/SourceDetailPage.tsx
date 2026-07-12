import { useState } from "react";
import { useParams, Link, useNavigate } from "react-router-dom";
import { useSource, useRetrySource, useProcessSource, useContinueSource, useDeleteSource, useExportSource, useOpenFolder } from "../api/hooks";
import type { PipelineJob } from "../api/types";
import StatusBadge from "../components/StatusBadge";

export default function SourceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { data: source, isLoading } = useSource(id);
  const retrySource = useRetrySource();
  const processSource = useProcessSource();
  const continueSource = useContinueSource();
  const deleteSource = useDeleteSource();
  const exportSource = useExportSource();
  const openFolder = useOpenFolder();
  const [exportMsg, setExportMsg] = useState<string | null>(null);
  const [exportDir, setExportDir] = useState<string | null>(null);

  if (isLoading) {
    return <div className="text-center py-16 text-gray-400">加载中...</div>;
  }
  if (!source) {
    return <div className="text-center py-16 text-gray-400">Source 不存在</div>;
  }

  const canContinue = source.status === "parsed" || source.status === "chunked";
  const failedJobs = source.pipeline_jobs.filter((j) => j.status === "failed");

  const handleBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/processing");
  };

  const handleDelete = () => {
    if (confirm("确定删除此 Source？所有关联的文档、分块和处理记录也将被删除。此操作不可恢复。")) {
      deleteSource.mutate(source.id, {
        onSuccess: () => {
          navigate("/processing");
        },
      });
    }
  };

  return (
    <div>
      <button
        onClick={handleBack}
        className="text-sm text-blue-600 hover:underline mb-4 inline-block"
      >
        ← 返回
      </button>

      {exportMsg && (
        <div className="mb-4 px-4 py-3 bg-green-50 border border-green-200 rounded text-sm text-green-700 flex items-center justify-between">
          <span>{exportMsg}</span>
          <div className="flex items-center gap-2 ml-2">
            {exportDir && (
              <button
                onClick={() => openFolder.mutate(exportDir)}
                disabled={openFolder.isPending}
                className="px-2 py-1 text-xs bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-50"
              >
                {openFolder.isPending ? "打开中..." : "📂 打开文件夹"}
              </button>
            )}
            <button onClick={() => { setExportMsg(null); setExportDir(null); }} className="text-green-500 hover:text-green-700 font-bold">✕</button>
          </div>
        </div>
      )}

      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">{source.title || "(无标题)"}</h1>
        <div className="flex gap-2">
          <button
            onClick={handleDelete}
            disabled={deleteSource.isPending}
            className="px-3 py-1.5 text-sm text-red-600 border border-red-200 rounded hover:bg-red-50"
          >
            {deleteSource.isPending ? "删除中..." : "删除"}
          </button>
          <button
            onClick={() => {
              setExportMsg(null);
              exportSource.mutate(
                { id: source.id },
                {
                  onSuccess: (data) => {
                    setExportMsg(data.message);
                    setExportDir(data.target_dir);
                  },
                }
              );
            }}
            disabled={exportSource.isPending}
            className="px-3 py-1.5 text-sm text-green-600 border border-green-200 rounded hover:bg-green-50 disabled:opacity-50"
            title="导出所有文档为 Markdown 文件"
          >
            {exportSource.isPending ? "导出中..." : "导出到本地"}
          </button>
          {failedJobs.length > 0 && (
            <button
              onClick={() => retrySource.mutate(source.id)}
              disabled={retrySource.isPending}
              className="px-3 py-1.5 text-sm text-red-600 border border-red-200 rounded hover:bg-red-50"
            >
              重试失败任务
            </button>
          )}
          {canContinue && (
            <button
              onClick={() => continueSource.mutate(source.id)}
              disabled={continueSource.isPending}
              className="px-3 py-1.5 text-sm bg-green-600 text-white rounded hover:bg-green-700"
              title="触发分块和向量化处理"
            >
              继续处理
            </button>
          )}
          <button
            onClick={() => processSource.mutate(source.id)}
            disabled={processSource.isPending}
            className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700"
          >
            开始处理
          </button>
        </div>
      </div>

      {/* 基本信息 */}
      <section className="bg-white rounded-lg border p-6 mb-6">
        <h2 className="text-sm font-medium text-gray-500 mb-3">基本信息</h2>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
          <InfoItem label="URL" value={source.url} />
          <InfoItem label="平台" value={source.platform} />
          <InfoItem label="状态" value={<StatusBadge status={source.status} />} />
          <InfoItem label="创建时间" value={source.created_at?.slice(0, 19).replace("T", " ")} />
        </dl>
      </section>

      {/* 处理时间线 */}
      <section className="bg-white rounded-lg border p-6 mb-6">
        <h2 className="text-sm font-medium text-gray-500 mb-3">
          处理流水线 ({source.pipeline_jobs.length})
        </h2>
        {source.pipeline_jobs.length === 0 ? (
          <p className="text-sm text-gray-400">暂无处理任务</p>
        ) : (
          <div className="space-y-2">
            {source.pipeline_jobs.map((job) => (
              <JobCard key={job.id} job={job} />
            ))}
          </div>
        )}
      </section>

      {/* Document 列表 */}
      <section className="bg-white rounded-lg border p-6">
        <h2 className="text-sm font-medium text-gray-500 mb-3">
          文档 ({source.documents.length})
        </h2>
        {source.documents.length === 0 ? (
          <p className="text-sm text-gray-400">暂无文档</p>
        ) : (
          <ul className="divide-y">
            {source.documents.map((doc) => (
              <li key={doc.id} className="py-2 flex items-center justify-between">
                <div>
                  <p className="text-sm font-medium">{doc.title || doc.id}</p>
                  <p className="text-xs text-gray-400">
                    {doc.parser} · Quality: {doc.quality_score?.toFixed(2)} ·{" "}
                    {doc.created_at?.slice(0, 10)}
                  </p>
                </div>
                <Link
                  to={`/documents/${doc.id}`}
                  className="text-sm text-blue-600 hover:underline"
                >
                  查看正文
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function JobCard({ job }: { job: PipelineJob }) {
  const [showLog, setShowLog] = useState(false);
  const duration = job.started_at && job.finished_at
    ? ((new Date(job.finished_at).getTime() - new Date(job.started_at).getTime()) / 1000).toFixed(1) + "s"
    : "-";

  return (
    <div className="border rounded p-3 text-sm">
      <div className="flex items-center justify-between mb-1">
        <div className="flex items-center gap-2">
          <span className="font-medium">{job.job_type}</span>
          <JobStatusBadge status={job.status} />
        </div>
        <span className="text-xs text-gray-400">
          尝试 {job.attempts}/{job.max_attempts} · 耗时 {duration}
        </span>
      </div>
      {job.error_message && (
        <p className="text-xs text-red-600 mt-1 mb-1">{job.error_message}</p>
      )}
      <div className="flex gap-3 text-xs text-gray-400">
        {job.started_at && <span>开始: {job.started_at.slice(0, 19).replace("T", " ")}</span>}
        {job.log_path && (
          <button
            onClick={() => setShowLog(!showLog)}
            className="text-blue-600 hover:underline"
          >
            {showLog ? "收起日志" : "查看日志"}
          </button>
        )}
      </div>
      {showLog && (
        <div className="mt-2 p-2 bg-gray-50 rounded text-xs font-mono whitespace-pre-wrap max-h-40 overflow-auto">
          {job.log_path || "日志暂无内容"}
        </div>
      )}
    </div>
  );
}

function InfoItem({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <>
      <dt className="text-gray-400">{label}</dt>
      <dd className="truncate">{value || "-"}</dd>
    </>
  );
}

function JobStatusBadge({ status }: { status: string }) {
  const colors: Record<string, string> = {
    pending: "bg-gray-100 text-gray-500",
    running: "bg-blue-100 text-blue-700",
    success: "bg-green-100 text-green-700",
    failed: "bg-red-100 text-red-700",
    retrying: "bg-orange-100 text-orange-700",
  };
  return (
    <span className={`inline-block px-1.5 py-0.5 rounded text-xs ${colors[status] || "bg-gray-100 text-gray-500"}`}>
      {status}
    </span>
  );
}
