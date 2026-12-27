from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="RELAY_",
        extra="ignore",
        populate_by_name=True,
        hide_input_in_errors=True,
    )

    database_url: str = Field("sqlite:///./shiftrelay-accounts.sqlite3", repr=False)
    postgres_password_file: Path | None = None
    demo: bool = False
    public_origin: str | None = None
    registration_open: bool = True
    session_hours: int = Field(24, ge=1, le=720)
    deepseek_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("RELAY_DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY"),
        repr=False,
    )
    deepseek_key_file: Path | None = Path(".secrets/deepseek_api_key")
    deepseek_model: Literal["deepseek-flash", "deepseek-v4-pro"] = "deepseek-flash"
    deepseek_user_daily: int = Field(25, ge=0, le=5000)
    deepseek_total_daily: int = Field(200, ge=0, le=100000)
    stale_minutes: int = Field(60, ge=1, le=1440)
    site_contact: str = Field(default="", max_length=140)
    voice: bool = False
    whisper_model: str = "base"
    model_dir: Path = Path(".data/models")
    mqtt_host: str | None = None
    mqtt_port: int = Field(1883, ge=1, le=65535)
    mqtt_username: str | None = None
    mqtt_password: str | None = Field(default=None, repr=False)
    mqtt_password_file: Path | None = None
    mqtt_tls: bool = False
    ollama_model: str | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    web_dir: Path = Path(__file__).resolve().parents[1] / "web" / "dist"

    @model_validator(mode="after")
    def supported_database(self):
        if self.postgres_password_file:
            password = self.postgres_password_file.read_text(encoding="utf-8").strip()
            if not password:
                raise ValueError("Missing database credential.")
            self.database_url = (
                "postgresql+psycopg://shiftrelay:"
                + quote(password, safe="")
                + "@db:5432/shiftrelay"
            )
        if self.mqtt_password_file:
            self.mqtt_password = self.mqtt_password_file.read_text(encoding="utf-8").strip()
        if self.public_origin:
            parts = urlsplit(self.public_origin)
            if (
                parts.scheme != "https"
                or not parts.hostname
                or parts.username
                or parts.password
                or parts.path not in ("", "/")
                or parts.query
                or parts.fragment
            ):
                raise ValueError("The public origin must be an HTTPS origin without a path.")
            self.public_origin = self.public_origin.rstrip("/")
        if not self.database_url.startswith(("sqlite://", "postgresql+psycopg://")):
            raise ValueError("Use a sqlite:// or postgresql+psycopg:// database URL.")
        return self

    def deepseek_key(self) -> str:
        if self.deepseek_api_key:
            return self.deepseek_api_key.get_secret_value().strip()
        if self.deepseek_key_file:
            try:
                return self.deepseek_key_file.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                pass
        return ""
