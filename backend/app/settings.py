from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator
from typing import Literal


from pydantic import BaseModel, SecretStr


class OrganizationSource(BaseModel):
    url: SecretStr
    columns: dict[str, list[str]]


class Settings(BaseSettings):
    mcp_enabled: bool = True
    mcp_issuer: str = ""
    mcp_jwks_url: str = ""
    mcp_audience: str = ""
    mcp_allow_company: bool = False
    mcp_max_rows: int = Field(100, ge=1, le=500)
    mcp_min_group: int = Field(5, ge=1)
    mcp_origin: str = ""
    organization_sources: dict[str, OrganizationSource] = {}
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    app_env: Literal["development", "test", "production"] = "development"
    app_database_url: str = "sqlite:///./intentsql_app.db"
    business_database_url: str = "sqlite:///./intentsql_business.db"
    provider: Literal["local", "gemini", "openai", "groq"] = "local"
    api_key: str = ""
    model: str = ""
    approved_workspaces: list[str] = ["default"]
    approved_columns: dict[str, list[str]] = {}
    require_worker: bool = False
    data_key: str = ""
    local_model: str = ""
    redis_url: str = ""
    inference_timeout: float = 90
    mail_disabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "intentsql@localhost"
    operator_username: str = ""
    enable_model: bool = False
    provider_timeout: float = 25
    business_timezone: str = "Asia/Kolkata"
    default_ranking_limit: int = Field(default=10, ge=1, le=1000)
    max_rows: int = Field(default=1000, ge=1, le=10000)
    max_bytes: int = Field(default=2000000, ge=1000, le=10000000)
    query_timeout_ms: int = Field(default=5000, ge=100, le=30000)
    admin_username: str = "admin"
    admin_password: str = ""
    secure_cookies: bool = False
    public_origin: str = "http://localhost:8000"

    render_external_hostname: str = ""

    def render_host(self, host):
        return host == self.render_external_hostname == "intentsql.onrender.com"

    def allowed_origin(self, host, origin, primary):
        if origin is None:
            return True
        if self.render_host(host):
            return origin == "https://" + host
        return origin == primary

    @model_validator(mode="after")
    def safe(self):
        if self.app_env == "production":
            if (not self.mail_disabled and not self.smtp_host) or not self.data_key:
                raise ValueError("Configure SMTP and DATA_KEY")
            if not self.app_database_url.startswith(
                "postgresql"
            ) or not self.business_database_url.startswith("postgresql"):
                raise ValueError("Production requires PostgreSQL for both databases")
            if self.provider != "local" and not (self.api_key and self.model):
                raise ValueError("Production requires a configured model")
            if not self.secure_cookies or not self.public_origin.startswith("https://"):
                raise ValueError("Production requires HTTPS")
            if len(self.admin_password) < 16:
                raise ValueError("Set a strong bootstrap password")
        return self
