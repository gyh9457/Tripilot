from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，从 backend/.env 读取（相对 CWD 的 backend 目录）。"""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM（OpenAI 兼容端点）
    llm_base_url: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_api_key: str = ""

    # Redis（任务队列 + 状态发布）
    redis_url: str = "redis://localhost:6379"


settings = Settings()
