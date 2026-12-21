"""Environment-only configuration; no implicit dotenv or provider fallback."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class EnvironmentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, hide_input_in_errors=True)


class LLMSettings(EnvironmentSettings):
    provider: Literal["azure", "openai", "ollama"] = Field(
        "azure", validation_alias="ASESORIA_LLM_PROVIDER",
    )
    json_mode: bool = Field(False, validation_alias="ASESORIA_LLM_JSON_MODE")
    azure_endpoint: str = Field("", validation_alias="AZURE_OPENAI_ENDPOINT")
    azure_deployment: str = Field("", validation_alias="AZURE_OPENAI_DEPLOYMENT")
    azure_api_version: str = Field("2024-10-21", validation_alias="AZURE_OPENAI_API_VERSION")
    azure_auth: Literal["key", "managed_identity"] = Field(
        "key", validation_alias="ASESORIA_AZURE_AUTH",
    )
    azure_managed_identity_client_id: str = Field(
        "", validation_alias="AZURE_OPENAI_MANAGED_IDENTITY_CLIENT_ID",
    )
    azure_key: SecretStr = Field(SecretStr(""), validation_alias="AZURE_OPENAI_API_KEY")
    openai_key: SecretStr = Field(SecretStr(""), validation_alias="ASESORIA_OPENAI_API_KEY")
    openai_model: str = Field("", validation_alias="ASESORIA_OPENAI_MODEL")
    ollama_model: str = Field("", validation_alias="ASESORIA_OLLAMA_MODEL")


class APISettings(EnvironmentSettings):
    api_token: SecretStr = Field(SecretStr(""), validation_alias="ASESORIA_API_TOKEN")
    rag_index: Path = Field(Path("var/rag.sqlite3"), validation_alias="ASESORIA_RAG_INDEX")
    state_db: Path = Field(Path("var/paper.sqlite3"), validation_alias="ASESORIA_STATE_DB")
    trade_enabled: bool = Field(False, validation_alias="ASESORIA_TRADE_ENABLED")
    paper_extended_hours: bool = Field(False, validation_alias="ASESORIA_PAPER_EXTENDED_HOURS")


class TelemetrySettings(EnvironmentSettings):
    backend: Literal["off", "sqlite", "azure_table"] = Field(
        "off", validation_alias="ASESORIA_TELEMETRY_BACKEND",
    )
    sqlite_path: Path = Field(
        Path("var/interaction-metrics.sqlite3"), validation_alias="ASESORIA_TELEMETRY_DB",
    )
    azure_account: str = Field("", validation_alias="ASESORIA_TELEMETRY_AZURE_ACCOUNT")
    azure_table: str = Field("AsesoriaInteractions", validation_alias="ASESORIA_TELEMETRY_AZURE_TABLE")
    azure_client_id: str = Field("", validation_alias="ASESORIA_TELEMETRY_AZURE_CLIENT_ID")


class AlpacaSettings(EnvironmentSettings):
    alpaca_key: SecretStr = Field(SecretStr(""), validation_alias="ALPACA_API_KEY")
    alpaca_secret: SecretStr = Field(SecretStr(""), validation_alias="ALPACA_SECRET_KEY")
