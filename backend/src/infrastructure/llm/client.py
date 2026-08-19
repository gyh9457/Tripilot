from litellm import acompletion

from src.infrastructure.config import settings


async def llm_complete(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
) -> str:
    resolved_model = model or settings.llm_model
    if resolved_model and "/" not in resolved_model:
        # 无 provider 前缀时按 OpenAI 兼容端点路由
        resolved_model = f"openai/{resolved_model}"
    response = await acompletion(
        model=resolved_model,
        api_base=settings.llm_base_url or None,
        api_key=settings.llm_api_key or None,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.7,
        drop_params=True,
    )
    return response.choices[0].message.content
