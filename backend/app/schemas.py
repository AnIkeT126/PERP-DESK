from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class OrderIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_order_id: str = Field(min_length=8, max_length=64)
    symbol: str
    side: Literal["buy", "sell"]
    notional_usd: float = Field(gt=0)
    order_type: Literal["limit"]
    limit_price: float = Field(gt=0)
    leverage: float = Field(gt=0)
    stop_loss: float | None = None
    take_profit: float | None = None
    reduce_only: bool = False
    time_in_force: Literal["GTC", "IOC"] = "GTC"
    thesis: str
    invalidation: str


class RunRequest(BaseModel):
    symbol: Literal["BTC", "ETH", "SOL"]
    as_of: str | None = None


class DecisionRequest(BaseModel):
    reason: str | None = None


class KillSwitchRequest(BaseModel):
    enabled: bool


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class NetworkRequest(BaseModel):
    network: Literal["paper", "testnet", "mainnet"]
