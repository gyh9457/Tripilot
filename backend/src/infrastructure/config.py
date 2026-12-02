import ipaddress
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import PositiveInt, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def is_exact_origin(value: str, *, https_only: bool = False) -> bool:
    try:
        parsed = urlsplit(value)
        _ = parsed.port  # Access validates malformed or out-of-range ports.
        host = parsed.hostname or ""
        if ":" in host:
            ipaddress.IPv6Address(host)
        elif not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host) or any(
            not label or label.startswith("-") or label.endswith("-") for label in host.split(".")
        ):
            return False
        return (
            parsed.scheme in (("https",) if https_only else ("http", "https"))
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.path
            and not parsed.query
            and not parsed.fragment
            and value == f"{parsed.scheme}://{parsed.netloc}"
            and not any(char.isspace() for char in value)
            and "," not in value
            and "\\" not in value
            and "?" not in value
            and "#" not in value
            and not parsed.netloc.endswith(":")
        )
    except ValueError:
        return False


class Settings(BaseSettings):
    """应用配置，从 backend/.env 读取（相对 CWD 的 backend 目录）。"""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    database_url: str = ""

    app_env: Literal["development", "test", "production"] = "development"
    jwt_secret: str = ""
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:3000"
    request_body_max_bytes: PositiveInt = 64 * 1024
    login_ip_per_minute: PositiveInt = 20
    login_email_ip_per_minute: PositiveInt = 5
    paid_user_per_minute: PositiveInt = 15
    paid_ip_per_minute: PositiveInt = 60
    model_user_daily_limit: PositiveInt = 1000
    model_global_daily_limit: PositiveInt = 5000

    planning_active_limit: PositiveInt = 4
    planning_user_limit: PositiveInt = 1
    planning_execution_limit: PositiveInt = 1
    planning_model_limit: PositiveInt = 2
    planning_mcp_limit: PositiveInt = 1
    planning_map_context_mode: Literal["original", "compact"] = "original"
    planning_parse_timeout_seconds: PositiveInt = 150
    planning_queue_timeout_seconds: PositiveInt = 600
    planning_job_timeout_seconds: PositiveInt = 300
    planning_permit_wait_seconds: PositiveInt = 5
    planning_scan_interval_seconds: PositiveInt = 5
    planning_cleanup_grace_seconds: PositiveInt = 15
    planning_enqueue_timeout_seconds: PositiveInt = 5
    database_pool_size: PositiveInt = 5
    database_pool_timeout_seconds: PositiveInt = 5
    redis_pool_size: PositiveInt = 16
    redis_worker_pool_size: PositiveInt = 8
    redis_arq_pool_size: PositiveInt = 8
    redis_socket_timeout_seconds: PositiveInt = 5
    model_timeout_seconds: PositiveInt = 120

    @model_validator(mode="after")
    def validate_capacity(self):
        if self.planning_user_limit >= self.planning_active_limit:
            raise ValueError("PLANNING_USER_LIMIT must be less than PLANNING_ACTIVE_LIMIT")
        if self.planning_execution_limit > self.planning_active_limit:
            raise ValueError("PLANNING_EXECUTION_LIMIT must not exceed PLANNING_ACTIVE_LIMIT")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",")]

    @model_validator(mode="after")
    def validate_production(self):
        if self.app_env != "production":
            return self
        invalid = []
        for field, schemes in (
            ("database_url", {"postgresql+asyncpg"}),
            ("redis_url", {"redis", "rediss"}),
        ):
            try:
                parsed = urlsplit(getattr(self, field))
                valid = (
                    field in self.model_fields_set
                    and parsed.scheme in schemes
                    and bool(parsed.hostname)
                    and (field != "database_url" or bool(parsed.path.strip("/")))
                )
                _ = parsed.port
            except ValueError:
                valid = False
            if not valid:
                invalid.append(field.upper())
        if not self.cookie_secure:
            invalid.append("COOKIE_SECURE")
        if len(self.jwt_secret.strip().encode()) < 32 or self.jwt_secret.strip().lower() in {
            "dev-secret-change-me",
            "change-me-in-prod",
            "your-secret-key",
            "your-jwt-secret",
        }:
            invalid.append("JWT_SECRET")
        if not all(is_exact_origin(origin, https_only=True) for origin in self.allowed_origins):
            invalid.append("CORS_ORIGINS")
        for item, value, require_allowed in (
            ("FRONTEND_URL", self.frontend_url, True),
            ("LLM_BASE_URL", self.llm_base_url, False),
        ):
            try:
                parsed = urlsplit(value)
                origin = f"{parsed.scheme}://{parsed.netloc}"
                valid = (
                    is_exact_origin(origin, https_only=True)
                    and not parsed.query
                    and not parsed.fragment
                    and "?" not in value
                    and "#" not in value
                )
                if require_allowed:
                    valid = valid and origin in self.allowed_origins
            except ValueError:
                valid = False
            if not valid:
                invalid.append(item)
        if self.registration_enabled:
            invalid.append("REGISTRATION_ENABLED")
        if invalid:
            raise ValueError("Unsafe production configuration: " + ", ".join(invalid))
        return self

    registration_enabled: bool = False

    # LLM（OpenAI 兼容端点）
    llm_base_url: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""

    # Chinese embedding model (configured independently from the chat model).
    knowledge_eval_report_dir: str = "var/knowledge-evals"
    knowledge_eval_admin_user_ids: str = ""
    knowledge_enabled: bool = False
    embedding_provider: str = "openai"
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "qwen3.7-text-embedding-flash"
    embedding_dimensions: PositiveInt = 1024
    embedding_index_version: str = "qwen3.7-text-embedding-flash-1024-v1"
    embedding_timeout_seconds: PositiveInt = 15
    embedding_batch_size: PositiveInt = 16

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
    service_version: str = "unknown"
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str = "http://localhost:4318/v1/traces"
    otel_environment: str = "development"
    otel_sample_ratio: float = 1.0

    # Metrics 单独启用，与 trace 开关和采样率独立。
    otel_metrics_enabled: bool = False
    observability_public_enabled: bool = False
    otel_exporter_otlp_metrics_endpoint: str = "http://localhost:9090/api/v1/otlp/v1/metrics"
    otel_metric_export_interval: PositiveInt = 15000

    # 前端基址：用于拼接密码重置链接。本地前端经 mkcert 自签 https，默认须 https 否则链接不可达；
    # 生产由 env 覆盖。
    frontend_url: str = "https://localhost:3000"


settings = Settings()
