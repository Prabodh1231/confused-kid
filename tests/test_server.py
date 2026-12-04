"""API tests for the web server (confused_kid/server.py), through Starlette's TestClient."""

import json

import pytest
from starlette.testclient import TestClient

import confused_kid.server as server
from confused_kid.server import create_app

LESSON_ID = "phys_heavier_falls_faster"
FULL_LESSON = [
    "What's your favorite pizza?",
    "All objects fall at the same rate, whatever their mass.",
    "ok",
    "Gravity pulls harder on heavy things, but they have more inertia, so it cancels. "
    "Feathers are slowed by air resistance; in a vacuum they land together.",
    "No, on Earth the only difference is air resistance, not weight.",
]


@pytest.fixture
def syl_dir(tmp_path):
    return tmp_path / "syllabi"


@pytest.fixture
def app(syl_dir):
    return create_app({"CK_MOCK_DELAY": "0", "CK_SYLLABUS_DIR": str(syl_dir)})


@pytest.fixture
def client(app):
    with TestClient(app, headers={"X-CK": "1"}) as c:
        yield c


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def start(client, **body):
    return ok(client.post("/api/chats", json=body))


def send(client, chat_id, text):
    return client.post(f"/api/chats/{chat_id}/messages", json={"text": text})


# ---------------------------------------------------------------- basics
def test_state_in_mock_mode_sets_a_session_cookie(client):
    r = client.get("/api/state")
    s = ok(r)
    assert s["provider"]["current"] == "mock" and s["provider"]["ai"] is False and s["provider"]["error"] is None
    assert {x["name"] for x in s["bank"]["subjects"]} >= {"Physics", "Biology", "Math"}
    assert s["chats"] == [] and s["syllabi"] == []
    assert server.COOKIE in r.cookies
    assert "httponly" in r.headers["set-cookie"].lower()


def test_security_headers_on_api_and_frontend(client):
    api = client.get("/api/state")
    assert api.headers["cache-control"] == "no-store"
    assert api.headers["x-content-type-options"] == "nosniff"
    assert "script-src 'self'" in api.headers["content-security-policy"]
    page = client.get("/")
    assert page.status_code == 200 and "<title>" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_writes_without_the_csrf_header_are_refused(client):
    r = client.post("/api/chats", json={}, headers={"X-CK": "0"})
    assert r.status_code == 403
    assert ok(client.get("/api/state"))["chats"] == []


def test_unknown_api_paths_return_json_404(client):
    for method in ("get", "post", "delete"):
        r = client.request(method, "/api/nope")
        assert r.status_code == 404 and r.json() == {"error": "Not found."}


def test_each_browser_gets_its_own_workspace(app):
    with TestClient(app, headers={"X-CK": "1"}) as a, TestClient(app, headers={"X-CK": "1"}) as b:
        chat = start(a, subject="Biology")
        assert [c["id"] for c in ok(a.get("/api/state"))["chats"]] == [chat["id"]]
        assert ok(b.get("/api/state"))["chats"] == []
        assert b.get(f"/api/chats/{chat['id']}").status_code == 404


# ---------------------------------------------------------------- teaching
def test_full_lesson_to_gap_map(client):
    chat = start(client, lesson_id=LESSON_ID)
    assert chat["kind"] == "teach" and chat["persona"]["name"] == "Milo" and chat["is_active"]
    assert chat["intro"].startswith("Milo has one hidden misconception")   # emoji stripped
    assert chat["messages"][0]["role"] == "student" and chat["gap_map"] is None
    events, meters = [], []
    for text in FULL_LESSON:
        d = ok(send(client, chat["id"], text))
        teacher = [m for m in d["messages"] if m["role"] == "teacher"][-1]
        assert teacher["text"] == text
        events += [c["event"] for c in teacher["chips"]]
        meters.append((d["meter_before"], d["meter"]))
    assert {"off_topic", "low_confidence", "confirmed_keyword"} <= set(events)
    assert meters[-1][1] == 100 and all(a <= b for a, b in meters)
    assert not d["is_active"] and d["done"] and d["end_reason"] == "understood"
    assert d["end_chip"]["ok"] and "gets it now" in d["end_chip"]["text"]
    gm = d["gap_map"]
    assert gm["kind"] == "teach" and gm["meter"] == 100 and gm["keyword_confirmations"]
    assert gm["covered"] == len(gm["points"]) and all(p["label"] for p in gm["points"])

    r = send(client, chat["id"], "One more thing")
    assert r.status_code == 409

    md = client.get(f"/api/chats/{chat['id']}/gap-map.md")
    assert md.status_code == 200 and md.text.startswith("#")
    assert 'filename="gap-map-' in md.headers["content-disposition"]
    js = client.get(f"/api/chats/{chat['id']}/session.json")
    data = json.loads(js.text)
    assert data["gap_map"]["meter"] == 100 and len(data["transcript"]) == 1 + 2 * len(FULL_LESSON)


def test_subject_and_unknown_lesson(client):
    assert start(client, subject="Math")["subject"] == "Math"
    d = start(client, lesson_id="no_such_lesson")
    assert "no lesson called" in d["notice"] and d["is_active"]


def test_message_validation(client):
    chat = start(client, subject="Physics")
    assert send(client, chat["id"], "   ").status_code == 400
    assert send(client, chat["id"], "x" * (server.MAX_MESSAGE + 1)).status_code == 400
    assert client.post(f"/api/chats/{chat['id']}/messages", content="not json").status_code == 400
    assert client.post(f"/api/chats/{chat['id']}/messages", json=["a list"]).status_code == 400
    assert send(client, "missing", "hello").status_code == 404


def test_ending_a_lesson_early_shows_gaps(client):
    chat = start(client, lesson_id=LESSON_ID)
    ok(send(client, chat["id"], "All objects fall at the same rate, whatever their mass."))
    d = ok(client.post(f"/api/chats/{chat['id']}/end"))
    assert not d["is_active"] and not d["done"] and d["end_reason"] == "ended_by_user"
    assert d["gap_map"]["meter"] < 100
    gaps = ok(client.get("/api/gaps"))
    assert [f["id"] for f in gaps["finished"]] == [chat["id"]]
    assert gaps["weak"] and all(w["chat_id"] == chat["id"] for w in gaps["weak"])


def test_busy_chat_refuses_overlapping_requests(app, client):
    chat = start(client, subject="Physics")
    ws = next(iter(app.state.ck.workspaces.values()))
    lock = ws.chats[chat["id"]].lock
    lock.acquire()
    try:
        assert ok(client.get(f"/api/chats/{chat['id']}"))["busy"] is True
        assert send(client, chat["id"], "Gravity pulls on everything.").status_code == 409
        assert client.post(f"/api/chats/{chat['id']}/end").status_code == 409
    finally:
        lock.release()
    assert ok(client.get(f"/api/chats/{chat['id']}"))["busy"] is False


# ---------------------------------------------------------------- settings
def test_settings_without_a_key_explain_what_to_do(client):
    s = ok(client.post("/api/settings", json={"provider": "openrouter", "threshold": 5, "max_turns": "x"}))
    assert s["provider"]["current"] == "openrouter" and "OPENROUTER_API_KEY" in s["provider"]["error"]
    assert s["lesson"]["threshold"] == 0.9 and s["lesson"]["max_turns"] == 10
    r = client.post("/api/chats", json={"subject": "Physics"})
    assert r.status_code == 400 and "Paste a key in Settings" in r.json()["error"]
    assert client.post("/api/settings", json={"provider": "gpt"}).status_code == 400


def test_typed_keys_stay_on_the_server(client):
    secret = "sk-or-test-not-a-real-key"
    s = ok(client.post("/api/settings", json={"provider": "openrouter", "api_key": secret,
                                              "student_model": "a/b:free", "judge_model": ""}))
    opt = next(o for o in s["provider"]["options"] if o["id"] == "openrouter")
    assert opt["has_key"] and not opt["key_from_env"] and s["provider"]["error"] is None
    assert opt["student_model"] == "a/b:free" and opt["judge_model"] == opt["default_judge_model"]
    assert secret not in client.get("/api/state").text
    s = ok(client.post("/api/settings", json={"provider": "openrouter", "api_key": ""}))
    assert "OPENROUTER_API_KEY" in s["provider"]["error"]


def test_settings_apply_to_open_chats(client):
    chat = start(client, subject="Physics")
    ok(client.post("/api/settings", json={"threshold": 0.45, "max_turns": 4}))
    d = ok(client.get(f"/api/chats/{chat['id']}"))
    assert d["threshold"] == 0.45


# ---------------------------------------------------------------- syllabi
def save_sample(client):
    draft = ok(client.post("/api/syllabi/sample", json={}))["draft"]
    assert len(draft["rows"]) == 18 and draft["method"] == "Read offline"
    saved = ok(client.post("/api/syllabi", json={"title": draft["title"], "source": draft["source"],
                                                 "rows": draft["rows"]}))
    assert saved["warning"] is None and saved["message"].startswith("Saved")
    return saved["syllabus"]


def first_unit(syl):
    sem = syl["semesters"][0]
    course = sem["courses"][0]
    return {"semester": sem["label"], "course": course["display"], "unit": course["units"][0]["name"]}


def test_sample_syllabus_quiz_replay_export_delete(client, syl_dir):
    syl = save_sample(client)
    assert syl["counts"] == {"semesters": 2, "courses": 4, "units": 18, "topics": syl["counts"]["topics"]}
    assert (syl_dir / f"{syl['id']}.json").exists()
    assert [x["id"] for x in ok(client.get("/api/state"))["syllabi"]] == [syl["id"]]
    pick = first_unit(syl)

    r = client.post(f"/api/syllabi/{syl['id']}/study", json={"mode": "teach", **pick})
    assert r.status_code == 400 and "needs an AI model" in r.json()["error"]
    assert client.post(f"/api/syllabi/{syl['id']}/study", json={"mode": "x", **pick}).status_code == 400
    bad = {**pick, "unit": "Unit 99"}
    assert client.post(f"/api/syllabi/{syl['id']}/study", json={"mode": "quiz", **bad}).status_code == 400

    quiz = ok(client.post(f"/api/syllabi/{syl['id']}/study", json={"mode": "quiz", "questions": 3, **pick}))
    assert quiz["kind"] == "quiz" and quiz["persona"]["name"] == "Sam" and quiz["syllabus_id"] == syl["id"]
    assert quiz["question"] == {"index": 1, "total": 3} and quiz["intro"].startswith("Quiz mode")
    d = ok(send(client, quiz["id"], "skip"))
    assert d["question"]["index"] == 2
    teacher = [m for m in d["messages"] if m["role"] == "teacher"][-1]
    assert "skipped" in [c["event"] for c in teacher["chips"]]
    d = ok(client.post(f"/api/chats/{quiz['id']}/end"))
    assert d["gap_map"]["kind"] == "quiz" and not d["done"]

    detail = ok(client.get(f"/api/syllabi/{syl['id']}"))
    assert detail["saved_quizzes"] == [{"index": 0, "context": detail["saved_quizzes"][0]["context"],
                                        "source": "offline", "questions": 3}]
    assert detail["saved_quizzes"][0]["context"] == detail["semesters"][0]["courses"][0]["units"][0]["context"]
    again = ok(client.post(f"/api/syllabi/{syl['id']}/replay", json={"kind": "quiz", "index": 0}))
    assert again["kind"] == "quiz" and again["id"] != quiz["id"] and again["is_active"]
    for body in ({"kind": "quiz", "index": 5}, {"kind": "lesson", "index": 0}, {"kind": "quiz", "index": "0"}):
        assert client.post(f"/api/syllabi/{syl['id']}/replay", json=body).status_code == 404

    exp = client.get(f"/api/syllabi/{syl['id']}/export")
    assert f'filename="{syl["id"]}.json"' in exp.headers["content-disposition"]
    assert json.loads(exp.text)["quizzes"][0]["source"] == "offline"

    assert ok(client.delete(f"/api/syllabi/{syl['id']}")) == {"deleted": syl["id"]}
    assert not (syl_dir / f"{syl['id']}.json").exists()
    assert client.get(f"/api/syllabi/{syl['id']}").status_code == 404
    assert client.delete(f"/api/syllabi/{syl['id']}", headers={"X-CK": "0"}).status_code == 403


def test_saving_the_same_title_twice_keeps_both(client):
    a, b = save_sample(client), save_sample(client)
    assert a["id"] != b["id"] and b["id"] == f"{a['id']}-2"


def test_saving_needs_units(client):
    r = client.post("/api/syllabi", json={"rows": [{"Semester": "I"}]})
    assert r.status_code == 400 and "no units" in r.json()["error"]
    assert client.post("/api/syllabi", json={"rows": "nope"}).status_code == 400


def test_exported_json_imports_as_a_new_syllabus(client):
    syl = save_sample(client)
    exported = client.get(f"/api/syllabi/{syl['id']}/export").content
    d = ok(client.post("/api/syllabi/read", files={"file": ("backup.json", exported, "application/json")}))
    assert d["imported"]["id"] != syl["id"] and d["imported"]["counts"]["units"] == 18
    assert d["message"].startswith("Imported")
    assert len(ok(client.get("/api/state"))["syllabi"]) == 2
    r = client.post("/api/syllabi/read", files={"file": ("broken.json", b"{not json", "application/json")})
    assert r.status_code == 400


def test_reading_pasted_text_and_uploads(client, sample_text):
    d = ok(client.post("/api/syllabi/read", data={"title": "Mine", "text": sample_text}))["draft"]
    assert d["title"] == "Mine" and d["source"] == "pasted text" and len(d["rows"]) == 18
    d = ok(client.post("/api/syllabi/read", files={"file": ("notes.txt", sample_text.encode(), "text/plain")}))["draft"]
    assert d["source"] == "notes.txt" and len(d["rows"]) == 18
    d = ok(client.post("/api/syllabi/read", data={"text": "just some words"}))["draft"]
    assert d["rows"] == [] and any("No units were found" in n for n in d["notes"])
    r = client.post("/api/syllabi/read", data={"text": "  "})
    assert r.status_code == 400 and "Upload a file or paste" in r.json()["error"]
    r = client.post("/api/syllabi/read", files={"file": ("virus.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


def test_oversized_uploads_are_refused(client, monkeypatch):
    monkeypatch.setattr(server, "MAX_UPLOAD", 10)
    monkeypatch.setattr(server, "MAX_PASTE", 10)
    r = client.post("/api/syllabi/read", files={"file": ("big.txt", b"x" * 100, "text/plain")})
    assert r.status_code == 413


def test_re_reading_with_ai_needs_a_model(client):
    r = client.post("/api/syllabi/structure", json={"text": "Unit 1: Stacks"})
    assert r.status_code == 400 and "needs OpenRouter or Anthropic" in r.json()["error"]


def test_teach_from_syllabus_with_a_scripted_model(client, monkeypatch):
    """The AI path: generate a misconception for a unit, then judge and student replies."""
    import confused_kid.config as config
    from confused_kid.judge import LLMJudge
    from confused_kid.student import LLMStudent
    from test_generate import LESSON

    class RoleBackend:
        provider = "fake"

        def __init__(self):
            self.replies = {
                "generator": [json.dumps(LESSON)],
                "judge": ['{"resolved": false, "confidence": 0.9, "missing_points": ["uses_stack"]}'],
                "student": ["Sam: Okay, but where do the operators wait while you scan?"],
            }
            self.roles = []

        def complete(self, *, role, system, messages, json_schema=None):
            self.roles.append(role)
            return self.replies[role].pop(0)

    syl = save_sample(client)
    backend = RoleBackend()
    monkeypatch.setattr(config, "build_components",
                        lambda settings, name="Milo": (LLMStudent(backend), LLMJudge(backend)))
    ok(client.post("/api/settings", json={"provider": "mock"}))    # rebuild components with the fake model
    assert ok(client.get("/api/state"))["provider"]["ai"] is True
    d = ok(client.post(f"/api/syllabi/{syl['id']}/study", json={"mode": "teach", **first_unit(syl)}))
    assert d["kind"] == "teach" and d["persona"]["name"] == "Sam" and d["origin"] == "syllabus"
    assert d["messages"][0]["text"] == LESSON["opening_line"]
    d = ok(send(client, d["id"], "Operators come out by precedence, so * goes before +."))
    assert backend.roles == ["generator", "judge", "student"]
    assert d["messages"][-1]["text"] == "Okay, but where do the operators wait while you scan?"
    assert ok(client.get(f"/api/syllabi/{syl['id']}"))["saved_lessons"][0]["concept"] == LESSON["concept"]


def test_failed_save_warns_and_keeps_the_syllabus(tmp_path):
    blocked = tmp_path / "not-a-folder"                         # stands in for read-only hosting
    blocked.write_text("x", encoding="utf-8")
    app = create_app({"CK_MOCK_DELAY": "0", "CK_SYLLABUS_DIR": str(blocked)})
    with TestClient(app, headers={"X-CK": "1"}) as client:
        draft = ok(client.post("/api/syllabi/sample", json={}))["draft"]
        saved = ok(client.post("/api/syllabi", json={"title": "T", "rows": draft["rows"]}))
        assert saved["message"].startswith("Added") and "Export" in saved["warning"]
        assert ok(client.get("/api/state"))["syllabi"][0]["unsaved"]
