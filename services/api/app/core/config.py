"""Environment-based configuration (pydantic-settings)."""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parents[2]          # services/api
REPO_DIR = API_DIR.parents[1]                          # repo root
DATA_DIR = REPO_DIR / "data"
MODELS_DIR = REPO_DIR / "ml" / "models"
SQLITE_URL = f"sqlite:///{API_DIR / 'app.db'}"
APP_NAME = "CivicPulse"   # placeholder product name; change it here and in apps/web/src/app/brand.ts


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(API_DIR / ".env"), extra="ignore")

    database_url: str = SQLITE_URL
    auto_seed: bool = False                # seed the demo city at startup when an empty SQLite database is in use
    public_api_url: str = ""               # base of Media.url; defaults to the request host
    whisper_model: str = "large-v3-turbo"  # faster-whisper size (chosen in ml/speech/eval_whisper.py) for /speech/transcribe; "" disables it
    whisper_device: str = "cpu"
    translate_model: str = "facebook/nllb-200-distilled-600M"   # English / Hindi / Telugu / Urdu translation; "" disables it
    photo_model: str = "openai/clip-vit-base-patch32"           # photo to complaint (zero-shot); "" disables it
    tts: bool = True                                            # server read-aloud (MMS-TTS) when the browser has no voice
    indictrans: bool = True                                     # IndicTrans2 worker for en/hi/te/ur when set up, else NLLB
    indictrans_python: str = ".venv-mt/Scripts/python.exe"      # its own environment (transformers 4.x); relative to repo
    embedding_model: str = "intfloat/multilingual-e5-small"
    use_embeddings: bool = True            # try sentence-transformers; fall back to lexical
    use_finetuned_router: bool = True      # use ml/models/routing_ft when present
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    demo_mode: bool = True
    upload_dir: str = str(API_DIR / "uploads")
    enable_scheduler: bool = True

    @field_validator("database_url")
    @classmethod
    def _empty_database_url_means_sqlite(cls, v: str) -> str:
        return v or SQLITE_URL

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
