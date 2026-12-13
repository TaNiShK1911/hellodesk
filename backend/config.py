"""Runtime settings, loaded from environment variables (and a repo-root .env file).

Everything defaults to mock mode so the app runs with zero API keys.
"""
import logging
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent

# httpx logs every request URL at INFO, and Telegram puts the bot token in the URL: never let that reach the logs.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    app_env: str = "dev"
    log_level: str = "INFO"
    database_url: str = f"sqlite:///{(REPO_ROOT / 'data' / 'hellodesk.db').as_posix()}"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    demo_business_id: int = 1

    # Mock switches: real providers are only used when these are 0 AND keys are set.
    mock_voice: bool = True
    mock_llm: bool = True
    mock_notify: bool = True

    # Agent behaviour
    classifier: str = "generic"  # generic | adapted
    handoff_threshold: float = 0.6
    max_call_seconds: int = 600
    max_message_chars: int = 500
    max_idle_seconds: int = 90  # hang up a call that has been silent this long
    max_ws_frame_bytes: int = 8192  # JSON control/text frames; audio is capped separately

    # Rate limits (per client address, per minute)
    rate_limit_per_minute: int = 300  # reads; the dashboard polls several endpoints every few seconds
    rate_limit_write_per_minute: int = 60
    ws_connections_per_minute: int = 10
    ws_max_concurrent_per_ip: int = 3
    ws_messages_per_10s: int = 40
    trust_proxy: bool = False

    # Gnani (voice) -- unverified, see TODO_VERIFY.md
    gnani_api_key: str = ""
    gnani_base_url: str = "https://api.vachana.ai"
    gnani_stt_model: str = "prisma-v3.0"
    gnani_tts_model: str = "timbre-v3.0"
    gnani_voice: str = "Shivani"
    # LLM provider
    llm_provider: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    # Featherless (primary LLM when LLM_PROVIDER=featherless; the llm_* settings above then configure the Gemini backup)
    featherless_api_key: str = ""
    featherless_model: str = "zai-org/GLM-5.2"
    featherless_base_url: str = "https://api.featherless.ai/v1"
    # Adaption (dataset optimization / training) -- unverified
    adaption_api_key: str = ""
    adaption_base_url: str = ""
    # Supabase (optional; DATABASE_URL is what the backend actually uses)
    supabase_url: str = ""
    supabase_service_key: str = ""
    # Owner notifications
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from: str = ""
    owner_notify_to: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @field_validator("database_url", mode="before")
    @classmethod
    def _default_db(cls, v):
        # `DATABASE_URL=` (blank, as in .env.example) means "use the local SQLite default".
        v = (v or "").strip()
        if not v:
            return f"sqlite:///{(REPO_ROOT / 'data' / 'hellodesk.db').as_posix()}"
        # Supabase/Heroku-style URLs name no driver; SQLAlchemy would pick psycopg2, which we do not install.
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def secret_values(self) -> list[str]:
        vals = [self.gnani_api_key, self.llm_api_key, self.featherless_api_key, self.adaption_api_key, self.supabase_service_key,
                self.twilio_auth_token, self.telegram_bot_token]
        return [v for v in vals if v]


@lru_cache
def get_settings() -> Settings:
    return Settings()
