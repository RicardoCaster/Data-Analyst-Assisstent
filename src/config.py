"""Configuration management for LLM providers, models, and database path.

Model and provider selection is driven entirely by configuration and environment
variables so switching models requires no code changes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "northwind.db"


@dataclass(frozen=True)
class ProviderSpec:
    """Connection metadata for an OpenAI-compatible free-tier LLM provider."""

    name: str
    display_name: str
    base_url: str
    api_key_env: str
    default_models: tuple[str, ...]


PROVIDERS: Dict[str, ProviderSpec] = {
    "google": ProviderSpec(
        name="google",
        display_name="Google AI Studio",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key_env="GOOGLE_API_KEY",
        default_models=(
            "gemini-3.1-flash-lite",
            "gemini-3-flash-preview",
            "gemini-3.5-flash",
        ),
    ),
    "groq": ProviderSpec(
        name="groq",
        display_name="Groq (Free Tier)",
        base_url="https://api.groq.com/openai/v1",
        api_key_env="GROQ_API_KEY",
        default_models=(
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3.8-27b",
        ),
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        display_name="OpenRouter (Free Tier)",
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        default_models=(
            "google/gemma-4-31b-it:free",
            "google/gemma-4-26b-a4b-it:free",
            "nvidia/nemotron-3-ultra-550b-a55b:free",
        ),
    ),
    "nvidia": ProviderSpec(
        name="nvidia",
        display_name="NVIDIA NIM",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key_env="NVIDIA_API_KEY",
        default_models=(
            "meta/llama-3.3-70b-instruct",
            "qwen/qwen2.5-72b-instruct",
        ),
    ),
}


@dataclass(frozen=True)
class ModelConfig:
    """Resolved runtime configuration for a single LLM model."""

    provider: str
    model: str
    base_url: str
    api_key: str

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}"


def get_db_path() -> Path:
    """Return the configured SQLite database path."""
    raw = os.getenv("DB_PATH", "").strip()
    if not raw:
        return DEFAULT_DB_PATH
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


def get_model_config(
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
) -> ModelConfig:
    """Resolve provider, model, base_url, and API key from arguments or environment."""
    resolved_provider = (provider or os.getenv("LLM_PROVIDER", "groq")).strip().lower()
    if resolved_provider not in PROVIDERS:
        supported = ", ".join(sorted(PROVIDERS))
        raise ValueError(f"Unsupported LLM_PROVIDER '{resolved_provider}'. Supported: {supported}")

    spec = PROVIDERS[resolved_provider]
    resolved_model = (model or os.getenv("LLM_MODEL", "")).strip() or spec.default_models[0]
    resolved_key = (api_key or os.getenv(spec.api_key_env, "")).strip()

    return ModelConfig(
        provider=resolved_provider,
        model=resolved_model,
        base_url=spec.base_url,
        api_key=resolved_key,
    )


def list_configured_models() -> List[Dict[str, str]]:
    """Return selectable provider/model options for the UI and evaluation scripts."""
    options: List[Dict[str, str]] = []
    for spec in PROVIDERS.values():
        has_key = bool(os.getenv(spec.api_key_env, "").strip())
        for model_name in spec.default_models:
            options.append(
                {
                    "provider": spec.name,
                    "provider_display": spec.display_name,
                    "model": model_name,
                    "label": f"{spec.display_name} — {model_name}",
                    "has_api_key": str(has_key),
                }
            )
    return options
