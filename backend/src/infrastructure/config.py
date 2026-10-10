from pydantic import PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，从 backend/.env 读取（相对 CWD 的 backend 目录）。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM（OpenAI 兼容端点）
    llm_base_url: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""

    # 高德 MCP（地图工具接入；仅 key，transport 固定为 Streamable HTTP）
    amap_mcp_key: str | None = None

    # 封面图（trip-cover-image）：仅接受这些地图图片域名下的 URL，
    # 既用于生成后从工具结果抽取时过滤，也与前端白名单保持一致。
    cover_image_allowed_hosts: list[str] = [
        "store.is.autonavi.com",
        "vdata.amap.com",
    ]

    # Redis（任务队列 + 状态发布）
    redis_url: str = "redis://localhost:6379"
    progress_active_ttl_seconds: PositiveInt = 2 * 60 * 60
    progress_terminal_ttl_seconds: PositiveInt = 60 * 60

    # OpenTelemetry（默认关闭；启用后通过 OTLP/HTTP 导出）
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = "http://localhost:4318/v1/traces"
    otel_environment: str = "development"
    otel_sample_ratio: float = 1.0

    # Metrics 单独启用，与 trace 开关和采样率独立。
    otel_metrics_enabled: bool = False
    otel_exporter_otlp_metrics_endpoint: str = "http://localhost:9090/api/v1/otlp/v1/metrics"
    otel_metric_export_interval: PositiveInt = 15000

    # 前端基址：用于拼接密码重置链接。本地前端经 mkcert 自签 https，默认须 https 否则链接不可达；
    # 生产由 env 覆盖。
    frontend_url: str = "https://localhost:3000"


settings = Settings()
