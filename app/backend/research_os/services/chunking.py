"""文本分块服务 —— 句子边界感知的固定大小分块。"""

import re
from research_os.config import settings

# 句子边界：中文标点、英文标点、换行
_SENTENCE_BOUNDARY = re.compile(r"[。！？\.\!\?\n]")


def split_text(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[str]:
    """将文本按句子边界感知的固定大小分块。

    Args:
        text: 输入文本。
        chunk_size: 每块最大字符数，默认使用 settings.chunk_size。
        chunk_overlap: 相邻块重叠字符数，默认使用 settings.chunk_overlap。

    Returns:
        分块文本列表。
    """
    if chunk_size is None:
        chunk_size = settings.chunk_size
    if chunk_overlap is None:
        chunk_overlap = settings.chunk_overlap

    if not text or not text.strip():
        return []

    # 短文本不分块
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0

    while start < len(text):
        end = start + chunk_size

        if end >= len(text):
            # 最后一个块
            chunks.append(text[start:])
            break

        # 在 [start + chunk_size - chunk_overlap, start + chunk_size] 范围内找最佳句子边界
        search_start = max(start, end - chunk_overlap)
        chunk_text = text[search_start:end]

        # 从后向前找最后一个句子边界
        best_boundary = -1
        for match in re.finditer(_SENTENCE_BOUNDARY, chunk_text):
            best_boundary = match.end()  # 包含分隔符

        if best_boundary > 0:
            # 找到合适边界，切割（全局位置 = search_start + best_boundary）
            cut_pos = search_start + best_boundary
        else:
            # 退化：在 end 处直接切割
            cut_pos = end

        chunk = text[start:cut_pos].strip()
        if chunk:
            chunks.append(chunk)

        # 下一个块的起始位置 = 切割位置 - overlap（但不回退）
        start = max(start + 1, cut_pos - chunk_overlap)  # 至少前进 1 个字符避免死循环

    return chunks
