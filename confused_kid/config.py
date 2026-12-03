"""Settings from environment variables, and the provider factory.

LLM_PROVIDER = auto | mock | openrouter | anthropic   (default: auto)
  auto picks OpenRouter if OPENROUTER_API_KEY is set, else Anthropic if ANTHROPIC_API_KEY
  is set, else the offline mock.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .judge import Judge, LLMJudge
from .llm import (ANTHROPIC_DEFAULT_MODEL, OPENROUTER_DEFAULT_MODEL, OPENROUTER_DEFAULT_VISION_MODEL,
                  AnthropicBackend, OpenRouterBackend)
from .mock import MockJudge, MockStudent
from .student import LLMStudent, Student

DOTENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def read_dotenv(path: str | Path | None = None) -> dict[str, str]:
    """Parse a simple KEY=value .env file (comments, blank lines, quotes and `export` allowed)."""
    values: dict[str, str] = {}
    try:
        lines = Path(path or DOTENV_PATH).read_text(encoding="utf-8").splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and value:
            values[key] = value
    return values


def project_env() -> dict[str, str]:
    """The project's .env file, overridden by real environment variables."""
    return {**read_dotenv(), **os.environ}


PROVIDERS = ("mock", "openrouter", "anthropic")
PROVIDER_LABELS = {
    "mock": "Offline mock (no key)",
    "openrouter": "OpenRouter (free models)",
    "anthropic": "Anthropic Claude",
}
KEY_VARS = {"openrouter": "OPENROUTER_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}


@dataclass
class Settings:
    provider: str = "mock"
    api_key: str | None = None
    student_model: str = ""
    judge_model: str = ""
    student_effort: str = "low"       # Anthropic only
    judge_effort: str = "medium"      # Anthropic only
    threshold: float = 0.6
    max_turns: int = 10
    confirmations: int = 2
    mock_delay: float = 0.0           # seconds the offline student "types" (UI realism only)
    vision_model: str = ""            # OpenRouter model for reading syllabus photos (blank: default)

    @property
    def label(self) -> str:
        if self.provider == "mock":
            return PROVIDER_LABELS["mock"]
        if self.student_model == self.judge_model:
            return f"{PROVIDER_LABELS[self.provider]} · {self.student_model}"
        return f"{PROVIDER_LABELS[self.provider]} · student {self.student_model} · judge {self.judge_model}"


def env_float(env: Mapping[str, str], key: str, default: float) -> float:
    try:
        val = env.get(key)
        return float(val) if val not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    try:
        return int(env.get(key, default))
    except (TypeError, ValueError):
        return default


def resolve_provider(requested: str | None, env: Mapping[str, str]) -> str:
    requested = (requested or "auto").strip().lower()
    if requested in PROVIDERS:
        return requested
    if env.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if env.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "mock"


def default_models(provider: str, env: Mapping[str, str]) -> tuple[str, str]:
    if provider == "anthropic":
        base = env.get("ANTHROPIC_MODEL", ANTHROPIC_DEFAULT_MODEL)
        return env.get("ANTHROPIC_STUDENT_MODEL", base), env.get("ANTHROPIC_JUDGE_MODEL", base)
    if provider == "openrouter":
        base = env.get("OPENROUTER_MODEL", OPENROUTER_DEFAULT_MODEL)
        return env.get("OPENROUTER_STUDENT_MODEL", base), env.get("OPENROUTER_JUDGE_MODEL", base)
    return "mock", "mock"


def load_settings(env: Mapping[str, str] | None = None, provider: str | None = None) -> Settings:
    env = project_env() if env is None else env
    chosen = resolve_provider(provider or env.get("LLM_PROVIDER"), env)
    student_model, judge_model = default_models(chosen, env)
    return Settings(
        provider=chosen,
        api_key=env.get(KEY_VARS[chosen]) if chosen in KEY_VARS else None,
        student_model=student_model,
        judge_model=judge_model,
        student_effort=env.get("ANTHROPIC_STUDENT_EFFORT", "low"),
        judge_effort=env.get("ANTHROPIC_JUDGE_EFFORT", "medium"),
        threshold=env_float(env, "CK_CONFIDENCE_THRESHOLD", 0.6),
        max_turns=_int(env, "CK_MAX_TURNS", 10),
        confirmations=_int(env, "CK_CONFIRMATIONS", 2),
        mock_delay=env_float(env, "CK_MOCK_DELAY", 0.0),
        vision_model=env.get("OPENROUTER_VISION_MODEL", "") if chosen == "openrouter" else "",
    )


def build_components(settings: Settings, student_name: str = "Milo") -> tuple[Student, Judge]:
    """Return (student, judge) for the configured provider. Raises ValueError if a key is missing."""
    if settings.provider == "mock":
        return MockStudent(student_name, delay=settings.mock_delay), MockJudge()
    if not settings.api_key:
        raise ValueError(f"{KEY_VARS[settings.provider]} is not set.")
    if settings.provider == "anthropic":
        backend = AnthropicBackend(
            api_key=settings.api_key, student_model=settings.student_model,
            judge_model=settings.judge_model, student_effort=settings.student_effort,
            judge_effort=settings.judge_effort,
        )
    elif settings.provider == "openrouter":
        backend = OpenRouterBackend(
            api_key=settings.api_key, student_model=settings.student_model,
            judge_model=settings.judge_model, vision_model=settings.vision_model or OPENROUTER_DEFAULT_VISION_MODEL,
        )
    else:
        raise ValueError(f"Unknown provider {settings.provider!r}")
    return LLMStudent(backend, student_name), LLMJudge(backend, student_name)
