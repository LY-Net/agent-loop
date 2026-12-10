
from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # Application
    APP_NAME: str = "Agent Gateway"
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8080

    # Admin API. Empty keeps local development backward-compatible.
    ADMIN_API_TOKEN: str = "123456"

    # DeepSeek Model
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-flash"

    # LLM Request Settings
    DEEPSEEK_TIMEOUT: float = 30.0
    DEEPSEEK_MAX_RETRIES: int = 2

    # Agent / Tool reliability
    AGENT_EXECUTION_TIMEOUT: float = Field(default=120.0, gt=0)
    TOOL_DISCOVERY_TIMEOUT: float = Field(default=30.0, gt=0)
    TOOL_EXECUTION_TIMEOUT: float = Field(default=30.0, gt=0)
    TOOL_MAX_RETRIES: int = Field(default=1, ge=0, le=10)
    TOOL_RETRY_BACKOFF: float = Field(default=0.2, ge=0)
    TOOL_RESULT_MAX_BYTES: int = Field(default=1_000_000, ge=1024)
    TOOL_ERROR_MAX_CHARS: int = Field(default=4000, ge=256)
    MCP_REQUEST_TIMEOUT: float = Field(default=30.0, gt=0)

    # Agent RAG execution
    AGENT_RAG_TOP_K: int = Field(default=5, ge=1, le=20)
    AGENT_RAG_MAX_CONTENT_CHARS: int = Field(
        default=12_000,
        ge=1000,
    )
    RAG_RETRIEVAL_TIMEOUT: float = Field(default=30.0, gt=0)

    # Embedding
    EMBEDDING_PROVIDER: str = "local_bge"  # 选择 Embedding Provide

    EMBEDDING_BASE_URL: str = "http://127.0.0.1:8090" #	Embedding Server 地址
    EMBEDDING_MODEL_NAME: str = "BAAI/bge-m3" # 模型名称
    EMBEDDING_DIMENSION: int = 1024 # 向量维度

    EMBEDDING_TIMEOUT: float = 60.0 # HTTP 请求超时时间
    EMBEDDING_BATCH_SIZE: int = 8 # 模型推理批次大小
    EMBEDDING_MAX_TEXTS: int = 100 # 单次请求最大文本数量
    EMBEDDING_MAX_TEXT_LENGTH: int = 4000 #	单条文本最大字符数

    # PostgreSQL
    DATABASE_NAME: str = "agent_gateway"
    DATABASE_PASSWORD: str = ""
    DATABASE_HOST: str = "127.0.0.1"
    DATABASE_USER: str = "postgres"
    DATABASE_PORT: int = 5432

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = "logs"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )

    @property
    def database_url(self) -> str:
        password = quote_plus(self.DATABASE_PASSWORD)

        return (
            f"postgresql+asyncpg://"
            f"{self.DATABASE_USER}:{password}@"
            f"{self.DATABASE_HOST}:{self.DATABASE_PORT}/"
            f"{self.DATABASE_NAME}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
