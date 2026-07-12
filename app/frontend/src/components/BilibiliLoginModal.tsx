import { useState, useEffect, useCallback } from "react";
import { useGenerateQrcode, usePollLoginStatus, useLoginCheck } from "../api/hooks";

interface BilibiliLoginModalProps {
  open: boolean;
  onClose: () => void;
}

export default function BilibiliLoginModal({ open, onClose }: BilibiliLoginModalProps) {
  const [qrcodeKey, setQrcodeKey] = useState<string | null>(null);
  const [qrcodeImage, setQrcodeImage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState("正在生成二维码...");
  const [isDone, setIsDone] = useState(false);

  const generateQr = useGenerateQrcode();
  const pollStatus = usePollLoginStatus();
  const { refetch: refetchLogin } = useLoginCheck();

  // 生成二维码
  useEffect(() => {
    if (!open) return;
    setIsDone(false);
    setStatusMessage("正在生成二维码...");
    setQrcodeKey(null);
    setQrcodeImage(null);

    generateQr.mutateAsync().then((resp) => {
      setQrcodeKey(resp.qrcode_key);
      setQrcodeImage(resp.qrcode_image);
      setStatusMessage("请使用 Bilibili App 扫描二维码");
    }).catch((err) => {
      setStatusMessage(`生成二维码失败: ${err.message}`);
    });
  }, [open]);

  // 轮询扫码状态
  const poll = useCallback(async () => {
    if (!qrcodeKey) return;
    try {
      const resp = await pollStatus.mutateAsync(qrcodeKey);
      setStatusMessage(resp.message);

      if (resp.status === 0) {
        // 登录成功
        setIsDone(true);
        refetchLogin();
        setTimeout(() => onClose(), 1500);
      } else if (resp.status === 86038) {
        // 二维码过期
        setIsDone(true);
      }
    } catch (_err) {
      // 轮询错误，忽略，继续重试
    }
  }, [qrcodeKey]);

  useEffect(() => {
    if (!qrcodeKey || isDone) return;
    const interval = setInterval(poll, 2000);
    return () => clearInterval(interval);
  }, [qrcodeKey, isDone, poll]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
      <div className="bg-white rounded-lg shadow-xl w-96 p-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold">B站登录</h2>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 text-xl leading-none"
          >
            ✕
          </button>
        </div>

        <div className="flex flex-col items-center gap-4">
          {qrcodeImage ? (
            <img
              src={`data:image/png;base64,${qrcodeImage}`}
              alt="登录二维码"
              className="w-48 h-48 border rounded-md"
            />
          ) : (
            <div className="w-48 h-48 border rounded-md flex items-center justify-center text-gray-400 text-sm">
              {generateQr.isPending ? "生成中..." : "加载失败"}
            </div>
          )}

          <p
            className={`text-sm text-center ${
              isDone && statusMessage.includes("成功")
                ? "text-green-600 font-medium"
                : statusMessage.includes("过期") || statusMessage.includes("失败")
                ? "text-red-500"
                : "text-gray-500"
            }`}
          >
            {statusMessage}
          </p>

          {isDone && statusMessage.includes("过期") && (
            <button
              onClick={() => {
                setIsDone(false);
                setQrcodeKey(null);
                setQrcodeImage(null);
                setStatusMessage("正在重新生成二维码...");
                generateQr.mutateAsync().then((resp) => {
                  setQrcodeKey(resp.qrcode_key);
                  setQrcodeImage(resp.qrcode_image);
                  setStatusMessage("请使用 Bilibili App 扫描二维码");
                }).catch((err) => {
                  setStatusMessage(`重新生成失败: ${err.message}`);
                });
              }}
              className="px-4 py-2 bg-blue-600 text-white text-sm rounded-md hover:bg-blue-700"
            >
              重新生成
            </button>
          )}

          {isDone && !statusMessage.includes("过期") && !statusMessage.includes("失败") && (
            <p className="text-sm text-green-600">登录成功，即将关闭...</p>
          )}
        </div>
      </div>
    </div>
  );
}
