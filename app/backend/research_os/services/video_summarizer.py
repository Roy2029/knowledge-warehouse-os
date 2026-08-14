"""独立视频总结模块。

从 BiliNote 项目迁移，提供：
- 预算驱动的转录文本分段（TranscriptChunker）
- 单次 / 分段 LLM 总结
- 迭代合并多段结果
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from openai import AsyncOpenAI

from research_os.config import settings

logger = logging.getLogger(__name__)

# ─── Prompt 模板 ──────────────────────────────────────────────

VIDEO_SUMMARIZE_PROMPT = """你是一个专业的视频笔记助手，擅长将视频转录内容整理成清晰、有条理且信息丰富的笔记。

语言要求：
- 笔记必须使用 **中文** 撰写。
- 专有名词、技术术语保留 **英文**。

视频标题：{video_title}

视频转录分段：
---
{segment_text}
---

你的任务：
根据上面的分段转录内容，生成结构化的 Markdown 笔记：

1. **标题与分类**：为笔记生成一个概括性的主标题
2. **信息完整**：记录尽可能多的相关细节，确保内容全面
3. **去除无关内容**：省略广告、填充词、问候语
4. **保留关键细节**：重要事实、示例、结论、建议
5. **结构化组织**：使用 ## 标题划分章节，段落简短
6. **可读布局**：合理使用项目符号

请始终遵循这些规则。不要将输出包裹在代码块中。"""

VIDEO_SUMMARIZE_PROMPT_CONCISE = """你是一个专业的视频笔记助手。请将以下视频转录内容整理为简洁的中文笔记。

视频标题：{video_title}

转录内容：
---
{segment_text}
---

要求：
- 仅保留核心观点和关键结论，省略细节描述
- 使用 ## 标题组织，最多 3 个章节
- 每个要点不超过 2 句话
- 不要输出代码块"""

VIDEO_SUMMARIZE_PROMPT_BULLET = """你是一个专业的视频笔记助手。请将以下视频转录内容整理为要点笔记。

视频标题：{video_title}

转录内容：
---
{segment_text}
---

要求：
- 使用 Markdown 无序列表（- ）呈现所有关键信息
- 每个要点一行，简洁明了
- 按话题分组，使用 ## 标题
- 去除广告、寒暄等无关内容
- 不要输出代码块"""

# 提示词风格映射
PROMPT_STYLES: dict[str, str] = {
    "detailed": VIDEO_SUMMARIZE_PROMPT,
    "concise": VIDEO_SUMMARIZE_PROMPT_CONCISE,
    "bullet": VIDEO_SUMMARIZE_PROMPT_BULLET,
}

# ─── 文章 / 笔记总结 Prompt ──────────────────────────────

ARTICLE_SUMMARIZE_PROMPT = """你是一个专业的知识笔记助手。请将以下文章或笔记内容整理成结构化、信息完整的 Markdown 笔记。

## 语言要求
- 笔记必须使用 **中文** 撰写。
- 专有名词、技术术语保留 **英文**。

## 任务
根据下面的内容，生成结构化的 Markdown 笔记：

1. **标题与分类**：如果内容有标题则使用原标题，否则生成一个概括性主标题
2. **信息完整**：保留所有关键事实、数据、示例、结论和建议
3. **去除无关内容**：省略重复内容、废话、广告
4. **结构化组织**：使用 `##` 标题划分章节，段落简短
5. **可读布局**：合理使用项目符号、引用块、表格
6. **保持原意**：不要发明原文没有的信息

原文标题：{title}

原文内容：
---
{content}
---

请始终遵循这些规则。不要将输出包裹在代码块中。"""

MERGE_PROMPT = """你将收到多个来自同一视频的 Markdown 笔记片段，请合并成一份完整笔记：
- 只做合并与去重，不要发明新内容
- 保持原有标题层级与 Markdown 结构
- 保持中文输出，专有名词保留英文
- 不要使用代码块包裹输出"""


# ─── Token 估算 ───────────────────────────────────────────────


def estimate_tokens(text: str, token_ratio: float = 2.0) -> int:
    """估算文本的 token 数。

    中文: 1 字符 ≈ 2 tokens（经验值）。
    """
    return int(len(text) * token_ratio)


# ─── TranscriptChunker ────────────────────────────────────────


class TranscriptChunker:
    """预算驱动的转录文本分段器。

    基于 token 预算将转录文本切分为适合单次 LLM 调用的片段。
    使用贪心累加策略，超预算时关闭当前 chunk。
    """

    def __init__(
        self,
        max_tokens_per_chunk: int | None = None,
        token_ratio: float = 2.0,
    ) -> None:
        self.max_tokens = max_tokens_per_chunk or settings.video_summarize_max_tokens_per_chunk
        self.token_ratio = token_ratio

    def chunk(self, segments: list[dict]) -> list[str]:
        """将 segments 切分为多个 chunk 文本。

        Args:
            segments: 转录分段列表，每个元素含 content 字段。

        Returns:
            chunk 文本列表。
        """
        chunks: list[str] = []
        current_chunks: list[str] = []
        current_tokens = 0

        for seg in segments:
            text = seg.get("content", "")
            seg_tokens = estimate_tokens(text, self.token_ratio)

            # 如果当前 chunk 加上这个 segment 会超预算，关闭当前 chunk
            if current_chunks and current_tokens + seg_tokens > self.max_tokens:
                chunks.append("\n\n".join(current_chunks))
                current_chunks = []
                current_tokens = 0

            current_chunks.append(text)
            current_tokens += seg_tokens

        # 最后一个 chunk
        if current_chunks:
            chunks.append("\n\n".join(current_chunks))

        return chunks


# ─── 主流程 ───────────────────────────────────────────────────


def _create_llm_client() -> AsyncOpenAI:
    """创建视频总结专用 LLM 客户端。

    优先使用独立配置（VIDEO_SUMMARIZE_API_KEY / VIDEO_SUMMARIZE_BASE_URL），
    未配置时回退到全局 LLM 配置。
    """
    api_key = settings.video_summarize_api_key or settings.llm_api_key
    if not api_key:
        raise RuntimeError("LLM API key 未配置（RESEARCH_OS_VIDEO_SUMMARIZE_API_KEY 或 RESEARCH_OS_LLM_API_KEY）")

    base_url = settings.video_summarize_base_url or settings.llm_base_url or None

    kwargs = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url

    return AsyncOpenAI(**kwargs)


async def _summarize_single(
    text: str,
    video_title: str,
    client: AsyncOpenAI,
    model: str | None = None,
    prompt_style: str | None = None,
) -> str:
    """单次 LLM 总结调用。"""
    model_name = model or settings.video_summarize_model or settings.llm_model

    style = prompt_style or settings.video_summarize_prompt_style
    template = PROMPT_STYLES.get(style, VIDEO_SUMMARIZE_PROMPT)
    prompt = template.format(
        video_title=video_title,
        segment_text=text,
    )

    resp = await client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": "你是一个专业的视频笔记助手。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )

    content = resp.choices[0].message.content or ""
    return content.strip()


async def _merge_group(
    partials: list[str],
    client: AsyncOpenAI,
    model: str | None = None,
) -> str:
    """合并一组总结片段。"""
    model_name = model or settings.video_summarize_model or settings.llm_model

    combined = "\n\n---\n\n".join(
        f"片段 {i + 1}:\n{p}" for i, p in enumerate(partials)
    )

    resp = await client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": MERGE_PROMPT},
            {"role": "user", "content": combined},
        ],
        temperature=0.3,
    )

    content = resp.choices[0].message.content or ""
    return content.strip()


async def _merge_partials(
    partials: list[str],
    client: AsyncOpenAI,
    model: str | None = None,
    max_merge_group: int | None = None,
) -> str:
    """多轮 LLM 合并，直到只剩一个结果。

    每次合并最多 max_merge_group 个片段，迭代收敛。
    """
    if max_merge_group is None:
        max_merge_group = settings.video_summarize_merge_max_chunks

    items = list(partials)
    while len(items) > 1:
        new_items: list[str] = []
        for i in range(0, len(items), max_merge_group):
            group = items[i : i + max_merge_group]
            if len(group) == 1:
                new_items.append(group[0])
            else:
                merged = await _merge_group(group, client, model)
                new_items.append(merged)
                logger.info(
                    "Merged %d partials → %d chars",
                    len(group),
                    len(merged),
                )
        items = new_items
    return items[0]


async def summarize_transcript(
    transcript_segments: list[dict],
    video_title: str = "",
    model: str | None = None,
    max_tokens_per_chunk: int | None = None,
    prompt_style: str | None = None,
) -> str:
    """主入口：转录文本 → 结构化 Markdown 笔记。

    Args:
        transcript_segments: 转录分段列表（来自 faster-whisper）。
        video_title: 视频标题。
        model: LLM 模型名，为空则使用 config 默认值。
        max_tokens_per_chunk: 每段最大 token 数，为空则使用 config 默认值。
        prompt_style: 提示词风格 (detailed/concise/bullet)，为空则使用 config 默认值。

    Returns:
        完整的结构化 Markdown 笔记。
    """
    if not transcript_segments:
        raise ValueError("transcript_segments is empty")

    client = _create_llm_client()

    # 拼接文本估算 token
    full_text = "\n\n".join(seg.get("content", "") for seg in transcript_segments)
    total_tokens = estimate_tokens(full_text)

    chunker = TranscriptChunker(max_tokens_per_chunk=max_tokens_per_chunk)
    threshold = chunker.max_tokens

    logger.info(
        "Video summarization: %d segments, ~%d tokens, threshold=%d",
        len(transcript_segments),
        total_tokens,
        threshold,
    )

    if total_tokens <= threshold:
        # 短视频：单次调用
        logger.info("Short video — single-shot summarization")
        result = await _summarize_single(full_text, video_title, client, model, prompt_style)
        return result

    # 长视频：分段 → 逐段总结 → 迭代合并
    logger.info("Long video — chunking into segments")
    chunks = chunker.chunk(transcript_segments)
    logger.info("Split into %d chunks", len(chunks))

    import asyncio

    async def _summarize_chunk(i: int, chunk: str) -> str:
        logger.info("Summarizing chunk %d/%d (~%d tokens)", i + 1, len(chunks), estimate_tokens(chunk))
        return await _summarize_single(chunk, video_title, client, model, prompt_style)

    partials: list[str] = await asyncio.gather(
        *(_summarize_chunk(i, chunk) for i, chunk in enumerate(chunks))
    )

    if len(partials) == 1:
        return partials[0]

    logger.info("Merging %d partials", len(partials))
    result = await _merge_partials(partials, client, model)
    return result


async def summarize_article(
    text: str,
    title: str = "",
    model: str | None = None,
    max_chars: int | None = None,
) -> str:
    """文章 / 笔记内容 LLM 总结入口。

    适用于小红书笔记、文章等纯文本内容的总结。
    如果内容较短（低于 max_chars），单次调用即可完成。

    Args:
        text: 文章正文内容。
        title: 文章标题。
        model: LLM 模型名，为空则使用 config 默认值。
        max_chars: 单次调用的最大字符数，超过此长度自动截断前部。

    Returns:
        结构化 Markdown 总结。
    """
    if not text:
        raise ValueError("text is empty")

    client = _create_llm_client()
    model_name = model or settings.video_summarize_model or settings.llm_model

    # 如果内容太长，截断前部（保留最新内容，文章通常后部更重要）
    if max_chars is None:
        max_chars = 8000
    if len(text) > max_chars:
        text = text[-max_chars:]
        logger.info("Article text truncated to %d chars (tail)", max_chars)

    prompt = ARTICLE_SUMMARIZE_PROMPT.format(
        title=title or "未命名笔记",
        content=text,
    )

    resp = await client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": "你是一个专业的知识笔记助手。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )

    result = resp.choices[0].message.content or ""
    return result.strip()
