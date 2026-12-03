"""End-to-end UI tests with Streamlit's AppTest (runs the real app script, no browser)."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in ("LLM_PROVIDER", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_BASE_URL",
                "CK_SYLLABUS_STORAGE", "CK_CONFIDENCE_THRESHOLD", "CK_MAX_TURNS", "CK_CONFIRMATIONS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("CK_MOCK_DELAY", "0")


def _html(at) -> str:
    return " ".join(h.value for h in at.get("html"))


def _button(at, key):
    return next(b for b in at.button if b.key == key)


def test_home_page_in_mock_mode():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.session_state.provider == "mock"
    keys = {b.key for b in at.button}
    assert {"home_Physics", "home_Biology", "home_Math", "home_Surprise", "new_Physics"} <= keys
    assert "Teach Milo something" in _html(at)
    assert "No chats yet" in _html(at)


def test_subject_button_starts_a_chat_in_that_subject():
    at = AppTest.from_file(APP, default_timeout=30).run()
    _button(at, "home_Biology").click().run()
    s = at.session_state.session
    assert s.misconception.subject == "Biology"
    html = _html(at)
    assert s.misconception.opening_line.replace("'", "&#x27;") in html
    assert 'class="ck row active"' in html          # the new chat shows in the chat list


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
    html = _html(at)
    assert "Off-topic" in html and "clarifying question" in html and "Meter is now 100%" in html
    s = at.session_state.session
    assert s.meter == 100 and s.end_reason == "understood"
    assert "Gap map" in html and "gets it now" in html
    assert at.chat_input[0].disabled


def test_menu_end_lesson_shows_gap_map():
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["lesson"] = "math_point_nine_repeating"
    at.run()
    at.chat_input[0].set_value("The nines go on forever.").run()
    _button(at, "end").click().run()
    assert not at.exception
    assert at.session_state.session.end_reason == "ended_by_user"
    assert "Gap map" in _html(at)


def test_switching_between_chats_keeps_each_lesson():
    at = AppTest.from_file(APP, default_timeout=30).run()
    _button(at, "new_Physics").click().run()
    first = at.session_state.session
    at.chat_input[0].set_value("Everything falls at the same rate.").run()
    _button(at, "new_Math").click().run()
    assert at.session_state.session is not first and len(at.session_state.lessons) == 2
    _button(at, "lbtn_0").click().run()                 # reopen the first chat
    assert at.session_state.session is first
    assert first.teacher_turns == 1


def test_judge_spoilers_toggle_shows_verdicts():
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["lesson"] = "phys_heavier_falls_faster"
    at.run()
    at.chat_input[0].set_value("Everything falls at the same rate.").run()
    assert "judge → resolved" not in _html(at)
    at.toggle(key="show_judge").set_value(True).run()
    assert "judge → resolved=false" in _html(at)


def test_missing_key_offers_mock_mode(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert at.session_state.provider == "openrouter"
    assert any("OPENROUTER_API_KEY is not set" in w.value for w in at.warning)
    _button(at, "mock_switch").click().run()
    assert at.session_state.provider == "mock" and not at.warning


def test_starting_a_chat_without_a_key_shows_a_toast(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    at = AppTest.from_file(APP, default_timeout=30).run()
    _button(at, "new_Physics").click().run()
    assert at.session_state.session is None
    assert any("Couldn't start a chat" in t.value for t in at.toast)


def test_unknown_lesson_link_says_it_picked_a_random_one():
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["lesson"] = "no_such_lesson"
    at.run()
    assert at.session_state.session is not None
    assert any("no lesson called" in t.value for t in at.toast)


def test_lesson_settings_default_to_env_values(monkeypatch):
    monkeypatch.setenv("CK_MAX_TURNS", "6")
    monkeypatch.setenv("CK_CONFIRMATIONS", "1")
    monkeypatch.setenv("CK_CONFIDENCE_THRESHOLD", "0.72")
    at = AppTest.from_file(APP, default_timeout=30).run()
    _button(at, "home_Physics").click().run()
    s = at.session_state.session
    assert (s.max_turns, s.confirmations_required) == (6, 1)
    assert s.threshold == pytest.approx(0.7)                 # snapped to the slider's 0.05 steps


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
    html = _html(at)
    assert "judge is unavailable" in html and "backup reply" in html


# ---------------------------------------------------------------- syllabus page
@pytest.fixture
def syl_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CK_SYLLABUS_DIR", str(tmp_path))
    return tmp_path


def _load_sample_and_save(at):
    _button(at, "nav_syllabus").click().run()
    assert at.session_state.view == "syllabus"
    _button(at, "syl_sample").click().run()
    assert len(at.session_state.syl_draft["rows"]) == 18
    _button(at, "syl_save").click().run()
    assert not at.exception


def test_syllabus_sample_saves_and_offline_quiz_runs(syl_dir):
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    assert list(syl_dir.glob("*.json"))                       # saved to disk
    syl = next(iter(at.session_state.syllabi.values()))
    assert syl.counts[:3] == (2, 4, 18)
    # Teach mode needs an AI model in mock mode; quiz mode works offline.
    assert _button(at, "syl_start").disabled
    at.session_state["pick_mode"] = "Quiz me"
    at.run()
    _button(at, "syl_start").click().run()
    s = at.session_state.session
    assert s.kind == "quiz" and s.quiz.source == "offline" and at.session_state.view == "chat"
    assert "Exam readiness" in _html(at) and s.quiz.questions[0].question.replace("'", "&#x27;") in _html(at)
    at.chat_input[0].set_value("skip").run()
    assert s.index == 1 and "Skipped" in _html(at)
    _button(at, "end").click().run()
    assert "Quiz gap map" in _html(at)
    assert len(syl.quizzes) == 1                              # cached for replay
    assert any("📝" in h.value and "row" in h.value for h in at.get("html"))   # quiz shows in the chat list


def test_replaying_a_saved_quiz_with_no_questions_shows_an_error(syl_dir):
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    at.session_state["pick_mode"] = "Quiz me"
    at.run()
    _button(at, "syl_start").click().run()
    syl = next(iter(at.session_state.syllabi.values()))
    syl.quizzes[0]["questions"] = []                           # e.g. a hand-edited JSON export
    _button(at, "nav_syllabus").click().run()
    _button(at, "replay_q_0").click().run()
    assert not at.exception
    assert any("Couldn't load saved quiz" in e.value for e in at.error)


def test_saved_syllabus_reloads_and_can_be_deleted(syl_dir):
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    fresh = AppTest.from_file(APP, default_timeout=30).run()   # new browser session, same server
    assert len(fresh.session_state.syllabi) == 1
    _button(fresh, "nav_syllabus").click().run()
    sid = next(iter(fresh.session_state.syllabi))
    _button(fresh, f"syl_del_{sid}").click().run()
    assert not fresh.session_state.syllabi and not list(syl_dir.glob("*.json"))


def test_session_storage_keeps_syllabi_off_disk(syl_dir, monkeypatch):
    monkeypatch.setenv("CK_SYLLABUS_STORAGE", "session")
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    assert len(at.session_state.syllabi) == 1 and not list(syl_dir.glob("*.json"))
    assert any("stay in this browser tab" in c.value for c in at.caption)
    fresh = AppTest.from_file(APP, default_timeout=30).run()   # another visitor sees nothing
    assert not fresh.session_state.syllabi


def test_pasted_text_without_units_asks_for_help(syl_dir):
    at = AppTest.from_file(APP, default_timeout=30).run()
    _button(at, "nav_syllabus").click().run()
    at.text_area(key="syl_paste").set_value("Some notes without any structure.").run()
    _button(at, "syl_read").click().run()
    assert any("No units were found" in i.value for i in at.info)


def test_teach_from_syllabus_with_a_scripted_model(syl_dir, monkeypatch):
    """Full AI path through the real app: generate a misconception, judge, student reply."""
    import json as _json

    import confused_kid.config as config
    from confused_kid.judge import LLMJudge
    from confused_kid.student import LLMStudent
    from test_generate import LESSON

    class RoleBackend:
        provider = "fake"

        def __init__(self):
            self.replies = {
                "generator": [_json.dumps(LESSON)],
                "judge": ['{"resolved": false, "confidence": 0.9, "missing_points": ["uses_stack"]}'],
                "student": ["Sam: Okay, but where do the operators wait while you scan?"],
            }
            self.roles = []

        def complete(self, *, role, system, messages, json_schema=None):
            self.roles.append(role)
            return self.replies[role].pop(0)

    backend = RoleBackend()
    monkeypatch.setattr(config, "build_components",
                        lambda settings, name="Milo": (LLMStudent(backend), LLMJudge(backend)))
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    assert not _button(at, "syl_start").disabled               # an AI model is available
    _button(at, "syl_start").click().run()
    s = at.session_state.session
    assert s.kind == "teach" and s.persona.name == "Sam" and s.misconception.source == "syllabus"
    assert LESSON["opening_line"] in _html(at).replace("&#x27;", "'")
    at.chat_input[0].set_value("Operators come out by precedence, so * goes before +.").run()
    assert backend.roles == ["generator", "judge", "student"]
    assert s.turns[-1].text == "Okay, but where do the operators wait while you scan?"
    saved = next(iter(at.session_state.syllabi.values()))
    assert saved.lessons[0]["concept"] == LESSON["concept"]   # cached for offline replay


def test_saving_two_syllabi_with_same_title_does_not_overwrite(syl_dir):
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    first = next(iter(at.session_state.syllabi.values()))
    first.lessons.append({"concept": "old lesson"})
    _button(at, "syl_sample").click().run()
    _button(at, "syl_save").click().run()
    assert len(at.session_state.syllabi) == 2
    ids = list(at.session_state.syllabi)
    assert ids == ["sample-b-tech-cse", "sample-b-tech-cse-2"]
    assert at.session_state.syllabi["sample-b-tech-cse-2"].lessons == []


def test_damaged_syllabus_files_on_disk_dont_break_the_page(syl_dir):
    (syl_dir / "empty.json").write_text('{"id": "empty", "title": "Empty", "semesters": []}', encoding="utf-8")
    (syl_dir / "bad-lessons.json").write_text(json.dumps({
        "id": "bad-lessons", "title": "Bad lessons", "lessons": "oops", "quizzes": [{"questions": 5}],
        "semesters": [{"label": "Semester I", "courses": [{"name": "C", "units": [{"label": "Unit I"}]}]}],
    }), encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert list(at.session_state.syllabi) == ["bad-lessons"]
    _button(at, "nav_syllabus").click().run()
    assert not at.exception
    assert _button(at, "syl_del_bad-lessons")                  # still deletable from the page


def test_failed_save_warns_and_keeps_the_syllabus_in_the_tab(tmp_path, monkeypatch):
    blocked = tmp_path / "not-a-folder"                         # stands in for read-only hosting
    blocked.write_text("x", encoding="utf-8")
    monkeypatch.setenv("CK_SYLLABUS_DIR", str(blocked))
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    assert len(at.session_state.syllabi) == 1
    assert any("Couldn't save" in t.value for t in at.toast)
    assert any("Couldn't save" in w.value and "Export" in w.value for w in at.warning)
    assert any(s.value.startswith("Added") for s in at.success)


def test_failed_delete_keeps_the_syllabus(syl_dir):
    at = AppTest.from_file(APP, default_timeout=30).run()
    _load_sample_and_save(at)
    sid = next(iter(at.session_state.syllabi))
    path = syl_dir / f"{sid}.json"
    path.unlink()
    path.mkdir()                                                # can't be removed like a file
    _button(at, f"syl_del_{sid}").click().run()
    assert not at.exception and sid in at.session_state.syllabi
    assert any("Couldn't delete" in e.value for e in at.error)
