"""End-to-end UI tests with Streamlit's AppTest (runs the real app script, no browser)."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in ("LLM_PROVIDER", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_BASE_URL"):
        monkeypatch.delenv(var, raising=False)


def _notes(at):
    return " ".join(m.value for m in at.markdown if "ck-note" in m.value)


def test_home_page_in_mock_mode():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.session_state.provider == "mock"
    assert any(b.label == "Start lesson" for b in at.button)


def test_full_lesson_to_gap_map():
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["lesson"] = "phys_heavier_falls_faster"
    at.run()
    assert at.session_state.session.misconception.id == "phys_heavier_falls_faster"
    for msg in ["What's your favorite pizza?",
                "All objects fall at the same rate, whatever their mass.",
                "ok",
                "Gravity pulls harder on heavy things, but they have more inertia, so it cancels. "
                "Feathers are slowed by air resistance; in a vacuum they land together.",
                "No, on Earth the only difference is air resistance, not weight."]:
        at.chat_input[0].set_value(msg).run()
        assert not at.exception
    notes = _notes(at)
    assert "off-topic" in notes and "clarifying question" in notes and "Meter is now 100%" in notes
    s = at.session_state.session
    assert s.meter == 100 and s.end_reason == "understood"
    assert any("Gap map" in h.value for h in at.subheader)
    assert len(at.chat_input) == 0


def test_end_lesson_button_shows_gap_map():
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["lesson"] = "math_point_nine_repeating"
    at.run()
    at.chat_input[0].set_value("The nines go on forever.").run()
    next(b for b in at.button if b.label == "End lesson and see the gap map").click().run()
    assert not at.exception
    assert at.session_state.session.end_reason == "ended_by_user"
    assert any("Gap map" in h.value for h in at.subheader)


def test_missing_key_offers_mock_mode(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert at.session_state.provider == "openrouter"
    assert any("OPENROUTER_API_KEY is not set" in w.value for w in at.warning)
    next(b for b in at.button if b.label == "Use offline mock mode").click().run()
    assert at.session_state.provider == "mock" and not at.warning


def test_api_failure_falls_back_gracefully(monkeypatch):
    # A key is set but the endpoint is unreachable: both calls fail fast with a connection error.
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "http://127.0.0.1:9/api/v1")
    at = AppTest.from_file(APP, default_timeout=90)
    at.query_params["lesson"] = "bio_plant_mass_soil"
    at.run()
    at.chat_input[0].set_value("Plants get most of their mass from carbon dioxide in the air.").run()
    assert not at.exception
    s = at.session_state.session
    teacher = s.turns[1]
    assert {"judge_failed", "student_fallback"} <= set(teacher.events)
    assert s.meter == 0 and s.turns[2].role == "student" and s.turns[2].text
    notes = _notes(at)
    assert "judge is unavailable" in notes and "backup reply" in notes
