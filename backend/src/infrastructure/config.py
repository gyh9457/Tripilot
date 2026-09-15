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

    # Redis（任务队列 + 状态发布）
    redis_url: str = "redis://localhost:6379"

    # 前端基址：用于拼接密码重置链接。本地前端经 mkcert 自签 https，默认须 https 否则链接不可达；
    # 生产由 env 覆盖。
    frontend_url: str = "https://localhost:3000"


settings = Settings()
