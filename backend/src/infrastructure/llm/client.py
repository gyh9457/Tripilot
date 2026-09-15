from typing import cast

from litellm import ModelResponse, acompletion

from src.infrastructure.config import settings


def _resolve_model(model: str | None) -> str:
    """解析模型标识：无 provider 前缀时按 OpenAI 兼容端点路由。

    供 `llm_complete` 与 `llm_chat` 共用，避免重复实现。
    """
    resolved = model or settings.llm_model
    if resolved and "/" not in resolved:
        resolved = f"openai/{resolved}"
    return resolved


async def llm_complete(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
) -> str:
    response = cast(
        ModelResponse,
        await acompletion(
            model=_resolve_model(model),
            api_base=settings.llm_base_url or None,
            api_key=settings.llm_api_key or None,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            stream=False,
            drop_params=True,
            timeout=120,
        ),
    )
    content = response.choices[0].message.content
    if content is None:
        raise RuntimeError("LLM 返回内容为空")
    return content


async def llm_chat(
    messages: list[dict],
    *,
    tools: list[dict] | None = None,
    model: str | None = None,
) -> ModelResponse:
    """带工具调用的模型对话，返回完整 `ModelResponse`（含 `tool_calls`）。

    仅用于需要工具调用的生成链路；纯文本场景仍用 `llm_complete`。
    """
    return cast(
        ModelResponse,
        await acompletion(
            model=_resolve_model(model),
            api_base=settings.llm_base_url or None,
            api_key=settings.llm_api_key or None,
            messages=messages,
            tools=tools,
            tool_choice="auto" if tools else None,
            temperature=0.7,
            stream=False,
            drop_params=True,
            timeout=120,
        ),
    )
