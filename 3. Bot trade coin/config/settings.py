from pathlib import Path
from typing import List

import yaml
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

CONFIG_DIR = Path(__file__).resolve().parent
ROOT_DIR = CONFIG_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(CONFIG_DIR / "config.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    run_mode: str = "SCANNER_ONLY"
    binance_api_key: str = ""
    binance_api_secret: str = ""
    okx_api_key: str = ""
    okx_api_secret: str = ""
    okx_passphrase: str = ""
    bybit_api_key: str = ""
    bybit_api_secret: str = ""
    mexc_api_key: str = ""
    mexc_api_secret: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_topic_lookup_id: int = 0
    telegram_topic_admin_id: int = 0
    allowed_user_ids: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    log_level: str = "INFO"

    @field_validator("telegram_topic_lookup_id", "telegram_topic_admin_id", mode="before")
    @classmethod
    def _empty_to_zero(cls, v):
        return 0 if v is None or (isinstance(v, str) and not v.strip()) else v

    @property
    def allowed_user_id_list(self) -> List[int]:
        return [int(x.strip().strip("\"'")) for x in self.allowed_user_ids.replace(";", ",").split(",") if x.strip().strip("\"'")]


def get_settings() -> Settings:
    return Settings()


def load_pairs(path: Path = CONFIG_DIR / "pairs.yaml") -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)
