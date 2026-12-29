"""Settings, read once from the environment or a local .env file."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOOPBACK = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


class CloudModel(BaseModel):
    """A cloud model with the price its owner looked up. Prices are never guessed."""

    id: str = Field(min_length=1, max_length=200)
    input_usd: float = Field(ge=0)
    output_usd: float = Field(ge=0)
    checked_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MODELASSAY_", env_file=".env", extra="ignore")

    data_dir: Path = Path.home() / "modelassay"
    samples: bool = True
    lmstudio_url: str = "http://127.0.0.1:1234/v1"
    ollama_url: str = "http://127.0.0.1:11434/v1"
    cloud_url: str = ""
    cloud_key: SecretStr = SecretStr("")
    cloud_models: list[CloudModel] = []
    hardware: Annotated[str, Field(max_length=200)] = ""
    request_timeout: Annotated[float, Field(gt=0, le=1800)] = 300
    allowed_hosts: list[str] = []

    @field_validator("data_dir", mode="before")
    @classmethod
    def _blank_means_default(cls, value: object) -> object:
        return value or Path.home() / "modelassay"

    @field_validator("lmstudio_url", "ollama_url")
    @classmethod
    def _local_only(cls, value: str) -> str:
        """Local servers must be on this machine, so 'local' results never leave it."""
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or parts.hostname not in LOOPBACK:
            raise ValueError("local model servers must use a loopback address such as 127.0.0.1")
        return value.rstrip("/")

    @field_validator("cloud_url")
    @classmethod
    def _cloud_needs_https(cls, value: str) -> str:
        if value and urlsplit(value).scheme != "https":
            raise ValueError("the cloud address must use https, because it carries your key")
        return value.rstrip("/")

    @property
    def cloud_enabled(self) -> bool:
        return bool(self.cloud_url and self.cloud_key.get_secret_value() and self.cloud_models)
