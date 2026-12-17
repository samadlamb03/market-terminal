"""Settings: secrets come from .env, research parameters from configs/*.yaml.

Plain English: this file is the single place the app learns its API keys and
its rules. It also enforces the most important safety rule in the project:
the only broker address it will ever accept is Alpaca's PAPER endpoint.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent
PAPER_URL = "https://paper-api.alpaca.markets"


class Secrets(BaseSettings):
    """Values read from the .env file (or real environment variables)."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""
    alpaca_base_url: str = PAPER_URL
    fred_api_key: str = ""
    sec_contact_email: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @field_validator("alpaca_base_url")
    @classmethod
    def paper_only(cls, url: str) -> str:
        # The whole project is paper only. Anything else stops the program.
        # Alpaca's dashboard shows the URL with "/v2" on the end; that is the same paper endpoint.
        cleaned = url.strip().rstrip("/").removesuffix("/v2")
        if cleaned != PAPER_URL:
            raise ValueError(
                f"ALPACA_BASE_URL must be {PAPER_URL}. Live trading is disabled in this project."
            )
        return cleaned

    def require_alpaca(self) -> None:
        if not self.alpaca_api_key or not self.alpaca_secret_key:
            raise RuntimeError(
                "Alpaca paper keys are missing. Copy .env.example to .env and fill in "
                "ALPACA_API_KEY and ALPACA_SECRET_KEY (see docs/ROADMAP.md)."
            )


class UniverseConfig(BaseModel):
    """Eligibility rules. These are starting research values, not proven thresholds."""

    min_price: float = 5.0
    min_avg_dollar_volume: float = 20_000_000
    dollar_volume_window: int = 20
    max_quoted_spread: float = 0.0015  # applied to live quotes at scan time, not to history
    min_history_sessions: int = 252
    exclude_disputed_adjustments: bool = True
    exchanges: list[str] = Field(default_factory=lambda: ["NYSE", "NASDAQ", "AMEX", "ARCA", "BATS"])


def load_universe_config(path: Path | None = None) -> UniverseConfig:
    path = path or REPO_ROOT / "configs" / "universe.yaml"
    data = yaml.safe_load(path.read_text()) if path.exists() else {}
    return UniverseConfig(**(data or {}))


@lru_cache
def secrets() -> Secrets:
    return Secrets()


STORAGE = REPO_ROOT / "storage"
# Where the trend bot keeps its records. In the cloud (GitHub Actions) this is the committed
# folder paper_trading/, so the paper track record is public and survives between runs.
_bot_dir = Path(os.environ.get("BOT_DIR", "")) if os.environ.get("BOT_DIR") else STORAGE / "bot"
BOT_DIR = _bot_dir if _bot_dir.is_absolute() else REPO_ROOT / _bot_dir
