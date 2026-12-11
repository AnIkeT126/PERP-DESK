import json
from dataclasses import dataclass
from typing import Literal

import httpx
from pydantic import BaseModel, ValidationError

from app.settings import Settings


class ResearchDecision(BaseModel):
    selected_side: Literal["buy", "sell", "no_trade"]
    reason: str


@dataclass
class ModelOutcome:
    decision: ResearchDecision
    input_tokens: int
    output_tokens: int
    cost_usd: float
    profile: str


def choose_research_side(settings: Settings, reports: list[dict], baseline_side: str):
    if settings.model_profile == "demo":
        return ModelOutcome(
            decision=ResearchDecision(
                selected_side=baseline_side,
                reason="Deterministic demo provider selected the higher research score.",
            ),
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            profile="demo",
        )

    if settings.model_profile == "openai" and not settings.openai_api_key:
        raise RuntimeError("MODEL_PROFILE=openai requires OPENAI_API_KEY")
    if settings.model_profile not in {"ollama", "openai"}:
        raise RuntimeError(f"Unsupported MODEL_PROFILE: {settings.model_profile}")

    prompt = {
        "instruction": (
            "Choose buy, sell, or no_trade based only on the supplied analyst reports. "
            "Do not invent market facts. Return a JSON object with selected_side and reason."
        ),
        "baseline_side": baseline_side,
        "reports": reports,
    }
    repair = None
    for attempt in range(2):
        response_text, input_tokens, output_tokens, cost = _request_model(
            settings,
            prompt,
            repair,
        )
        try:
            decision = ResearchDecision.model_validate_json(response_text)
            return ModelOutcome(
                decision=decision,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                profile=settings.model_profile,
            )
        except ValidationError as error:
            repair = (
                "Your prior response failed schema validation. Return only JSON with "
                "selected_side equal to buy, sell, or no_trade, and a string reason. "
                f"Validation issue: {error.error_count()} fields invalid. "
                f"Your prior response was: {response_text[:2000]}"
            )
    raise RuntimeError("Model did not return a valid ResearchDecision after one repair attempt")


def _request_model(settings: Settings, prompt: dict, repair: str | None):
    messages = [
        {"role": "system", "content": "You are a cautious research judge. Output valid JSON only."},
        {"role": "user", "content": json.dumps(prompt)},
    ]
    if repair:
        messages.append({"role": "user", "content": repair})

    try:
        with httpx.Client(timeout=30.0) as client:
            if settings.model_profile == "ollama":
                response = client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/chat",
                    json={
                        "model": settings.ollama_model,
                        "messages": messages,
                        "format": "json",
                        "stream": False,
                        "options": {"temperature": 0.1},
                    },
                )
                response.raise_for_status()
                body = response.json()
                usage = body.get("prompt_eval_count", 0), body.get("eval_count", 0)
                return body["message"]["content"], usage[0], usage[1], 0.0

            response = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "messages": messages,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
            )
            response.raise_for_status()
            body = response.json()
            usage = body.get("usage", {})
            input_tokens = int(usage.get("prompt_tokens", 0))
            output_tokens = int(usage.get("completion_tokens", 0))
            cost = (
                input_tokens * settings.openai_input_cost_per_million
                + output_tokens * settings.openai_output_cost_per_million
            ) / 1_000_000
            return body["choices"][0]["message"]["content"], input_tokens, output_tokens, cost
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise RuntimeError(f"{settings.model_profile} model request failed") from error
