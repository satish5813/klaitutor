from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings. Every external provider is off unless explicitly configured."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    demo_quick_login: bool = False  # one-click sign-in buttons for the demo accounts; never honoured when env is "prod"
    database_url: str = "postgresql+psycopg://localhost/tutor_dev"
    redis_url: str = "redis://localhost:6379/0"
    celery_eager: bool = True  # run jobs inline when no Redis/worker is available
    personal_models: bool = False  # server switch (PERSONAL_MODELS): learners who agree have their tutor answers kept as examples for a personal model
    build_media: bool = True  # a build also makes a picture and a whiteboard video per topic, locally
    jobs_in_background: bool = True  # with celery_eager: run them in a background thread so a build request returns at once
    storage_dir: str = "var/objects"
    s3_endpoint: str | None = None
    s3_bucket: str = "tutor-private"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    session_ttl_hours: int = 12
    cookie_secure: bool = False
    max_upload_mb: int = 25
    max_json_kb: int = 512
    login_max_failures: int = 5
    # AI: off = no model calls at all, fixture = deterministic local fixtures, live = configured providers.
    ai_mode: Literal["off", "fixture", "live"] = "off"
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    model_timeout_s: float = 30
    # A small model run on this machine (Ollama). Free and private: nothing leaves the server. Used for doubts only; unset = off.
    local_llm_model: str | None = None
    local_llm_url: str = "http://localhost:11434"
    model_max_retries: int = 2
    sso_enabled: bool = False
    sso_issuer: str | None = None
    code_runner_url: str | None = None  # isolated runner service; execution disabled when absent or not isolated
    runner_token: SecretStr | None = None
    transcription_provider: str | None = None
    proctor_provider: str | None = None
    proctor_api_url: str | None = None
    proctor_token: SecretStr | None = None
    proctor_event_retention_days: int = 30  # events, then deleted unless an open incident or appeal holds them
    proctor_incident_retention_days: int = 365  # closed incidents
    erp_provider: str | None = None  # none|fixture|http; the adapter only reads, it never writes to the ERP
    erp_base_url: str | None = None
    erp_token: SecretStr | None = None
    display_tz: str = "Asia/Kolkata"


settings = Settings()
