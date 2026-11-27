"""Provider backends for the two LLM roles (student and judge).

Three providers are supported:

* ``anthropic``  - Claude via the official Anthropic SDK (default model: claude-opus-5-5)
* ``openrouter`` - any OpenRouter model (e.g. a ``:free`` model) via its OpenAI-compatible API
* ``mock``       - no network at all; see ``mock.py`` (handled in ``factory.py``)

Every backend exposes one method, :meth:`LLMBackend.complete`, and raises
:class:`LLMError` (never a raw SDK exception) so the app can apply its fallbacks.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

Role = Literal["student", "judge"]

ANTHROPIC_DEFAULT_MODEL = "claude-opus-5-5"
OPENROUTER_DEFAULT_MODEL = "meta-llama/llama-3.3-70b-instruct:free"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# Models that accept the server-side refusal fallback parameter (see Anthropic docs).
_SERVER_FALLBACK_MODELS = {
    "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1",
}


class LLMError(Exception):
    """A provider call failed. ``kind`` drives the user-facing message and fallback."""

    KINDS = ("auth", "billing", "rate_limit", "timeout", "connection", "server",
             "bad_request", "refusal", "empty", "invalid", "unknown")

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind if kind in self.KINDS else "unknown"
        self.message = message

    @property
    def persistent(self) -> bool:
        """True when retrying won't help (bad key, no credit, bad model name)."""
        return self.kind in ("auth", "billing", "bad_request")

    def user_message(self) -> str:
        return {
            "auth": "The API key was rejected. Check the key, or switch to offline mock mode.",
            "billing": "The provider says this account has no credit left. Switch to offline mock mode or a free model.",
            "rate_limit": "The provider is rate limiting us (common on free models). Wait a moment and try again.",
            "timeout": "The provider took too long to answer.",
            "connection": "Couldn't reach the provider. Check your internet connection.",
            "server": "The provider had a server error.",
            "bad_request": "The provider rejected the request. Check the model name in settings.",
            "refusal": "The model declined to answer this message.",
            "empty": "The model returned an empty reply.",
            "invalid": "The judge's reply couldn't be read as a verdict.",
            "unknown": "Something unexpected went wrong calling the model.",
        }[self.kind]


@dataclass
class Message:
    role: Literal["user", "assistant"]
    content: str


class LLMBackend(ABC):
    provider: str = "base"

    def __init__(self, student_model: str, judge_model: str):
        self.student_model = student_model
        self.judge_model = judge_model

    def model_for(self, role: Role) -> str:
        return self.student_model if role == "student" else self.judge_model

    @abstractmethod
    def complete(self, *, role: Role, system: str, messages: list[Message],
                 json_schema: dict | None = None) -> str:
        """Return the model's text reply. Raises LLMError on failure."""


def _status_kind(status: int, message: str) -> str:
    low = message.lower()
    if status in (401, 403):
        return "auth"
    if status == 402 or "credit" in low or "billing" in low or "insufficient" in low:
        return "billing"
    if status == 429:
        return "rate_limit"
    if status in (408, 504):
        return "timeout"
    if status >= 500:
        return "server"
    if status in (400, 404, 413, 422):
        return "bad_request"
    return "unknown"


class AnthropicBackend(LLMBackend):
    provider = "anthropic"

    def __init__(self, api_key: str | None = None, student_model: str = ANTHROPIC_DEFAULT_MODEL,
                 judge_model: str = ANTHROPIC_DEFAULT_MODEL, student_effort: str = "low",
                 judge_effort: str = "medium", timeout: float = 60.0, client=None):
        super().__init__(student_model, judge_model)
        self.efforts = {"student": student_effort, "judge": judge_effort}
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
        self.client = client

    def complete(self, *, role: Role, system: str, messages: list[Message],
                 json_schema: dict | None = None) -> str:
        import anthropic

        model = self.model_for(role)
        output_config: dict = {"effort": self.efforts[role]}
        if json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        kwargs: dict = dict(
            model=model,
            max_tokens=16000,
            system=system,
            messages=[{"role": m.role, "content": m.content} for m in messages],
            output_config=output_config,
        )
        try:
            if model in _SERVER_FALLBACK_MODELS:
                # On a safety decline the API re-runs the request on a fallback model.
                response = self.client.beta.messages.create(
                    **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                )
            else:
                response = self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise LLMError("auth", str(e)) from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError("auth", str(e)) from e
        except anthropic.RateLimitError as e:
            raise LLMError("rate_limit", str(e)) from e
        except anthropic.APITimeoutError as e:
            raise LLMError("timeout", str(e)) from e
        except anthropic.APIConnectionError as e:
            raise LLMError("connection", str(e)) from e
        except anthropic.APIStatusError as e:
            raise LLMError(_status_kind(e.status_code, str(e)), str(e)) from e

        if response.stop_reason == "refusal":
            raise LLMError("refusal", "The model declined this request.")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if not text:
            raise LLMError("empty", f"No text in response (stop_reason={response.stop_reason}).")
        return text


class OpenRouterBackend(LLMBackend):
    """OpenRouter exposes an OpenAI-compatible Chat Completions API."""

    provider = "openrouter"

    def __init__(self, api_key: str, student_model: str = OPENROUTER_DEFAULT_MODEL,
                 judge_model: str = OPENROUTER_DEFAULT_MODEL, timeout: float = 60.0,
                 json_mode: bool = True, client=None):
        super().__init__(student_model, judge_model)
        self.json_mode = json_mode
        if client is None:
            import openai

            client = openai.OpenAI(
                base_url=os.environ.get("OPENROUTER_BASE_URL", OPENROUTER_BASE_URL),
                api_key=api_key, timeout=timeout, max_retries=2,
                default_headers={"X-Title": "Confused Kid"},
            )
        self.client = client

    def complete(self, *, role: Role, system: str, messages: list[Message],
                 json_schema: dict | None = None) -> str:
        import openai

        kwargs: dict = dict(
            model=self.model_for(role),
            messages=[{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
            max_tokens=1200 if role == "judge" else 400,
            temperature=0.0 if role == "judge" else 0.8,
        )
        want_json = json_schema is not None and self.json_mode
        try:
            try:
                response = self.client.chat.completions.create(
                    **kwargs, **({"response_format": {"type": "json_object"}} if want_json else {}),
                )
            except openai.BadRequestError:
                if not want_json:
                    raise
                # Some free models don't support JSON mode: retry with prompt-only JSON.
                response = self.client.chat.completions.create(**kwargs)
        except openai.AuthenticationError as e:
            raise LLMError("auth", str(e)) from e
        except openai.PermissionDeniedError as e:
            raise LLMError("auth", str(e)) from e
        except openai.RateLimitError as e:
            raise LLMError("rate_limit", str(e)) from e
        except openai.APITimeoutError as e:
            raise LLMError("timeout", str(e)) from e
        except openai.APIConnectionError as e:
            raise LLMError("connection", str(e)) from e
        except openai.APIStatusError as e:
            raise LLMError(_status_kind(e.status_code, str(e)), str(e)) from e

        # OpenRouter can return HTTP 200 with an error object instead of choices.
        error = getattr(response, "error", None)
        if error:
            msg = error.get("message", str(error)) if isinstance(error, dict) else str(error)
            code = error.get("code", 0) if isinstance(error, dict) else 0
            raise LLMError(_status_kind(int(code or 0), msg) if code else "server", msg)
        if not getattr(response, "choices", None):
            raise LLMError("empty", "No choices in response.")
        choice = response.choices[0]
        if getattr(choice, "finish_reason", None) == "content_filter":
            raise LLMError("refusal", "The model's content filter blocked the reply.")
        text = (choice.message.content or "").strip()
        if not text:
            raise LLMError("empty", "The model returned an empty message.")
        return text
