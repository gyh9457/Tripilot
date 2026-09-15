"""生成链路依赖的地图工具抽象。"""

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class McpToolProvider(Protocol):
    """为 LLM 生成提供真实地图工具；测试可用 Fake 注入（见 design §5 / §7）。"""

    async def list_tools(self) -> list[dict] | None:
        """返回 OpenAI tools 格式的 schema 列表；不可用时返回 None。"""
        ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """执行工具并返回文本结果；失败/超时返回空串（模型兜底）。"""
        ...
