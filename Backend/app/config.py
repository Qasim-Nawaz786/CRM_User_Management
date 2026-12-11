from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    database_url: str
    db_schema: str = "crm"
    db_pool_max: int = 20
    app_env: str = "development"
    file_signing_secret: str = ""
    public_app_url: str = "http://localhost:3000"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "Westcrew Networks <noreply@westcrewnetworks.com>"
    smtp_tls: bool = True
    mailbox_dir: str = "var/mailbox"
    session_idle_minutes: int = 30
    session_absolute_hours: int = 12
    auth_login_ip_limit: int = 10
    auth_login_email_limit: int = 10
    auth_login_window_seconds: int = 600
    auth_recovery_ip_limit: int = 5
    auth_recovery_email_limit: int = 5
    auth_recovery_window_seconds: int = 900
    allowed_origins: str = "http://localhost:3000"
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket: str = ""
    local_storage_dir: str = "var/objects"
    photo_max_bytes: int = 5 * 1024 * 1024
    cv_max_bytes: int = 10 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    def model_post_init(self, context):
        if not self.db_schema.replace("_", "").isalnum():
            raise RuntimeError("DB_SCHEMA must contain only letters, numbers, and underscores.")
        if self.app_env == "production":
            if not self.file_signing_secret:
                raise RuntimeError("FILE_SIGNING_SECRET is required in production.")
            if not self.public_app_url.startswith("https://"):
                raise RuntimeError("PUBLIC_APP_URL must use HTTPS in production.")
            if not self.smtp_host:
                raise RuntimeError("SMTP_HOST is required in production.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
