import { useState, useEffect } from "react";
import {
  useExportDir,
  useSetExportDir,
  useLLMConfig,
  useSetLLMConfig,
  useSummarizeConfig,
  useSetSummarizeConfig,
} from "../api/hooks";

interface Props {
  open: boolean;
  onClose: () => void;
}

type Tab = "llm" | "summarize" | "export";

const TABS: { key: Tab; label: string }[] = [
  { key: "llm", label: "LLM 配置" },
  { key: "summarize", label: "视频总结" },
  { key: "export", label: "导出目录" },
];

const PROMPT_STYLES = [
  { value: "detailed", label: "详细笔记（完整结构化 Markdown）" },
  { value: "concise", label: "简洁笔记（核心观点，最多3章）" },
  { value: "bullet", label: "要点列表（按话题分组的 bullet points）" },
];

export default function SettingsModal({ open, onClose }: Props) {
  const [tab, setTab] = useState<Tab>("llm");

  // ---- LLM Config ----
  const { data: llm, isLoading: llmLoading } = useLLMConfig();
  const setLLM = useSetLLMConfig();
  const [llmApiKey, setLLMApiKey] = useState("");
  const [llmBaseUrl, setLLMBaseUrl] = useState("");
  const [llmModel, setLLMModel] = useState("");
  const [llmMsg, setLLMMsg] = useState<string | null>(null);

  useEffect(() => {
    if (llm) {
      setLLMBaseUrl(llm.base_url || "");
      setLLMModel(llm.model || "");
    }
  }, [llm]);

  // ---- Summarize Config ----
  const { data: summarize, isLoading: sumLoading } = useSummarizeConfig();
  const setSummarize = useSetSummarizeConfig();
  const [sumEnabled, setSumEnabled] = useState(true);
  const [sumStyle, setSumStyle] = useState("detailed");
  const [sumApiKey, setSumApiKey] = useState("");
  const [sumBaseUrl, setSumBaseUrl] = useState("");
  const [sumModel, setSumModel] = useState("");
  const [sumMsg, setSumMsg] = useState<string | null>(null);

  useEffect(() => {
    if (summarize) {
      setSumEnabled(summarize.enabled);
      setSumStyle(summarize.prompt_style || "detailed");
      setSumBaseUrl(summarize.base_url || "");
      setSumModel(summarize.model || "");
    }
  }, [summarize]);

  // ---- Export Dir ----
  const { data: exportDirData, isLoading: exportLoading } = useExportDir();
  const setExportDir = useSetExportDir();
  const [exportPath, setExportPath] = useState("");
  const [exportMsg, setExportMsg] = useState<string | null>(null);

  useEffect(() => {
    if (exportDirData?.export_dir) {
      setExportPath(exportDirData.export_dir);
    }
  }, [exportDirData]);

  if (!open) return null;

  // ---- Handlers ----
  const handleSaveLLM = async () => {
    try {
      const data: Record<string, string> = {};
      if (llmBaseUrl.trim()) data.base_url = llmBaseUrl.trim();
      if (llmModel.trim()) data.model = llmModel.trim();
      if (llmApiKey.trim()) data.api_key = llmApiKey.trim();

      await setLLM.mutateAsync(data as any);
      setLLMMsg("LLM 配置已更新");
      setLLMApiKey("");
    } catch (err: any) {
      setLLMMsg(`保存失败: ${err?.message || "未知错误"}`);
    }
  };

  const handleSaveSummarize = async () => {
    try {
      const payload: Record<string, any> = {
        enabled: sumEnabled,
        prompt_style: sumStyle,
        model: sumModel.trim() || undefined,
      };
      if (sumApiKey.trim()) payload.api_key = sumApiKey.trim();
      if (sumBaseUrl.trim()) payload.base_url = sumBaseUrl.trim();

      await setSummarize.mutateAsync(payload as any);
      setSumMsg("视频总结配置已更新");
      setSumApiKey("");
    } catch (err: any) {
      setSumMsg(`保存失败: ${err?.message || "未知错误"}`);
    }
  };

  const handleSaveExport = async () => {
    if (!exportPath.trim()) return;
    try {
      const result = await setExportDir.mutateAsync(exportPath.trim());
      setExportMsg(`导出目录已更新为: ${result.export_dir}`);
    } catch (err: any) {
      setExportMsg(`保存失败: ${err?.message || "未知错误"}`);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
      <div className="bg-white rounded-lg shadow-xl p-6 w-full max-w-lg max-h-[80vh] flex flex-col">
        <h3 className="text-lg font-medium mb-4">设置</h3>

        {/* Tabs */}
        <div className="flex gap-1 border-b mb-4">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`px-4 py-2 text-sm rounded-t border-b-2 transition-colors ${
                tab === t.key
                  ? "border-blue-500 text-blue-600 font-medium bg-blue-50"
                  : "border-transparent text-gray-500 hover:text-gray-700"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="overflow-y-auto flex-1 space-y-4">
          {/* ──── LLM 配置 ──── */}
          {tab === "llm" && (
            <>
              {llmLoading ? (
                <p className="text-sm text-gray-400">加载中...</p>
              ) : (
                <>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      API Key
                    </label>
                    <input
                      type="password"
                      value={llmApiKey}
                      onChange={(e) => setLLMApiKey(e.target.value)}
                      placeholder={llm?.api_key ? "留空则不修改" : "sk-..."}
                      className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    <p className="text-xs text-gray-400 mt-1">
                      {llm?.api_key
                        ? `当前: ${llm.api_key}`
                        : "用于调用 LLM API 的密钥"}
                    </p>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      API 地址 (Base URL)
                    </label>
                    <input
                      type="text"
                      value={llmBaseUrl}
                      onChange={(e) => setLLMBaseUrl(e.target.value)}
                      placeholder="https://api.deepseek.com/v1"
                      className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    <p className="text-xs text-gray-400 mt-1">
                      兼容 OpenAI API 的服务端点
                    </p>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      模型名称
                    </label>
                    <input
                      type="text"
                      value={llmModel}
                      onChange={(e) => setLLMModel(e.target.value)}
                      placeholder="deepseek-v4-flash"
                      className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    <p className="text-xs text-gray-400 mt-1">
                      用于学习模块和视频总结的默认模型
                    </p>
                  </div>
                </>
              )}

              {llmMsg && (
                <div
                  className={`px-3 py-2 rounded text-sm ${
                    llmMsg.startsWith("保存失败")
                      ? "bg-red-50 text-red-700"
                      : "bg-green-50 text-green-700"
                  }`}
                >
                  {llmMsg}
                </div>
              )}

              <div className="flex justify-end">
                <button
                  onClick={handleSaveLLM}
                  disabled={setLLM.isPending}
                  className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  {setLLM.isPending ? "保存中..." : "保存"}
                </button>
              </div>
            </>
          )}

          {/* ──── 视频总结配置 ──── */}
          {tab === "summarize" && (
            <>
              {sumLoading ? (
                <p className="text-sm text-gray-400">加载中...</p>
              ) : (
                <>
                  <div className="flex items-center justify-between">
                    <div>
                      <label className="text-sm font-medium text-gray-700">
                        启用 LLM 视频总结
                      </label>
                      <p className="text-xs text-gray-400">
                        关闭后视频转写后跳过 AI 总结步骤，直接进入分块索引
                      </p>
                    </div>
                    <button
                      onClick={() => setSumEnabled(!sumEnabled)}
                      className={`relative w-11 h-6 rounded-full transition-colors ${
                        sumEnabled ? "bg-blue-600" : "bg-gray-300"
                      }`}
                    >
                      <span
                        className={`absolute top-0.5 w-5 h-5 rounded-full bg-white shadow transition-transform ${
                          sumEnabled ? "translate-x-5" : "translate-x-0.5"
                        }`}
                      />
                    </button>
                  </div>

                  {sumEnabled && (
                    <>
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          API Key（独立，可选）
                        </label>
                        <input
                          type="password"
                          value={sumApiKey}
                          onChange={(e) => setSumApiKey(e.target.value)}
                          placeholder={summarize?.api_key ? "留空则不修改" : "为空则使用全局 LLM API Key"}
                          className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <p className="text-xs text-gray-400 mt-1">
                          {summarize?.api_key
                            ? `当前: ${summarize.api_key}`
                            : "可为视频总结单独配置 API Key"}
                        </p>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          API 地址（独立，可选）
                        </label>
                        <input
                          type="text"
                          value={sumBaseUrl}
                          onChange={(e) => setSumBaseUrl(e.target.value)}
                          placeholder="为空则使用全局 LLM Base URL"
                          className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <p className="text-xs text-gray-400 mt-1">
                          视频总结可调用不同的服务端点
                        </p>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          模型名称
                        </label>
                        <input
                          type="text"
                          value={sumModel}
                          onChange={(e) => setSumModel(e.target.value)}
                          placeholder="留空则使用全局 LLM 默认模型"
                          className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <p className="text-xs text-gray-400 mt-1">
                          视频总结可选用不同模型（如更便宜的模型处理长视频）
                        </p>
                      </div>

                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          笔记风格
                        </label>
                        <select
                          value={sumStyle}
                          onChange={(e) => setSumStyle(e.target.value)}
                          className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                        >
                          {PROMPT_STYLES.map((ps) => (
                            <option key={ps.value} value={ps.value}>
                              {ps.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </>
                  )}
                </>
              )}

              {sumMsg && (
                <div
                  className={`px-3 py-2 rounded text-sm ${
                    sumMsg.startsWith("保存失败")
                      ? "bg-red-50 text-red-700"
                      : "bg-green-50 text-green-700"
                  }`}
                >
                  {sumMsg}
                </div>
              )}

              <div className="flex justify-end">
                <button
                  onClick={handleSaveSummarize}
                  disabled={setSummarize.isPending}
                  className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  {setSummarize.isPending ? "保存中..." : "保存"}
                </button>
              </div>
            </>
          )}

          {/* ──── 导出目录 ──── */}
          {tab === "export" && (
            <>
              {exportLoading ? (
                <p className="text-sm text-gray-400">加载中...</p>
              ) : (
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    默认导出目录
                  </label>
                  <input
                    type="text"
                    value={exportPath}
                    onChange={(e) => setExportPath(e.target.value)}
                    placeholder="例如: D:\Exports"
                    className="w-full px-3 py-2 border rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <p className="text-xs text-gray-400 mt-1">
                    导出的 Markdown 文件将保存到此目录
                  </p>
                </div>
              )}

              {exportMsg && (
                <div
                  className={`px-3 py-2 rounded text-sm ${
                    exportMsg.startsWith("保存失败")
                      ? "bg-red-50 text-red-700"
                      : "bg-green-50 text-green-700"
                  }`}
                >
                  {exportMsg}
                </div>
              )}

              <div className="flex justify-end">
                <button
                  onClick={handleSaveExport}
                  disabled={setExportDir.isPending || !exportPath.trim()}
                  className="px-3 py-1.5 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                >
                  {setExportDir.isPending ? "保存中..." : "保存"}
                </button>
              </div>
            </>
          )}
        </div>

        <div className="flex justify-end mt-4 pt-3 border-t">
          <button
            onClick={onClose}
            className="px-3 py-1.5 text-sm border border-gray-300 rounded hover:bg-gray-50"
          >
            关闭
          </button>
        </div>
      </div>
    </div>
  );
}
