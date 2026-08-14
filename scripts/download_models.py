"""Research OS 模型下载脚本 —— 引导下载 Embedding / Whisper 开源模型到本地目录。

用法：
    python scripts/download_models.py                 # 下载全部默认模型
    python scripts/download_models.py --only embedding
    python scripts/download_models.py --only whisper
    python scripts/download_models.py --embedding-model BAAI/bge-small-zh-v1.5 --whisper-model Systran/faster-whisper-small

国内网络可使用 HuggingFace 镜像：
    HF_ENDPOINT=https://hf-mirror.com python scripts/download_models.py

下载完成后，参考 README「模型配置」在 .env 中指向对应目录。
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 默认模型与本地目标目录（与 README / config.py 约定一致）
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-zh-v1.5"
EMBEDDING_DIR = ROOT / "bge-small-zh"

DEFAULT_WHISPER_MODEL = "Systran/faster-whisper-small"
WHISPER_DIR = ROOT / "models" / "whisper-small"


def _download_hf(repo_id: str, local_dir: Path) -> None:
    """通过 huggingface_hub 下载模型快照到 local_dir。"""
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        raise SystemExit(
            "缺少 huggingface_hub，请先安装：pip install \"sentence-transformers\" "
            "（或单独 pip install huggingface_hub）"
        )
    local_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n>>> 下载模型: {repo_id}\n>>> 目标目录: {local_dir}")
    snapshot_download(repo_id=repo_id, local_dir=str(local_dir))
    print(f">>> 完成: {local_dir}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Research OS 模型下载脚本")
    parser.add_argument(
        "--only", choices=["embedding", "whisper"],
        help="只下载指定模型；缺省时下载全部",
    )
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--whisper-model", default=DEFAULT_WHISPER_MODEL)
    args = parser.parse_args()

    if args.only in (None, "embedding"):
        _download_hf(args.embedding_model, EMBEDDING_DIR)
    if args.only in (None, "whisper"):
        _download_hf(args.whisper_model, WHISPER_DIR)

    hints = ["全部模型下载完成。请将以下配置写入项目根目录 .env："]
    if args.only in (None, "embedding"):
        hints.append(f"  RESEARCH_OS_EMBEDDING_LOCAL_MODEL_PATH={EMBEDDING_DIR.as_posix()}")
    if args.only in (None, "whisper"):
        hints.append(f"  RESEARCH_OS_WHISPER_MODEL_DIR={WHISPER_DIR.as_posix()}")
    print("\n".join(hints))


if __name__ == "__main__":
    main()
