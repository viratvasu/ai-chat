import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    postgres_user: str = os.getenv("POSTGRES_USER", "aichat")
    postgres_password: str = os.getenv("POSTGRES_PASSWORD", "aichat")
    postgres_db: str = os.getenv("POSTGRES_DB", "aichat")
    postgres_host: str = os.getenv("POSTGRES_HOST", "postgres")
    postgres_port: int = int(os.getenv("POSTGRES_PORT", "5432"))

    default_model: str = os.getenv("DEFAULT_MODEL", "groq/llama-3.1-8b-instant")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
