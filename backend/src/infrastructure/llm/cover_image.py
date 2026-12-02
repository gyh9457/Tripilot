"""行程封面图解析（trip-cover-image）。

在 LLM 产出 `TripPlan` 之后、持久化之前运行：为每个含 POI 的日程尽力确定一个
地图服务 POI 图片地址，写入 `DayPlan.cover_image`。

两条路径（见 design D2）：
- **复用**：扫描 `plan_itinerary` 一并返回的 `messages`（含地图工具结果文本），
  取出其中出现过的、落在白名单域名下的图片 URL 直接复用，零额外调用。
- **兜底**：已采集结果无可用图时，对当日代表性 POI 用 `maps_text_search` 定向
  补取至多 1 次；失败/无图则保持 None。绝不抛错中断生成。

注意：两条路径依赖同一能力（amap 工具结果是否含图片 URL）。若实测该能力不存在，
两者同时失效，`cover_image` 恒为 None——仍满足 spec（不阻塞生成、前端回退占位）。
"""

import logging
import re
from urllib.parse import urlparse

from opentelemetry import trace

from src.domain.exceptions import ModelAdmissionError
from src.domain.value_objects.generation_progress import GenerationStage, ProgressCallback
from src.infrastructure.config import settings
from src.infrastructure.llm.mcp_bridge import amap_bridge
from src.infrastructure.llm.schemas import DayPlan, TripPlan
from src.infrastructure.llm.tool_data_authorization import (
    ToolDataAuthorization,
    tool_data_authorization_scope,
)

logger = logging.getLogger(__name__)

# 工具结果文本里出现的 http(s) URL；末尾标点（引号/括号/逗号等）由 _extract_urls 清洗。
_URL_RE = re.compile(r"https?://[^\s\"'<>\\]+")

# 视为「景点类」的条目 type，用于选取当日代表性 POI 做补取。
_POI_ITEM_TYPES = {"attraction", "scenic", "sight", "poi", "景点"}

# 定向补取使用的工具名；具体参数由 Spike 定稿（tasks 1.2）。
_SUPPLEMENT_TOOL = "maps_text_search"


def _strip_trailing_punct(url: str) -> str:
    return url.rstrip(").,;:]}'\"”’")


class CoverImageResolver:
    """把地图 POI 图片地址填入 TripPlan 各日。"""

    def __init__(self, allowed_hosts: list[str], supplement_tool: str = _SUPPLEMENT_TOOL) -> None:
        self._allowed_hosts = [h.lower() for h in allowed_hosts]
        self._supplement_tool = supplement_tool

    @classmethod
    def from_settings(cls) -> CoverImageResolver:
        return cls(settings.cover_image_allowed_hosts)

    # --- 公开入口 ---

    async def resolve(
        self, plan: TripPlan, messages: list[dict] | None,
        *, progress: ProgressCallback | None = None,
        authorization: ToolDataAuthorization | None = None,
    ) -> TripPlan:
        """就地填充 `plan.days[*].cover_image`，返回同一 plan。"""
        if progress is not None:
            await progress(GenerationStage.ENRICHING)
        pool = self._collect_urls(messages)
        used = 0
        for day in plan.days:
            if not day.items:
                day.cover_image = None
                continue
            # planner 直接写入但非白名单的地址视为无图，避免加载非法外链。
            if day.cover_image and not self._is_allowed(day.cover_image):
                day.cover_image = None
            if day.cover_image:
                continue
            if used < len(pool):
                day.cover_image = pool[used]
                used += 1
                continue
            poi_name = self._representative_poi(day)
            if poi_name:
                day.cover_image = await self._supplement(poi_name, progress, authorization)
        return plan

    # --- URL 抽取与校验 ---

    def _is_allowed(self, url: str) -> bool:
        try:
            parsed = urlparse(url)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.netloc or "").lower()
        return any(host == h or host.endswith("." + h) for h in self._allowed_hosts)

    def _extract_urls(self, text: str) -> list[str]:
        found: list[str] = []
        for raw in _URL_RE.findall(text or ""):
            url = _strip_trailing_punct(raw)
            if self._is_allowed(url):
                found.append(url)
        return found

    def _collect_urls(self, messages: list[dict] | None) -> list[str]:
        """按出现顺序收集工具结果 / 内容文本里的合法图片 URL，去重保序。"""
        seen: set[str] = set()
        ordered: list[str] = []
        for message in messages or []:
            content = message.get("content")
            if not isinstance(content, str):
                continue
            for url in self._extract_urls(content):
                if url not in seen:
                    seen.add(url)
                    ordered.append(url)
        return ordered

    # --- 补取 ---

    def _representative_poi(self, day: DayPlan) -> str | None:
        for item in day.items:
            if item.type in _POI_ITEM_TYPES and item.name:
                return item.name
        for item in day.items:
            if item.name:
                return item.name
        return None

    async def _supplement(
        self,
        poi_name: str,
        progress: ProgressCallback | None = None,
        authorization: ToolDataAuthorization | None = None,
    ) -> str | None:
        """按 POI 名定向补取一次图片地址；任何失败/无图均返回 None。"""
        try:
            async with amap_bridge.open_session() as mcp:
                if mcp is None:
                    return None
                if progress is not None:
                    await progress(GenerationStage.GATHERING_INFORMATION)
                try:
                    if authorization is None:
                        execution = await mcp.execute_tool(self._supplement_tool, {"keywords": poi_name})
                    else:
                        with tool_data_authorization_scope(authorization):
                            execution = await mcp.execute_tool(self._supplement_tool, {"keywords": poi_name})
                    if execution.requested and execution.status == "success":
                        result = execution.local_evidence
                    else:
                        result = ""
                finally:
                    if progress is not None:
                        await progress(GenerationStage.ENRICHING)
        except ModelAdmissionError:
            raise
        except Exception:
            trace.get_current_span().add_event(
                "degradation",
                {"from": "mcp_cover_image", "to": "placeholder", "reason": "tool_error"},
            )
            logger.warning("封面图定向补取失败，降级占位图")
            return None
        if not result:
            return None
        urls = self._extract_urls(result)
        return urls[0] if urls else None
