import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./data/desk.db"
    venue: str = "paper"
    network: str = "paper"
    model_profile: str = "demo"
    operator_token: str = "local-demo-change-me"
    mainnet_unlocked: bool = False
    max_order_notional: float = 1_000.0
    max_symbol_exposure: float = 2_000.0
    max_total_exposure: float = 5_000.0
    max_leverage: float = 3.0
    max_daily_loss: float = 500.0
    price_band_pct: float = 0.05
    max_market_data_age_seconds: int = 7200
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_input_cost_per_million: float = 0.15
    openai_output_cost_per_million: float = 0.60
    hyperliquid_testnet_private_key: str = field(default="", repr=False)
    hyperliquid_testnet_account_address: str = ""
    alert_webhook_url: str = ""
    allowed_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")

    @classmethod
    def from_env(cls):
        return cls(
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            venue=os.getenv("VENUE", cls.venue).lower(),
            network=os.getenv("NETWORK", cls.network).lower(),
            model_profile=os.getenv("MODEL_PROFILE", cls.model_profile).lower(),
            operator_token=os.getenv("OPERATOR_TOKEN", cls.operator_token),
            mainnet_unlocked=os.getenv("MAINNET_UNLOCKED", "false").lower() == "true",
            max_order_notional=float(os.getenv("MAX_ORDER_NOTIONAL", "1000")),
            max_symbol_exposure=float(os.getenv("MAX_SYMBOL_EXPOSURE", "2000")),
            max_total_exposure=float(os.getenv("MAX_TOTAL_EXPOSURE", "5000")),
            max_leverage=float(os.getenv("MAX_LEVERAGE", "3")),
            max_daily_loss=float(os.getenv("MAX_DAILY_LOSS", "500")),
            price_band_pct=float(os.getenv("PRICE_BAND_PCT", "0.05")),
            max_market_data_age_seconds=int(os.getenv("MAX_MARKET_DATA_AGE_SECONDS", "7200")),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:0.5b"),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            openai_input_cost_per_million=float(os.getenv("OPENAI_INPUT_COST_PER_MILLION", "0.15")),
            openai_output_cost_per_million=float(os.getenv("OPENAI_OUTPUT_COST_PER_MILLION", "0.60")),
            hyperliquid_testnet_private_key=os.getenv("HYPERLIQUID_TESTNET_PRIVATE_KEY", ""),
            hyperliquid_testnet_account_address=os.getenv("HYPERLIQUID_TESTNET_ACCOUNT_ADDRESS", ""),
            alert_webhook_url=os.getenv("ALERT_WEBHOOK_URL", ""),
            allowed_origins=tuple(
                origin.strip()
                for origin in os.getenv(
                    "ALLOW_ORIGINS",
                    "http://localhost:3000,http://127.0.0.1:3000",
                ).split(",")
                if origin.strip()
            ),
        )
