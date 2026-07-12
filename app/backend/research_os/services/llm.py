"""LLM 服务层 —— 统一 LLM 调用抽象，支持 OpenAI 兼容 API。"""

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, TypeVar

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from research_os.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMServiceError(Exception):
    """LLM 服务调用失败。"""

    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__(message)
        self.original_error = original_error


class LLMProvider(ABC):
    """LLM Provider 抽象基类。"""

    @abstractmethod
    async def chat(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        output_schema: type[T] | None = None,
        model: str | None = None,
        temperature: float = 0.3,
    ) -> Any:
        """发送 prompt 并返回结构化输出。

        Args:
            prompt: 用户 prompt。
            system_prompt: 系统 prompt。
            output_schema: 可选的 Pydantic schema，用于结构化输出解析。
            model: 模型名称（不传则使用 settings.llm_model）。
            temperature: 生成温度。

        Returns:
            如果提供 output_schema，返回 Pydantic 实例；否则返回原始文本。
        """
        ...

    @abstractmethod
    async def chat_stream(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> AsyncIterator[str]:
        """流式返回文本（V1 预留）。"""
        ...


class OpenAIProvider(LLMProvider):
    """OpenAI 兼容 API Provider。

    支持 OpenAI 和所有兼容的 API endpoint（如本地 LM Studio、Ollama 等）。
    """

    MAX_RETRIES = 3
    RETRY_DELAYS = [1.0, 2.0, 4.0]  # 指数退避：1s, 2s, 4s

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        default_model: str | None = None,
    ):
        self.api_key = api_key or settings.llm_api_key or "sk-placeholder"
        self.base_url = base_url or settings.llm_base_url if hasattr(settings, "llm_base_url") else None
        self.default_model = default_model or settings.llm_model

        # 构建 OpenAI 客户端
        client_kwargs: dict[str, Any] = {"api_key": self.api_key}
        if self.base_url:
            client_kwargs["base_url"] = self.base_url
        # 读取 OPENAI_BASE_URL 环境变量（在 settings 中读取或直接 fallback）
        import os
        env_base_url = os.environ.get("OPENAI_BASE_URL") or os.environ.get("LLM_BASE_URL")
        if env_base_url and "base_url" not in client_kwargs:
            client_kwargs["base_url"] = env_base_url
        if not client_kwargs.get("base_url") and hasattr(settings, "llm_base_url") and settings.llm_base_url:
            client_kwargs["base_url"] = settings.llm_base_url

        env_api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY")
        if env_api_key:
            client_kwargs["api_key"] = env_api_key

        self.client = AsyncOpenAI(**client_kwargs)

    async def chat(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        output_schema: type[T] | None = None,
        model: str | None = None,
        temperature: float = 0.3,
    ) -> Any:
        model_name = model or self.default_model

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        # 构建请求参数
        request_kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "temperature": temperature,
        }

        # 结构化输出
        if output_schema is not None:
            request_kwargs["response_format"] = {"type": "json_object"}
            # 生成简洁的输出示例（而非完整 JSON Schema），避免 LLM 误把
            # {"properties": {...}} 包装层当作输出格式
            example = _schema_to_example(output_schema)
            schema_instruction = (
                f"\n\n请严格按照以下 JSON 格式返回，不要包含其他内容：\n"
                f"```json\n{example}\n```"
            )
            if messages[0]["role"] == "system":
                messages[0]["content"] += schema_instruction
            else:
                messages.insert(0, {"role": "system", "content": schema_instruction.strip()})

        last_error: Exception | None = None

        for attempt in range(self.MAX_RETRIES):
            start_time = time.monotonic()
            try:
                logger.info("LLM call: model=%s, attempt=%d/%d", model_name, attempt + 1, self.MAX_RETRIES)
                response = await self.client.chat.completions.create(**request_kwargs)
                elapsed = time.monotonic() - start_time

                content = response.choices[0].message.content or ""
                usage = response.usage

                logger.info(
                    "LLM call success: model=%s, elapsed=%.2fs, "
                    "prompt_tokens=%s, completion_tokens=%s",
                    model_name,
                    elapsed,
                    usage.prompt_tokens if usage else "N/A",
                    usage.completion_tokens if usage else "N/A",
                )

                if output_schema is not None:
                    return _parse_json_response(content, output_schema)
                return content

            except Exception as exc:
                elapsed = time.monotonic() - start_time
                last_error = exc
                logger.warning(
                    "LLM call failed: model=%s, attempt=%d/%d, elapsed=%.2fs, error=%s",
                    model_name,
                    attempt + 1,
                    self.MAX_RETRIES,
                    elapsed,
                    exc,
                )

                if attempt < self.MAX_RETRIES - 1:
                    delay = self.RETRY_DELAYS[attempt]
                    logger.info("Retrying in %.1fs...", delay)
                    await asyncio.sleep(delay)
                else:
                    logger.error("LLM call exhausted retries: model=%s, error=%s", model_name, exc)

        raise LLMServiceError(
            f"LLM 调用失败（{model_name}，重试 {self.MAX_RETRIES} 次后仍失败）",
            original_error=last_error,
        )

    async def chat_stream(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
    ) -> AsyncIterator[str]:
        model_name = model or self.default_model

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            stream = await self.client.chat.completions.create(
                model=model_name,
                messages=messages,
                stream=True,
            )
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as exc:
            raise LLMServiceError(f"LLM 流式调用失败: {exc}", original_error=exc)


def _schema_to_json_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """将 Pydantic schema 转为 JSON Schema dict。"""
    return schema.model_json_schema()


def _schema_to_example(schema: type[BaseModel]) -> str:
    """从 Pydantic model 生成简洁的输出示例（给 LLM 参考用）。

    不会生成完整 JSON Schema（含 properties/type/title 元信息），
    而是生成一个直观的示例输出，避免 LLM 误把 JSON Schema 的
    {"properties": {...}} 包装层当作输出格式。

    支持 Pydantic 子模型（通过 $defs + $ref），会递归展开生成示例值。
    """
    json_schema = schema.model_json_schema()
    defs = json_schema.get("$defs", {})
    props = json_schema.get("properties", {})

    def _resolve(schema_or_ref: dict) -> dict:
        """解析 $ref 引用，返回实际的 schema 定义。"""
        if "$ref" in schema_or_ref:
            ref_path = schema_or_ref["$ref"]
            # "$ref": "#/$defs/ReadingOrderItem"
            # 从根开始导航：root = {"$defs": {...}, "properties": {...}}
            parts = ref_path.split("/")
            node: Any = json_schema
            for part in parts:
                if part == "#":
                    continue
                node = node.get(part, {}) if isinstance(node, dict) else {}
            return node if isinstance(node, dict) else {}
        return schema_or_ref

    def _example_value(prop_schema: dict) -> Any:
        """根据 JSON Schema 属性定义生成占位示例值。"""
        prop = _resolve(prop_schema)

        # 处理 nullable（anyOf 中排除 null）
        if "anyOf" in prop:
            for opt in prop["anyOf"]:
                if opt.get("type") != "null":
                    return _example_value(opt)
            return None

        typ = prop.get("type", "string")

        if typ == "array":
            items = prop.get("items", {})
            return [_example_value(items)] if items else ["item"]

        elif typ == "object":
            nested = prop.get("properties", {})
            if nested:
                return {k: _example_value(v) for k, v in nested.items()}
            return {"key": "value"}

        elif typ == "string":
            return "string"

        elif typ == "integer":
            # 有 minimum 约束时用该值，否则用 1
            mn = prop.get("minimum")
            return mn if mn is not None else 0

        elif typ == "number":
            return 0.0

        elif typ == "boolean":
            return True

        return "..."

    example: dict[str, Any] = {}
    for field_name, field_schema in props.items():
        example[field_name] = _example_value(field_schema)

    return json.dumps(example, ensure_ascii=False, indent=2)


def _parse_json_response(content: str, schema: type[T]) -> T:
    """解析 LLM 返回的 JSON 为 Pydantic 实例。"""
    # 尝试提取 JSON（处理 markdown 代码块包裹等情况）
    content = content.strip()
    if content.startswith("```"):
        # 移除 markdown 代码块标记
        lines = content.split("\n")
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        content = "\n".join(lines)

    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LLMServiceError(f"LLM 返回的不是有效 JSON: {exc}") from exc

    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        raise LLMServiceError(f"LLM 返回的 JSON 不符合预期 schema: {exc}") from exc


# 全局 LLM provider 单例
_llm_provider: LLMProvider | None = None


def get_llm_provider() -> LLMProvider:
    """获取全局 LLM provider 单例。"""
    global _llm_provider
    if _llm_provider is None:
        # 根据配置决定使用哪个 provider
        if settings.llm_provider == "openai":
            _llm_provider = OpenAIProvider()
        else:
            # 默认使用 OpenAI 兼容接口
            _llm_provider = OpenAIProvider()
    return _llm_provider


def set_llm_provider(provider: LLMProvider | None) -> None:
    """设置全局 LLM provider（测试用；传 None 重置为默认）。"""
    global _llm_provider
    _llm_provider = provider
