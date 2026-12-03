"""Provider backends for the two LLM roles (student and judge).

Three providers are supported:

* ``anthropic``  - Claude via the official Anthropic SDK (default model: claude-opus-5-5)
* ``openrouter`` - any OpenRouter model (e.g. a ``:free`` model) via its OpenAI-compatible API
* ``mock``       - no network at all; see ``mock.py`` (handled in ``factory.py``)

Every backend exposes one method, :meth:`LLMBackend.complete`, and raises
:class:`LLMError` (never a raw SDK exception) so the app can apply its fallbacks.
"""

from __future__ import annotations

import base64
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

# student / judge: the two per-turn calls. generator: builds lessons and quizzes from a syllabus.
# vision: reads photos and scans of a syllabus.
Role = Literal["student", "judge", "generator", "vision"]

ANTHROPIC_DEFAULT_MODEL = "claude-opus-5-5"
OPENROUTER_DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
OPENROUTER_DEFAULT_VISION_MODEL = "nvidia/nemotron-3.5-super-vl:free"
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
    images: tuple[tuple[bytes, str], ...] = ()     # (raw bytes, media type) shown before the text


_LONG_ROLES = ("generator", "vision")   # bigger outputs, longer timeouts

# Many free OpenRouter models are "reasoning" models: their hidden thinking counts against
# max_tokens, so a tight cap can leave nothing for the answer (an empty reply). The student is
# a character making small talk and vision only transcribes, so both skip reasoning. The judge
# and generator keep it and get budgets big enough for reasoning plus the answer.
_OR_MAX_TOKENS = {"student": 600, "vision": 4000, "judge": 4000, "generator": 12000}
# Reasoning plus a 4000-token judge reply can take well over a minute on a free model, so the judge
# also gets a longer timeout than the client's 60 s default.
_OR_TIMEOUTS = {"judge": 150.0, "generator": 180.0, "vision": 180.0}
_OR_NO_REASONING_ROLES = ("student", "vision")
_OR_NO_REASONING = {"reasoning": {"enabled": False}}


class LLMBackend(ABC):
    provider: str = "base"

    def __init__(self, student_model: str, judge_model: str, vision_model: str | None = None):
        self.student_model = student_model
        self.judge_model = judge_model
        self.vision_model = vision_model or judge_model

    def model_for(self, role: Role) -> str:
        if role == "student":
            return self.student_model
        if role == "vision":
            return self.vision_model
        return self.judge_model         # judge and generator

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
                 judge_effort: str = "medium", timeout: float = 60.0, client=None,
                 vision_model: str | None = None):
        super().__init__(student_model, judge_model, vision_model)
        self.efforts = {"student": student_effort, "judge": judge_effort, "generator": "medium", "vision": "low"}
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
            messages=[{"role": m.role, "content": self._content(m)} for m in messages],
            output_config=output_config,
        )
        client = self.client
        if role in _LONG_ROLES and hasattr(client, "with_options"):
            client = client.with_options(timeout=180.0)
        try:
            if model in _SERVER_FALLBACK_MODELS:
                # On a safety decline the API re-runs the request on a fallback model.
                response = client.beta.messages.create(
                    **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                )
            else:
                response = client.messages.create(**kwargs)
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

    @staticmethod
    def _content(m: Message):
        if not m.images:
            return m.content
        blocks: list[dict] = [
            {"type": "image", "source": {"type": "base64", "media_type": mime,
                                         "data": base64.standard_b64encode(data).decode("ascii")}}
            for data, mime in m.images
        ]
        return blocks + [{"type": "text", "text": m.content}]


class OpenRouterBackend(LLMBackend):
    """OpenRouter exposes an OpenAI-compatible Chat Completions API."""

    provider = "openrouter"

    def __init__(self, api_key: str, student_model: str = OPENROUTER_DEFAULT_MODEL,
                 judge_model: str = OPENROUTER_DEFAULT_MODEL, timeout: float = 60.0,
                 json_mode: bool = True, client=None, vision_model: str = OPENROUTER_DEFAULT_VISION_MODEL):
        super().__init__(student_model, judge_model, vision_model)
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
        kwargs: dict = dict(
            model=self.model_for(role),
            messages=[{"role": "system", "content": system}]
            + [{"role": m.role, "content": self._content(m)} for m in messages],
            max_tokens=_OR_MAX_TOKENS[role],
            temperature=0.8 if role == "student" else (0.5 if role == "generator" else 0.0),
        )
        client = self.client
        if role in _OR_TIMEOUTS and hasattr(client, "with_options"):
            client = client.with_options(timeout=_OR_TIMEOUTS[role])
        optional: dict = {}
        if json_schema is not None and self.json_mode:
            optional["response_format"] = {"type": "json_object"}
        if role in _OR_NO_REASONING_ROLES:
            optional["extra_body"] = _OR_NO_REASONING
        text, finish = self._read(self._request(client, kwargs, optional))
        if (not text or finish == "length") and "extra_body" not in optional:
            # The model's hidden reasoning used up the token budget, leaving the answer empty or
            # cut off. Ask once more with reasoning switched off.
            retry_text, _ = self._read(self._request(client, kwargs, {**optional, "extra_body": _OR_NO_REASONING}))
            text = retry_text or text
        if not text:
            raise LLMError("empty", "The model returned an empty message.")
        return text

    @staticmethod
    def _request(client, kwargs: dict, optional: dict):
        """Send one request. On a 400, strip unsupported optional parameters cleanly:
        drop the reasoning setting before dropping JSON mode."""
        import openai

        attempts = [optional]
        if "extra_body" in optional:
            without_reasoning = {k: v for k, v in optional.items() if k != "extra_body"}
            if without_reasoning:
                attempts.append(without_reasoning)
        if optional:
            attempts.append({})

        try:
            for i, opt in enumerate(attempts):
                try:
                    return client.chat.completions.create(**kwargs, **opt)
                except openai.BadRequestError:
                    if i == len(attempts) - 1:
                        raise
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

    @staticmethod
    def _read(response) -> tuple[str, str | None]:
        """Return (text, finish_reason). The text may be empty; the caller decides what to do."""
        # OpenRouter can return HTTP 200 with an error object instead of choices.
        error = getattr(response, "error", None)
        if error:
            msg = error.get("message", str(error)) if isinstance(error, dict) else str(error)
            code = error.get("code", 0) if isinstance(error, dict) else 0
            raise LLMError(_status_kind(int(code or 0), msg) if code else "server", msg)
        if not getattr(response, "choices", None):
            return "", None
        choice = response.choices[0]
        finish = getattr(choice, "finish_reason", None)
        if finish == "content_filter":
            raise LLMError("refusal", "The model's content filter blocked the reply.")
        return (choice.message.content or "").strip(), finish

    @staticmethod
    def _content(m: Message):
        if not m.images:
            return m.content
        parts: list[dict] = [
            {"type": "image_url", "image_url": {
                "url": f"data:{mime};base64,{base64.standard_b64encode(data).decode('ascii')}"}}
            for data, mime in m.images
        ]
        return parts + [{"type": "text", "text": m.content}]
