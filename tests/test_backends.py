"""Backend request shapes and error mapping, using fake SDK clients (no network)."""

from types import SimpleNamespace as NS

import anthropic
import httpx2
import openai
import pytest

from confused_kid.llm import AnthropicBackend, LLMError, Message, OpenRouterBackend

REQ = httpx2.Request("POST", "https://example.invalid/v1")


def _resp(status):
    return httpx2.Response(status, request=REQ)


# ---------------------------------------------------------------- Anthropic
class FakeAnthropicMessages:
    def __init__(self, result):
        self.result = result
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def anthropic_client(result):
    msgs = FakeAnthropicMessages(result)
    return NS(messages=msgs, beta=NS(messages=msgs)), msgs


def a_msg(text, stop="end_turn"):
    return NS(stop_reason=stop, content=[NS(type="thinking", thinking=""), NS(type="text", text=text)])


def test_anthropic_judge_request_shape():
    client, msgs = anthropic_client(a_msg('{"resolved": true}'))
    b = AnthropicBackend(client=client)
    out = b.complete(role="judge", system="SYS", messages=[Message("user", "hi")], json_schema={"type": "object"})
    assert out == '{"resolved": true}'
    kw = msgs.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["system"] == "SYS"
    assert kw["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert "temperature" not in kw and "thinking" not in kw


def test_anthropic_student_uses_low_effort_and_no_schema():
    client, msgs = anthropic_client(a_msg("Hi!"))
    AnthropicBackend(client=client).complete(role="student", system="S", messages=[Message("user", "x")])
    assert msgs.kwargs["output_config"] == {"effort": "low"}


def test_anthropic_model_without_server_fallback_uses_plain_endpoint():
    plain = FakeAnthropicMessages(a_msg("ok"))
    beta = FakeAnthropicMessages(a_msg("ok"))
    client = NS(messages=plain, beta=NS(messages=beta))
    AnthropicBackend(client=client, student_model="claude-haiku-5-5").complete(
        role="student", system="S", messages=[Message("user", "x")])
    assert plain.kwargs is not None and beta.kwargs is None
    assert "fallbacks" not in plain.kwargs


@pytest.mark.parametrize("response, kind", [
    (a_msg("", stop="refusal"), "refusal"),
    (a_msg("   "), "empty"),
])
def test_anthropic_bad_responses(response, kind):
    client, _ = anthropic_client(response)
    with pytest.raises(LLMError) as e:
        AnthropicBackend(client=client).complete(role="student", system="S", messages=[])
    assert e.value.kind == kind


@pytest.mark.parametrize("exc, kind", [
    (anthropic.AuthenticationError("bad key", response=_resp(401), body=None), "auth"),
    (anthropic.RateLimitError("slow down", response=_resp(429), body=None), "rate_limit"),
    (anthropic.BadRequestError("Your credit balance is too low", response=_resp(400), body=None), "billing"),
    (anthropic.NotFoundError("model not found", response=_resp(404), body=None), "bad_request"),
    (anthropic.InternalServerError("boom", response=_resp(500), body=None), "server"),
    (anthropic.APITimeoutError(request=REQ), "timeout"),
    (anthropic.APIConnectionError(request=REQ), "connection"),
])
def test_anthropic_error_mapping(exc, kind):
    client, _ = anthropic_client(exc)
    with pytest.raises(LLMError) as e:
        AnthropicBackend(client=client).complete(role="judge", system="S", messages=[])
    assert e.value.kind == kind
    assert e.value.user_message()


# ---------------------------------------------------------------- OpenRouter
class FakeCompletions:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def or_client(*results):
    comp = FakeCompletions(*results)
    return NS(chat=NS(completions=comp)), comp


def o_msg(text, finish="stop"):
    return NS(error=None, choices=[NS(finish_reason=finish, message=NS(content=text))])


def test_openrouter_request_shape_and_json_mode():
    client, comp = or_client(o_msg('{"resolved": false}'))
    b = OpenRouterBackend(api_key="k", client=client, judge_model="some/model:free")
    b.complete(role="judge", system="SYS", messages=[Message("user", "hi")], json_schema={"type": "object"})
    kw = comp.calls[0]
    assert kw["model"] == "some/model:free"
    assert kw["messages"][0] == {"role": "system", "content": "SYS"}
    assert kw["response_format"] == {"type": "json_object"} and kw["temperature"] == 0.0


def test_openrouter_retries_without_json_mode_when_unsupported():
    client, comp = or_client(openai.BadRequestError("response_format unsupported", response=_resp(400), body=None),
                             o_msg('{"resolved": false}'))
    out = OpenRouterBackend(api_key="k", client=client).complete(
        role="judge", system="S", messages=[], json_schema={"type": "object"})
    assert out == '{"resolved": false}'
    assert "response_format" not in comp.calls[1]


@pytest.mark.parametrize("response, kind", [
    (NS(error={"message": "Rate limit exceeded", "code": 429}, choices=None), "rate_limit"),
    (NS(error=None, choices=[]), "empty"),
    (o_msg(None), "empty"),
    (o_msg("", finish="content_filter"), "refusal"),
])
def test_openrouter_bad_responses(response, kind):
    client, _ = or_client(response)
    with pytest.raises(LLMError) as e:
        OpenRouterBackend(api_key="k", client=client).complete(role="student", system="S", messages=[])
    assert e.value.kind == kind


@pytest.mark.parametrize("exc, kind", [
    (openai.AuthenticationError("no auth", response=_resp(401), body=None), "auth"),
    (openai.APIStatusError("Insufficient credits", response=_resp(402), body=None), "billing"),
    (openai.RateLimitError("free tier limit", response=_resp(429), body=None), "rate_limit"),
    (openai.APIConnectionError(request=REQ), "connection"),
])
def test_openrouter_error_mapping(exc, kind):
    client, _ = or_client(exc)
    with pytest.raises(LLMError) as e:
        OpenRouterBackend(api_key="k", client=client).complete(role="student", system="S", messages=[])
    assert e.value.kind == kind
