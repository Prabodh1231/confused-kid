"""Web server: a JSON API around the engine, plus the static frontend in ``frontend/public``.

Each browser gets a workspace (its chats, typed API keys, settings and syllabi), found by a
session cookie and kept in memory, like a Streamlit session. Model calls run in a thread pool,
so one slow call doesn't block other visitors.

Run it with ``python web.py``.
"""

from __future__ import annotations

import json
import random
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders, UploadFile
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import config
from .bank import BankError, Bank, load_bank, misconception_to_dict, parse_misconception
from .config import KEY_VARS, PROVIDER_LABELS, PROVIDERS, Settings, default_models, env_float, load_settings
from .engine import SessionOver, TeachingSession
from .generate import GenerationError, generate_lesson, generate_quiz, offline_quiz, structure_syllabus
from .ingest import UPLOAD_TYPES, IngestError, extract_text
from .llm import LLMError
from .personas import CLASSMATE
from .quiz import QuizSession, quiz_from_dict, quiz_to_dict
from .serialize import (chat_detail, chat_summary, gap_map_dict, gaps_overview, syllabus_detail, syllabus_summary,
                        unit_context)
from .syllabus import (Syllabus, SyllabusImportError, parse_syllabus_text, slugify, store_from_env,
                       syllabus_from_export, unique_syllabus_id)

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ROOT / "frontend" / "public"
SAMPLE_SYLLABUS = ROOT / "data" / "sample_syllabus.txt"

COOKIE = "ck_session"
MAX_MESSAGE = 1500
MAX_UPLOAD = 25 * 1024 * 1024
MAX_PASTE = 2 * 1024 * 1024
MAX_ROWS = 2000
WORKSPACE_IDLE = 12 * 3600          # forget a browser's workspace after this long without a request
MAX_WORKSPACES = 500


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _clamp(value, lo, hi, default, cast=float):
    try:
        return min(max(cast(value), lo), hi)
    except (TypeError, ValueError):
        return default


def _os_reason(e: OSError) -> str:
    return e.strerror or type(e).__name__


# =========================================================================== workspace
@dataclass
class Chat:
    session: object
    lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass
class Workspace:
    """Everything one browser has: settings, typed keys, chats and syllabi."""

    env: dict[str, str]
    store: object
    provider: str
    threshold: float
    max_turns: int
    confirmations: int
    keys: dict[str, str] = field(default_factory=dict)              # typed API keys (memory only)
    models: dict[str, tuple[str, str]] = field(default_factory=dict)  # per-provider model overrides
    chats: dict[str, Chat] = field(default_factory=dict)
    recent: list[str] = field(default_factory=list)
    syllabi: dict[str, Syllabus] = field(default_factory=dict)
    unsaved: dict[str, str] = field(default_factory=dict)            # syllabus id -> why saving failed
    seen: float = field(default_factory=time.time)
    lock: threading.RLock = field(default_factory=threading.RLock)
    _components: tuple | None = None

    @classmethod
    def create(cls, env: dict[str, str]) -> "Workspace":
        d = load_settings(env)
        store = store_from_env(env)
        ws = cls(env=env, store=store, provider=d.provider,
                 threshold=_clamp(round(d.threshold * 20) / 20, 0.3, 0.9, 0.6),
                 max_turns=_clamp(d.max_turns, 4, 20, 10, int), confirmations=_clamp(d.confirmations, 1, 3, 2, int))
        ws.syllabi = {s.id: s for s in store.load_all()}
        return ws

    # ------------------------------------------------------------------ settings and models
    def api_key(self, provider: str) -> str | None:
        var = KEY_VARS.get(provider)
        return (self.env.get(var) or self.keys.get(provider)) if var else None

    def model_names(self, provider: str) -> tuple[str, str]:
        return self.models.get(provider) or default_models(provider, self.env)

    def settings(self) -> Settings:
        p = self.provider
        student_model, judge_model = self.model_names(p)
        return Settings(provider=p, api_key=self.api_key(p), student_model=student_model, judge_model=judge_model,
                        threshold=self.threshold, max_turns=self.max_turns, confirmations=self.confirmations,
                        mock_delay=env_float(self.env, "CK_MOCK_DELAY", 0.8),
                        vision_model=self.env.get("OPENROUTER_VISION_MODEL", "") if p == "openrouter" else "",
                        student_effort=self.env.get("ANTHROPIC_STUDENT_EFFORT", "low"),
                        judge_effort=self.env.get("ANTHROPIC_JUDGE_EFFORT", "medium"))

    def components(self, student_name: str = "Milo"):
        """(student, judge, backend, error) for the current provider; backend is None in mock mode."""
        s = self.settings()
        sig = (s.provider, s.api_key, s.student_model, s.judge_model, s.mock_delay, s.vision_model)
        if self._components is None or self._components[0] != sig:
            try:
                student, judge = config.build_components(s, student_name)
                self._components = (sig, student, judge, None)
            except ValueError as e:
                self._components = (sig, None, None, str(e))
        _, student, judge, error = self._components
        return student, judge, getattr(student, "backend", None), error

    def apply_to_chats(self, student_name: str) -> None:
        """Give every open chat the current models and lesson settings (as the Streamlit sidebar did)."""
        student, judge, _, _ = self.components(student_name)
        for chat in self.chats.values():
            sess = chat.session
            if not sess.is_active:
                continue
            if student is not None:
                sess.set_components(student, judge)
            sess.threshold, sess.max_turns = self.threshold, self.max_turns

    # ------------------------------------------------------------------ chats
    def add_chat(self, sess) -> str:
        chat_id = secrets.token_hex(4)
        while chat_id in self.chats:
            chat_id = secrets.token_hex(4)
        self.chats[chat_id] = Chat(sess)
        return chat_id

    def chat(self, chat_id: str) -> Chat:
        chat = self.chats.get(chat_id)
        if chat is None:
            raise ApiError(404, "That chat isn't here anymore. Chats last until the server restarts.")
        return chat

    def summaries(self) -> list[dict]:
        out = [chat_summary(i, c.session) for i, c in self.chats.items()]
        return sorted(out, key=lambda c: c["last_at"], reverse=True)

    # ------------------------------------------------------------------ syllabi
    def syllabus(self, syl_id: str) -> Syllabus:
        syl = self.syllabi.get(syl_id)
        if syl is None:
            raise ApiError(404, "That syllabus isn't here anymore.")
        return syl

    def taken_ids(self) -> set[str]:
        return set(self.syllabi) | self.store.ids()

    def save_syllabus(self, syl: Syllabus) -> str | None:
        """Keep it in this workspace and save it with the store. Returns why saving failed, if it did."""
        self.syllabi[syl.id] = syl
        try:
            self.store.save(syl)
        except OSError as e:
            self.unsaved[syl.id] = _os_reason(e)
            return self.unsaved[syl.id]
        self.unsaved.pop(syl.id, None)
        return None


def _unsaved_warning(syl: Syllabus, why: str) -> str:
    return (f"Couldn't save “{syl.title}” on this server ({why}). This browser session has the only copy, "
            "so use Export to keep it.")


# =========================================================================== app state
class AppState:
    def __init__(self, env: dict[str, str], bank: Bank):
        self.env, self.bank = env, bank
        self.workspaces: dict[str, Workspace] = {}
        self.lock = threading.Lock()

    def resolve(self, request: Request) -> tuple[Workspace, str | None]:
        """The caller's workspace, and a new cookie value if one had to be created."""
        sid = request.cookies.get(COOKIE)
        now = time.time()
        with self.lock:
            ws = self.workspaces.get(sid) if sid else None
            if ws is not None:
                ws.seen = now
                return ws, None
            stale = [k for k, w in self.workspaces.items() if now - w.seen > WORKSPACE_IDLE]
            for k in stale:
                del self.workspaces[k]
            while len(self.workspaces) >= MAX_WORKSPACES:
                del self.workspaces[min(self.workspaces, key=lambda k: self.workspaces[k].seen)]
            sid = secrets.token_urlsafe(24)
            ws = Workspace.create(self.env)
            self.workspaces[sid] = ws
            return ws, sid


# =========================================================================== helpers
async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError) as e:
        raise ApiError(400, "The request body isn't valid JSON.") from e
    if not isinstance(body, dict):
        raise ApiError(400, "The request body must be a JSON object.")
    return body


def _str(body: dict, key: str, default: str = "", limit: int = 500) -> str:
    value = body.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ApiError(400, f"“{key}” must be text.")
    return value[:limit]


def _download(content: str, filename: str, media_type: str) -> Response:
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _llm_message(e: Exception) -> str:
    return e.user_message() if isinstance(e, LLMError) else str(e)


def endpoint(fn: Callable) -> Callable:
    """Wrap a handler: find the workspace, check the CSRF header, turn ApiError into JSON."""

    async def handler(request: Request) -> Response:
        state: AppState = request.app.state.ck
        if request.method not in ("GET", "HEAD") and request.headers.get("x-ck") != "1":
            return JSONResponse({"error": "Missing X-CK header."}, status_code=403)
        ws, new_sid = state.resolve(request)
        try:
            result = await fn(request, ws, state)
        except ApiError as e:
            result = JSONResponse({"error": e.message}, status_code=e.status)
        response = result if isinstance(result, Response) else JSONResponse(result)
        if new_sid:
            response.set_cookie(COOKIE, new_sid, httponly=True, samesite="lax", path="/")
        return response

    return handler


# =========================================================================== state and settings
def _state(ws: Workspace, state: AppState) -> dict:
    bank = state.bank
    s = ws.settings()
    _, _, backend, error = ws.components(bank.student_name)
    options = []
    for p in PROVIDERS:
        var = KEY_VARS.get(p)
        d_student, d_judge = default_models(p, ws.env)
        student_model, judge_model = ws.model_names(p)
        options.append({"id": p, "label": PROVIDER_LABELS[p], "key_var": var,
                        "key_from_env": bool(var and ws.env.get(var)), "has_key": p == "mock" or bool(ws.api_key(p)),
                        "student_model": student_model, "judge_model": judge_model,
                        "default_student_model": d_student, "default_judge_model": d_judge})
    return {
        "provider": {"current": s.provider, "label": s.label, "error": error, "ai": backend is not None,
                     "options": options},
        "lesson": {"threshold": ws.threshold, "max_turns": ws.max_turns, "confirmations": ws.confirmations},
        "bank": {"student_name": bank.student_name, "count": len(bank.misconceptions),
                 "subjects": [{"name": sub, "count": len(bank.by_subject(sub))} for sub in bank.subjects]},
        "chats": ws.summaries(),
        "syllabi": [syllabus_summary(syl, ws.unsaved.get(i)) for i, syl in ws.syllabi.items()],
        "storage": {"persistent": bool(ws.store.persistent)},
        "upload": {"types": [*UPLOAD_TYPES, "json"], "max_mb": MAX_UPLOAD // (1024 * 1024)},
    }


@endpoint
async def get_state(request, ws, state):
    with ws.lock:
        return _state(ws, state)


@endpoint
async def post_settings(request, ws, state):
    body = await _json_body(request)
    with ws.lock:
        provider = body.get("provider", ws.provider)
        if provider not in PROVIDERS:
            raise ApiError(400, f"Unknown provider “{provider}”.")
        ws.provider = provider
        if provider in KEY_VARS and "api_key" in body:
            key = _str(body, "api_key").strip()
            if key:
                ws.keys[provider] = key
            else:
                ws.keys.pop(provider, None)
        if provider != "mock" and ("student_model" in body or "judge_model" in body):
            d_student, d_judge = default_models(provider, ws.env)
            student = _str(body, "student_model").strip() or d_student
            judge = _str(body, "judge_model").strip() or d_judge
            if (student, judge) == (d_student, d_judge):
                ws.models.pop(provider, None)
            else:
                ws.models[provider] = (student, judge)
        if "threshold" in body:
            ws.threshold = round(_clamp(body["threshold"], 0.3, 0.9, ws.threshold) * 20) / 20
        if "max_turns" in body:
            ws.max_turns = _clamp(body["max_turns"], 4, 20, ws.max_turns, int)
        if "confirmations" in body:
            ws.confirmations = _clamp(body["confirmations"], 1, 3, ws.confirmations, int)
        ws.apply_to_chats(state.bank.student_name)
        return _state(ws, state)


# =========================================================================== chats
def _need_components(ws: Workspace, name: str):
    student, judge, backend, error = ws.components(name)
    if student is None:
        raise ApiError(400, f"{error or 'The model provider isn’t ready.'} Paste a key in Settings, or switch "
                            "to offline mock mode.")
    return student, judge, backend


def _new_teach_session(ws: Workspace, m, student, judge, name: str) -> TeachingSession:
    return TeachingSession(m, student, judge, student_name=name, threshold=ws.threshold,
                           max_turns=ws.max_turns, confirmations_required=ws.confirmations)


def _detail(chat_id: str, sess, ws: Workspace, **extra) -> dict:
    d = chat_detail(chat_id, sess)
    err = sess.last_error
    d["alert"] = (f"{err.user_message()} The chat can keep going in offline mock mode."
                  if err is not None and err.persistent and ws.provider != "mock" and sess.is_active else None)
    d.update(extra)
    return d


@endpoint
async def start_chat(request, ws, state):
    body = await _json_body(request)
    bank = state.bank
    subject = _str(body, "subject") or None
    lesson_id = _str(body, "lesson_id") or None
    with ws.lock:
        student, judge, _ = _need_components(ws, bank.student_name)
        if subject not in bank.subjects:
            subject = None                                  # "Surprise"
        notice, m = None, None
        if lesson_id:
            try:
                m = bank.get(lesson_id)
            except KeyError:
                notice = f"There's no lesson called “{lesson_id}”, so here's a random one."
        m = m or bank.pick(subject, random.Random(), exclude=set(ws.recent))
        ws.recent = ([m.id] + ws.recent)[: max(len(bank.misconceptions) - 2, 1)]
        sess = _new_teach_session(ws, m, student, judge, bank.student_name)
        chat_id = ws.add_chat(sess)
        return _detail(chat_id, sess, ws, notice=notice)


@endpoint
async def list_chats(request, ws, state):
    with ws.lock:
        return {"chats": ws.summaries()}


@endpoint
async def get_chat(request, ws, state):
    chat_id = request.path_params["chat_id"]
    with ws.lock:
        chat = ws.chat(chat_id)
        return _detail(chat_id, chat.session, ws, busy=chat.lock.locked())


def _teach(chat: Chat, text: str) -> int:
    if not chat.lock.acquire(blocking=False):
        raise ApiError(409, "Still working on your last message.")
    try:
        before = chat.session.meter
        chat.session.teach(text)
        return before
    except SessionOver as e:
        raise ApiError(409, str(e)) from e
    except ValueError as e:
        raise ApiError(400, "Type a message first.") from e
    finally:
        chat.lock.release()


@endpoint
async def post_message(request, ws, state):
    body = await _json_body(request)
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, "Type a message first.")
    if len(text) > MAX_MESSAGE:
        raise ApiError(400, f"Messages can be up to {MAX_MESSAGE} characters.")
    chat_id = request.path_params["chat_id"]
    with ws.lock:
        chat = ws.chat(chat_id)
        _need_components(ws, state.bank.student_name)
    before = await run_in_threadpool(_teach, chat, text)
    with ws.lock:
        return _detail(chat_id, chat.session, ws, meter_before=before)


@endpoint
async def end_chat(request, ws, state):
    chat_id = request.path_params["chat_id"]
    with ws.lock:
        chat = ws.chat(chat_id)
        if not chat.lock.acquire(blocking=False):
            raise ApiError(409, "Still working on your last message. End the chat once it's answered.")
        try:
            chat.session.end()
        finally:
            chat.lock.release()
        return _detail(chat_id, chat.session, ws)


def _chat_slug(sess) -> str:
    raw = sess.quiz.id if sess.kind == "quiz" else sess.misconception.id
    return slugify(raw) or "chat"


@endpoint
async def gap_map_markdown(request, ws, state):
    with ws.lock:
        sess = ws.chat(request.path_params["chat_id"]).session
        prefix = "quiz-gap-map" if sess.kind == "quiz" else "gap-map"
        return _download(sess.gap_map().to_markdown(), f"{prefix}-{_chat_slug(sess)}.md", "text/markdown; charset=utf-8")


@endpoint
async def session_json(request, ws, state):
    with ws.lock:
        sess = ws.chat(request.path_params["chat_id"]).session
        data = {"gap_map": gap_map_dict(sess), "transcript": [t.to_dict() for t in sess.turns]}
        return _download(json.dumps(data, indent=2, default=list, ensure_ascii=False),
                         f"session-{_chat_slug(sess)}.json", "application/json")


@endpoint
async def get_gaps(request, ws, state):
    with ws.lock:
        return gaps_overview([(i, c.session) for i, c in ws.chats.items()])


# =========================================================================== syllabi
def _draft(title: str, source: str, text: str, syl: Syllabus, notes: list[str], method: str) -> dict:
    if not syl.semesters:
        notes = [*notes, "No units were found automatically. Add rows in the table, or try “Re-read with AI”."]
    return {"title": title.strip() or syl.title, "source": source, "text": text, "rows": syl.to_rows(),
            "notes": notes, "method": method}


def _read_text(title: str, source: str, text: str, notes: list[str], backend) -> dict:
    """Parse offline; if that finds nothing and an AI model is set, let the model structure it."""
    syl = parse_syllabus_text(text, title=title.strip(), source=source)
    method = "Read offline"
    if not syl.semesters and backend is not None:
        try:
            syl, more = structure_syllabus(backend, text, title=title.strip(), source=source)
            notes = [*notes, *more]
            method = "Read with AI"
        except (LLMError, GenerationError) as e:
            notes = [*notes, f"The AI couldn't structure it either: {_llm_message(e)}"]
    return _draft(title, source, text, syl, notes, method)


@endpoint
async def get_syllabus(request, ws, state):
    syl_id = request.path_params["syl_id"]
    with ws.lock:
        return syllabus_detail(ws.syllabus(syl_id), ws.unsaved.get(syl_id))


@endpoint
async def read_syllabus(request, ws, state):
    """Read an upload or pasted text into a draft for review. A .json export is imported directly."""
    length = request.headers.get("content-length")
    if length is None or not length.isdigit():
        raise ApiError(411, "The upload needs a Content-Length.")
    if int(length) > MAX_UPLOAD + MAX_PASTE:
        raise ApiError(413, f"Files can be up to {MAX_UPLOAD // (1024 * 1024)} MB.")
    try:
        form = await request.form(max_files=1, max_fields=5, max_part_size=MAX_PASTE)
    except Exception as e:      # starlette raises MultiPartException / HTTPException for bad forms
        raise ApiError(400, f"Couldn't read the upload: {e}") from e
    title = str(form.get("title") or "")[:200]
    pasted = str(form.get("text") or "")
    upload = form.get("file")
    with ws.lock:
        _, _, backend, _ = ws.components(state.bank.student_name)

    if isinstance(upload, UploadFile) and upload.filename:
        name = upload.filename
        data = await upload.read()
        await form.close()
        if len(data) > MAX_UPLOAD:
            raise ApiError(413, f"Files can be up to {MAX_UPLOAD // (1024 * 1024)} MB.")
        if name.lower().endswith(".json"):
            with ws.lock:
                try:
                    syl, dropped = syllabus_from_export(data, ws.taken_ids())
                except SyllabusImportError as e:
                    raise ApiError(400, str(e)) from e
                why = ws.save_syllabus(syl)
                skipped = f" {dropped} saved item(s) couldn't be read and were skipped." if dropped else ""
                msg = (f"Imported “{syl.title}” with {len(syl.lessons)} saved lesson(s) and "
                       f"{len(syl.quizzes)} quiz(zes).{skipped}")
                return {"imported": syllabus_summary(syl, why), "message": msg,
                        "warning": _unsaved_warning(syl, why) if why else None}
        try:
            ex = await run_in_threadpool(extract_text, name, data, backend)
        except IngestError as e:
            raise ApiError(400, str(e)) from e
        except LLMError as e:
            raise ApiError(502, f"Couldn't read the image: {e.user_message()}") from e
        return {"draft": await run_in_threadpool(_read_text, title, name, ex.text, list(ex.notes), backend)}
    await form.close()
    if not pasted.strip():
        raise ApiError(400, "Upload a file or paste your syllabus text first.")
    return {"draft": await run_in_threadpool(_read_text, title, "pasted text", pasted, [], backend)}


@endpoint
async def sample_syllabus(request, ws, state):
    body = await _json_body(request)
    title = _str(body, "title", limit=200).strip() or "Sample: B.Tech CSE"
    text = SAMPLE_SYLLABUS.read_text(encoding="utf-8")
    return {"draft": _read_text(title, "sample syllabus", text, [], None)}


@endpoint
async def structure_with_ai(request, ws, state):
    body = await _json_body(request)
    text = _str(body, "text", limit=MAX_PASTE)
    title, source = _str(body, "title", limit=200), _str(body, "source", limit=200)
    if not text.strip():
        raise ApiError(400, "There's no syllabus text to read.")
    with ws.lock:
        _, _, backend, _ = ws.components(state.bank.student_name)
    if backend is None:
        raise ApiError(400, "Re-reading with AI needs OpenRouter or Anthropic. Choose one in Settings.")
    try:
        syl, notes = await run_in_threadpool(structure_syllabus, backend, text, title, source)
    except (LLMError, GenerationError) as e:
        raise ApiError(502, f"The AI couldn't structure it: {_llm_message(e)}") from e
    return {"draft": _draft(title, source, text, syl, notes, "Read with AI")}


ROW_KEYS = ("Semester", "Course code", "Course", "Unit", "Unit title", "Topics")


@endpoint
async def save_syllabus(request, ws, state):
    body = await _json_body(request)
    rows = body.get("rows")
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ApiError(400, f"Send the units as a list of up to {MAX_ROWS} rows.")
    clean = [{k: str(r.get(k) or "")[:2000] for k in ROW_KEYS} for r in rows if isinstance(r, dict)]
    title = _str(body, "title", limit=200).strip() or "My syllabus"
    source = _str(body, "source", limit=200)
    syl = Syllabus.from_rows(clean, title=title, source=source)
    if not syl.semesters:
        raise ApiError(400, "There are no units to save yet. Fill in at least a course and a unit.")
    with ws.lock:
        syl.id = unique_syllabus_id(syl.title, ws.taken_ids())
        why = ws.save_syllabus(syl)
        return {"syllabus": syllabus_detail(syl, why),
                "message": f"{'Added' if why else 'Saved'} “{syl.title}”. Pick a unit to start.",
                "warning": _unsaved_warning(syl, why) if why else None}


@endpoint
async def delete_syllabus(request, ws, state):
    syl_id = request.path_params["syl_id"]
    with ws.lock:
        syl = ws.syllabus(syl_id)
        try:
            ws.store.delete(syl_id)
        except OSError as e:
            raise ApiError(500, f"Couldn't delete “{syl.title}” from this server ({_os_reason(e)}), "
                                "so it's still here.") from e
        ws.syllabi.pop(syl_id, None)
        ws.unsaved.pop(syl_id, None)
        return {"deleted": syl_id}


@endpoint
async def export_syllabus(request, ws, state):
    syl_id = request.path_params["syl_id"]
    with ws.lock:
        syl = ws.syllabus(syl_id)
        return _download(json.dumps(syl.to_dict(), indent=2, ensure_ascii=False), f"{slugify(syl_id) or 'syllabus'}.json",
                         "application/json")


def _pick_unit(syl: Syllabus, body: dict):
    sem, course_name, unit_name = _str(body, "semester"), _str(body, "course"), _str(body, "unit")
    try:
        course = syl.course(sem, course_name)
        unit = syl.unit(sem, course_name, unit_name)
    except StopIteration as e:
        raise ApiError(400, "That unit isn't in this syllabus anymore. Pick it again.") from e
    topic = _str(body, "topic").strip() or None
    if topic is not None and topic not in unit.topics:
        topic = None
    return sem, course, unit, topic


@endpoint
async def study_unit(request, ws, state):
    """Teach Sam a generated misconception about a unit, or start a quiz on it."""
    body = await _json_body(request)
    mode = _str(body, "mode")
    if mode not in ("teach", "quiz"):
        raise ApiError(400, "Pick “teach” or “quiz”.")
    n = _clamp(body.get("questions", 5), 3, 8, 5, int)
    with ws.lock:
        syl = ws.syllabus(request.path_params["syl_id"])
        sem, course, unit, topic = _pick_unit(syl, body)
        student, judge, backend = _need_components(ws, state.bank.student_name)
        context = unit_context(sem, course.display, unit.name)
        avoid = [m["misconception"] for m in syl.lessons if m.get("context") == context and "misconception" in m]
    if mode == "teach" and backend is None:
        raise ApiError(400, "Teach mode needs an AI model to invent a realistic misconception for your unit. "
                            "Choose OpenRouter (free models) or Anthropic in Settings. You can still replay saved lessons.")
    try:
        if mode == "teach":
            m = await run_in_threadpool(generate_lesson, backend, syl, sem, course, unit, topic, avoid)
        elif backend is not None:
            quiz = await run_in_threadpool(generate_quiz, backend, syl, sem, course, unit, n, topic)
        else:
            quiz = offline_quiz(sem, course, unit, n)
    except LLMError as e:
        raise ApiError(502, f"Couldn't generate it: {e.user_message()}") from e
    except GenerationError as e:
        raise ApiError(502, f"Couldn't generate it: {e} Try again, or pick a specific topic.") from e
    with ws.lock:
        if mode == "teach":
            syl.lessons.append(misconception_to_dict(m))
            sess = _new_teach_session(ws, m, student, judge, CLASSMATE.name)
        else:
            syl.quizzes.append(quiz_to_dict(quiz))
            sess = QuizSession(quiz, student, judge, threshold=ws.threshold)
        why = ws.save_syllabus(syl)
        chat_id = ws.add_chat(sess)
        return _detail(chat_id, sess, ws, syllabus_id=syl.id, warning=_unsaved_warning(syl, why) if why else None)


@endpoint
async def replay_saved(request, ws, state):
    """Replay a saved lesson or quiz. Works offline: nothing is generated."""
    body = await _json_body(request)
    kind = _str(body, "kind")
    index = body.get("index")
    with ws.lock:
        syl = ws.syllabus(request.path_params["syl_id"])
        student, judge, _ = _need_components(ws, state.bank.student_name)
        items = syl.lessons if kind == "lesson" else syl.quizzes if kind == "quiz" else None
        if items is None or not isinstance(index, int) or not 0 <= index < len(items):
            raise ApiError(404, "That saved item isn't there anymore.")
        raw = items[index]
        try:
            if kind == "lesson":
                sess = _new_teach_session(ws, parse_misconception(raw), student, judge, CLASSMATE.name)
            else:
                # QuizSession rejects a quiz with no questions (ValueError), so build it here too.
                sess = QuizSession(quiz_from_dict(raw), student, judge, threshold=ws.threshold)
        except (BankError, KeyError, ValueError, TypeError) as e:
            raise ApiError(400, f"Couldn't load the saved {kind} ({e}).") from e
        chat_id = ws.add_chat(sess)
        return _detail(chat_id, sess, ws, syllabus_id=syl.id)


async def api_not_found(request):
    return JSONResponse({"error": "Not found."}, status_code=404)


# =========================================================================== app
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class SecurityHeaders:
    """Add security headers everywhere, and make browsers revalidate the frontend files."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_api = scope["path"].startswith("/api/")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "same-origin")
                headers.setdefault("Content-Security-Policy", CSP)
                headers.setdefault("Cache-Control", "no-store" if is_api else "no-cache")
            await send(message)

        await self.app(scope, receive, send_with_headers)


def create_app(env: dict[str, str] | None = None, public_dir: Path = PUBLIC_DIR) -> Starlette:
    env = config.project_env() if env is None else dict(env)
    routes = [
        Route("/api/state", get_state, methods=["GET"]),
        Route("/api/settings", post_settings, methods=["POST"]),
        Route("/api/chats", list_chats, methods=["GET"]),
        Route("/api/chats", start_chat, methods=["POST"]),
        Route("/api/chats/{chat_id}", get_chat, methods=["GET"]),
        Route("/api/chats/{chat_id}/messages", post_message, methods=["POST"]),
        Route("/api/chats/{chat_id}/end", end_chat, methods=["POST"]),
        Route("/api/chats/{chat_id}/gap-map.md", gap_map_markdown, methods=["GET"]),
        Route("/api/chats/{chat_id}/session.json", session_json, methods=["GET"]),
        Route("/api/gaps", get_gaps, methods=["GET"]),
        Route("/api/syllabi/read", read_syllabus, methods=["POST"]),
        Route("/api/syllabi/sample", sample_syllabus, methods=["POST"]),
        Route("/api/syllabi/structure", structure_with_ai, methods=["POST"]),
        Route("/api/syllabi", save_syllabus, methods=["POST"]),
        Route("/api/syllabi/{syl_id}", get_syllabus, methods=["GET"]),
        Route("/api/syllabi/{syl_id}", delete_syllabus, methods=["DELETE"]),
        Route("/api/syllabi/{syl_id}/export", export_syllabus, methods=["GET"]),
        Route("/api/syllabi/{syl_id}/study", study_unit, methods=["POST"]),
        Route("/api/syllabi/{syl_id}/replay", replay_saved, methods=["POST"]),
        Route("/api/{rest:path}", api_not_found, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
    ]
    if public_dir.is_dir():
        routes.append(Mount("/", StaticFiles(directory=public_dir, html=True), name="frontend"))
    app = Starlette(routes=routes)
    app.state.ck = AppState(env, load_bank())
    app.add_middleware(SecurityHeaders)
    return app
