"""生成链路依赖的地图工具抽象。"""

from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

type ToolStatus = Literal["success", "provider_failure", "policy_rejected", "invalid_arguments"]
type ToolRejectionReason = Literal[
    "tool_not_allowed",
    "contract_unavailable",
    "unauthorized_data",
    "invalid_json",
    "arguments_not_object",
    "missing_required",
    "invalid_type",
    "null_value",
    "empty_value",
    "too_long",
    "out_of_range",
    "extra_field",
    "invalid_format",
]


@dataclass(frozen=True)
class ToolExecutionResult:
    text: str
    requested: bool
    category: str
    subject: str | None = None
    count: int | None = None
    status: ToolStatus = "success"
    reason_code: str = "none"
    complete_text: str | None = None

    @property
    def local_evidence(self) -> str:
        """Prefer the complete tool response when the adapter retained it."""
        return self.complete_text if self.complete_text is not None else self.text


@runtime_checkable
class McpToolProvider(Protocol):
    """为 LLM 生成提供真实地图工具；测试可用 Fake 注入（见 design §5 / §7）。"""

    async def list_tools(self) -> list[dict] | None:
        """返回 OpenAI tools 格式的 schema 列表；不可用时返回 None。"""
        ...

    async def execute_tool(self, name: str, arguments: Any) -> ToolExecutionResult:
        """执行受控请求；本地拒绝为未出站结果，取消继续传播。"""
        ...

    async def call_tool(self, name: str, arguments: Any) -> str:
        """执行工具并返回文本结果；供应商失败返回空串，本地拒绝返回固定错误文本。"""
        ...
