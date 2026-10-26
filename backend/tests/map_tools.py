"""Independent supplier contract fixture and structured provider test doubles."""

import copy
import json
from pathlib import Path

from src.domain.interfaces.mcp import ToolExecutionResult

TOOLS = json.loads((Path(__file__).parent / "fixtures/amap_tools_0_0_8.json").read_text())


def schemas():
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool["description"],
                "parameters": copy.deepcopy(tool["inputSchema"]),
            },
        }
        for tool in TOOLS
    ]


def schema(name):
    return next(
        tool["function"]["parameters"] for tool in schemas() if tool["function"]["name"] == name
    )


def execution(text):
    return ToolExecutionResult(
        text, True, "unknown" if text else "empty", status="success" if text else "provider_failure"
    )
