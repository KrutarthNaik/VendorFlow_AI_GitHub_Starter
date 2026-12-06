from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "VendorFlow AI"
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./vendorflow.db"
    upload_dir: str = "./uploads"
    document_storage_backend: str = "local"
    aws_s3_bucket: str = ""
    aws_region: str = ""
    aws_s3_prefix: str = "vendorflow/quotes"
    aws_s3_server_side_encryption: str = "AES256"
    aws_s3_kms_key_id: str = ""
    max_upload_mb: int = 10
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    use_llm: bool = False
    auth_secret: str = ""
    auth_token_ttl_seconds: int = Field(default=28800, ge=60, le=86400)
    auth_bootstrap_admin_email: str = ""
    auth_bootstrap_admin_name: str = "Workspace Administrator"
    auth_bootstrap_admin_password: str = ""
    auth_login_rate_limit_attempts: int = Field(default=5, ge=1, le=100)
    auth_login_rate_limit_window_seconds: int = Field(default=900, ge=60, le=86400)
    auth_login_ip_rate_limit_attempts: int = Field(default=30, ge=5, le=1000)

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def cors_origins(self) -> list[str]:
        origins = {origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()}
        for origin in tuple(origins):
            if origin.startswith("http://localhost:"):
                origins.add(origin.replace("http://localhost:", "http://127.0.0.1:", 1))
            elif origin.startswith("http://127.0.0.1:"):
                origins.add(origin.replace("http://127.0.0.1:", "http://localhost:", 1))
        return sorted(origins)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
