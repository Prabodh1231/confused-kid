"""Confused Kid: a messenger-style Streamlit app where you teach an AI student that secretly
holds a misconception, built-in or generated from your own syllabus.

Run:  streamlit run app.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from confused_kid import chat_ui as ui
from confused_kid.bank import BankError, load_bank, misconception_to_dict, parse_misconception
from confused_kid.config import (KEY_VARS, PROVIDER_LABELS, PROVIDERS, Settings, build_components,
                                 default_models, env_float, load_settings, project_env, resolve_provider)
from confused_kid.engine import TeachingSession
from confused_kid.generate import GenerationError, generate_lesson, generate_quiz, offline_quiz, structure_syllabus
from confused_kid.ingest import UPLOAD_TYPES, IngestError, extract_text
from confused_kid.llm import LLMError
from confused_kid.personas import CLASSMATE
from confused_kid.quiz import QuizSession, quiz_from_dict, quiz_to_dict
from confused_kid.syllabus import (Syllabus, SyllabusImportError, parse_syllabus_text, store_from_env,
                                   syllabus_from_export, unique_syllabus_id)

st.set_page_config(page_title="Confused Kid", page_icon="🧒", layout="wide", initial_sidebar_state="auto")

SUBJECT_BUTTONS = [("Physics", "⚛️"), ("Biology", "🌱"), ("Math", "➗"), ("Surprise", "🎲")]
SAMPLE_SYLLABUS = Path(__file__).resolve().parent / "data" / "sample_syllabus.txt"
OUTCOME_COLORS = {"Resolved": "#00a884", "Correct": "#00a884", "Not resolved": "#e5534b", "Not yet": "#e5534b",
                  "Unsure (clarify)": "#e9b949", "Judge unavailable": "#8696a0", "Off-topic": "#b7c0c6",
                  "Skipped": "#b7c0c6"}


# --------------------------------------------------------------------------- setup
@st.cache_resource
def get_bank():
    return load_bank()


def get_env() -> dict[str, str]:
    """Environment variables (plus the project's .env file), overlaid with Streamlit secrets."""
    env = project_env()
    try:
        for k, v in st.secrets.items():
            if isinstance(v, (str, int, float)):
                env.setdefault(k, str(v))
    except Exception:  # no secrets.toml
        pass
    return env


def theme_type() -> str:
    try:
        return st.context.theme.type or "light"
    except Exception:
        return "light"


def browser_tz() -> str | None:
    try:
        return st.context.timezone
    except Exception:
        return None


def init_state(env: dict[str, str]) -> None:
    ss = st.session_state
    ss.setdefault("provider", resolve_provider(env.get("LLM_PROVIDER"), env))
    ss.setdefault("session", None)        # the open chat (teach or quiz)
    ss.setdefault("lessons", [])          # every chat in this browser session (the chat list)
    ss.setdefault("view", "chat")         # "chat" or "syllabus"
    ss.setdefault("recent", [])
    ss.setdefault("components", None)
    ss.setdefault("anim_from", None)
    ss.setdefault("celebrated", set())
    ss.setdefault("show_judge", False)
    ss.setdefault("toast", None)          # (text, icon) shown once as a toast, visible wherever the chat is scrolled
    ss.setdefault("syl_draft", None)
    ss.setdefault("syl_msg", None)
    ss.setdefault("unsaved", {})          # syllabus id -> why the store couldn't save it
    if "store" not in ss:
        ss.store = store_from_env(env)
        ss.syllabi = {s.id: s for s in ss.store.load_all()}


def components():
    """(student, judge, backend, error) for the current provider; backend is None in mock mode."""
    _, student, judge, error = st.session_state.components or (None, None, None, "Provider not ready.")
    return student, judge, getattr(student, "backend", None), error


# --------------------------------------------------------------------------- callbacks
def switch_to_mock() -> None:
    st.session_state.provider = "mock"


def go(view: str) -> None:
    st.session_state.view = view


def open_chat(sess) -> None:
    ss = st.session_state
    ss.lessons.append(sess)
    ss.session = sess
    ss.view, ss.anim_from = "chat", None


def start_lesson(subject: str | None = None, lesson_id: str | None = None) -> None:
    ss = st.session_state
    bank = get_bank()
    student, judge, _, error = components()
    if student is None:
        ss.toast = (f"Couldn't start a chat: {error or 'Provider not ready.'} Paste a key under Settings in the "
                    "sidebar, or switch to offline mock mode.", "⚠️")
        return
    if subject not in bank.subjects:
        subject = None                     # "Surprise"
    try:
        m = bank.get(lesson_id) if lesson_id else None
    except KeyError:
        m = None
        ss.toast = (f"There's no lesson called “{lesson_id}”, so here's a random one.", "🎲")
    m = m or bank.pick(subject, random.Random(), exclude=set(ss.recent))
    ss.recent = ([m.id] + ss.recent)[: max(len(bank.misconceptions) - 2, 1)]
    settings: Settings | None = ss.get("_settings")
    open_chat(TeachingSession(
        m, student, judge, student_name=bank.student_name,
        threshold=settings.threshold if settings else 0.6,
        max_turns=settings.max_turns if settings else 10,
        confirmations_required=settings.confirmations if settings else 2,
    ))


def open_lesson(index: int) -> None:
    ss = st.session_state
    ss.session = ss.lessons[index]
    ss.view, ss.anim_from = "chat", None


def end_lesson() -> None:
    if st.session_state.session is not None:
        st.session_state.session.end()


# --------------------------------------------------------------------------- sidebar (chat list)
def sidebar(env: dict[str, str], bank, tz: str | None) -> tuple[Settings, str | None]:
    ss = st.session_state
    with st.sidebar:
        st.html('<div class="ck"><div class="side-top"><span class="side-title">Chats</span></div>'
                '<div class="side-sub">Teach a confused student and fix what they secretly get wrong</div>'
                '<div class="side-label">New chat</div></div>')
        cols = st.columns(2, gap="small")
        for i, (subject, icon) in enumerate(SUBJECT_BUTTONS):
            cols[i % 2].button(subject, icon=icon, key=f"new_{subject}", on_click=start_lesson,
                               kwargs={"subject": subject}, width="stretch")
        st.button("My syllabus", icon="📚", key="nav_syllabus", on_click=go, args=("syllabus",), width="stretch",
                  type="primary" if ss.view == "syllabus" else "secondary")

        st.html('<div class="ck side-label">Your chats</div>')
        if not ss.lessons:
            st.html('<div class="ck side-empty">No chats yet. Pick a subject, or start one from your syllabus.</div>')
        for i in reversed(range(len(ss.lessons))):
            lesson = ss.lessons[i]
            with st.container(key=f"lrow_{i}"):
                st.html(ui.chat_row_html(lesson, tz, active=lesson is ss.session and ss.view == "chat"))
                st.button(f"Open {lesson.title}", key=f"lbtn_{i}", on_click=open_lesson, args=(i,))

        st.html('<div class="ck side-label">Settings</div>')
        provider = st.radio("Model provider", PROVIDERS, format_func=PROVIDER_LABELS.get, key="provider")
        api_key = None
        default_student, default_judge = default_models(provider, env)
        student_model, judge_model = default_student, default_judge
        if provider != "mock":
            var = KEY_VARS[provider]
            api_key = env.get(var)
            if api_key:
                st.caption(f"Using `{var}` from the environment.")
            else:
                api_key = st.text_input(
                    f"{PROVIDER_LABELS[provider]} API key", type="password", key=f"key_{provider}",
                    help=f"Kept in this browser session only. Or set {var} before launching.",
                ) or None
            with st.expander("Models"):
                student_model = (st.text_input("Student model", default_student, key=f"sm_{provider}")
                                 or "").strip() or default_student
                judge_model = (st.text_input("Judge and generator model", default_judge, key=f"jm_{provider}")
                               or "").strip() or default_judge
                if provider == "openrouter":
                    st.caption("Free models end in `:free`. See openrouter.ai/models.")
        defaults = load_settings(env)          # CK_CONFIDENCE_THRESHOLD, CK_MAX_TURNS, CK_CONFIRMATIONS
        with st.expander("Lesson settings"):
            threshold = st.slider("Judge confidence threshold", 0.3, 0.9,
                                  min(max(round(defaults.threshold * 20) / 20, 0.3), 0.9), 0.05,
                                  help="Below this, the student asks a clarifying question instead "
                                       "of trusting the verdict.")
            max_turns = st.slider("Max teaching turns", 4, 20, min(max(defaults.max_turns, 4), 20))
            confirmations = st.slider("Judge confirmations to finish", 1, 3, min(max(defaults.confirmations, 1), 3),
                                      help="Applies to the next lesson. With 2, the student tests its new "
                                           "understanding with a tricky follow-up after the first confirmation.")
        with st.expander("How it works"):
            st.markdown(
                "- Each message goes to **two separate model calls**. The **judge** decides whether the "
                "hidden misconception is fixed (or your quiz answer is right) and returns "
                "`{resolved, confidence, missing_points}`. Then the **student** replies in character.\n"
                "- The **meter only rises when the judge confirms** it, with confidence ≥ "
                f"{threshold:.2f}.\n"
                "- Low confidence makes the student ask you to clarify. Off-topic messages skip the "
                "judge. If an API call fails, the student uses a backup reply and the meter pauses.\n"
                "- **My syllabus**: upload your syllabus, pick a semester, course and unit, then either "
                "teach Sam (an AI-generated misconception) or let Sam quiz you."
            )

    settings = Settings(provider=provider, api_key=api_key, student_model=student_model,
                        judge_model=judge_model, threshold=threshold, max_turns=max_turns,
                        confirmations=confirmations,
                        mock_delay=env_float(env, "CK_MOCK_DELAY", 0.8),
                        vision_model=env.get("OPENROUTER_VISION_MODEL", "") if provider == "openrouter" else "",
                        student_effort=env.get("ANTHROPIC_STUDENT_EFFORT", "low"),
                        judge_effort=env.get("ANTHROPIC_JUDGE_EFFORT", "medium"))
    return settings, sync_components(settings, bank.student_name)


def sync_components(settings: Settings, name: str) -> str | None:
    """(Re)build the student and judge when provider settings change. Returns an error, if any."""
    ss = st.session_state
    sig = (settings.provider, settings.api_key, settings.student_model, settings.judge_model,
           settings.mock_delay, settings.vision_model)
    if ss.components is None or ss.components[0] != sig:
        try:
            student, judge = build_components(settings, name)
            ss.components = (sig, student, judge, None)
        except ValueError as e:
            ss.components = (sig, None, None, str(e))
    _, student, judge, error = ss.components
    sess = ss.session
    if sess is not None and student is not None:
        sess.set_components(student, judge)
        sess.threshold, sess.max_turns = settings.threshold, settings.max_turns
    return error


# --------------------------------------------------------------------------- chat pane
def render_header(sess):
    """Sticky conversation header. Returns a placeholder for the status line ("typing…")."""
    with st.container(key="chathead"):
        c1, c2, c3 = st.columns([6, 3, 0.7], vertical_alignment="center", gap="small")
        with c1:
            status = st.empty()
            status.html(ui.header_identity_html(sess))
        with c2:
            st.html(ui.header_meter_html(sess, st.session_state.anim_from))
        with c3:
            with st.popover(":material/more_vert:", help="Chat options"):
                st.toggle("Show judge verdicts (spoilers)", key="show_judge")
                label = "End quiz and see the gap map" if sess.kind == "quiz" else "End lesson and see the gap map"
                st.button(label, key="end", on_click=end_lesson, disabled=not sess.is_active, width="stretch")
        st.html(ui.pin_html(sess))
    st.session_state.anim_from = None
    return status


def render_alerts(sess, settings: Settings, comp_error: str | None) -> None:
    msg = None
    if comp_error:
        msg = f"{comp_error} Paste a key under Settings in the sidebar, or switch to offline mock mode."
    elif (sess is not None and sess.last_error is not None and sess.last_error.persistent
          and settings.provider != "mock" and sess.is_active):
        msg = f"{sess.last_error.user_message()} The chat can keep going in offline mock mode."
    if not msg:
        return
    with st.container(key="alertbar"):
        st.warning(msg, icon="⚠️")
        if settings.provider != "mock":
            st.button("Use offline mock mode", on_click=switch_to_mock, key="mock_switch", type="primary")


def timeline_chart(timeline: list[dict], threshold: float):
    rows = []
    for t in timeline:
        rows.append({"Turn": t["turn"], "Series": "Meter", "Value": t["meter"],
                     "Outcome": t["outcome"], "Confidence": "—"})
        # Turns with no verdict (off-topic, skipped, judge unavailable) sit on the baseline.
        conf = round(t["confidence"] * 100) if t["confidence"] is not None else 0
        conf_label = f"{conf}%" if t["confidence"] is not None else "—"
        rows.append({"Turn": t["turn"], "Series": "Judge confidence", "Value": conf,
                     "Outcome": t["outcome"], "Confidence": conf_label})
    if not rows:
        return None
    df = pd.DataFrame(rows)
    present = [o for o in OUTCOME_COLORS if o in set(df.Outcome)]
    x = alt.X("Turn:O", title="Turn", axis=alt.Axis(labelAngle=0))
    y = alt.Y("Value:Q", title="%", scale=alt.Scale(domain=[0, 100]))
    meter = alt.Chart(df[df.Series == "Meter"]).mark_line(interpolate="step-after", strokeWidth=3,
                                                          color="#00a884").encode(x=x, y=y)
    colors = alt.Scale(domain=present, range=[OUTCOME_COLORS[o] for o in present])
    conf = alt.Chart(df[df.Series == "Judge confidence"]).mark_circle(size=130, opacity=.95).encode(
        x=x, y=y, color=alt.Color("Outcome:N", scale=colors,
                                  legend=alt.Legend(orient="bottom", title=None, columns=3, labelLimit=220)),
        tooltip=["Turn", "Outcome", alt.Tooltip("Confidence:N", title="Confidence")])
    rule = alt.Chart(pd.DataFrame({"y": [threshold * 100]})).mark_rule(strokeDash=[4, 4], opacity=.5).encode(y="y:Q")
    return (rule + meter + conf).properties(height=220)


def render_gap_map(sess) -> None:
    gm = sess.gap_map()
    name = sess.persona.name
    if sess.kind == "quiz":
        html, slug = ui.quiz_gap_html(gm, name), sess.quiz.id
    else:
        last = sess.turns[-1].text if sess.turns and sess.turns[-1].role == "student" else None
        html, slug = ui.gap_map_html(gm, name, last), sess.misconception.id
    with st.container(key="gapcard"):
        st.html(html)
        chart = timeline_chart(gm.timeline, sess.threshold)
        if chart is not None:
            st.altair_chart(chart, width="stretch")
        transcript = [t.to_dict() for t in sess.turns]
        with st.container(horizontal=True):
            st.download_button("Gap map (.md)", gm.to_markdown(), file_name=f"gap-map-{slug}.md",
                               mime="text/markdown", icon=":material/download:")
            st.download_button("Session (.json)",
                               json.dumps({"gap_map": gm.to_dict(), "transcript": transcript}, indent=2, default=list),
                               file_name=f"session-{slug}.json", mime="application/json",
                               icon=":material/download:")
            if sess.kind == "quiz" or getattr(sess.misconception, "source", "bank") == "syllabus":
                st.button("Back to my syllabus", on_click=go, args=("syllabus",), type="primary", key="again",
                          icon="📚")
            else:
                st.button("Teach another concept", on_click=start_lesson, type="primary",
                          kwargs={"subject": sess.misconception.subject}, key="again")


def render_chat(sess, settings: Settings, comp_error: str | None, tz: str | None) -> None:
    ss = st.session_state
    status = render_header(sess)
    render_alerts(sess, settings, comp_error)
    st.html(ui.conversation_html(sess, tz, ss.show_judge))
    if sess.is_active:
        placeholder = "Type your answer (or “skip”)" if sess.kind == "quiz" else "Type a message"
        prompt = st.chat_input(placeholder, max_chars=1500, disabled=comp_error is not None)
        if prompt:
            # Show the message right away, with the student typing, while the model calls run.
            status.html(ui.header_identity_html(sess, status="typing"))
            st.html(ui.pending_html(prompt, tz))
            before = sess.meter
            sess.teach(prompt)
            if sess.meter != before:
                ss.anim_from = before
            st.rerun()
    else:
        celebrate = sess.end_reason == "understood" or (sess.kind == "quiz" and sess.correct == len(sess.quiz.questions))
        if celebrate and id(sess) not in ss.celebrated:
            st.balloons()
            ss.celebrated.add(id(sess))
        render_gap_map(sess)
        st.chat_input("Finished. Start a new chat.", disabled=True)


def render_home(bank, settings: Settings, comp_error: str | None) -> None:
    st.html(ui.home_html(bank.student_name))
    with st.container(key="homepick"):
        cols = st.columns(4, gap="small")
        for col, (subject, icon) in zip(cols, SUBJECT_BUTTONS):
            col.button(subject, icon=icon, key=f"home_{subject}", on_click=start_lesson,
                       kwargs={"subject": subject}, width="stretch", disabled=comp_error is not None)
        st.button("Use my own syllabus: teach Sam, or get quizzed on a unit", icon="📚", key="home_syllabus",
                  on_click=go, args=("syllabus",), width="stretch")
    render_alerts(None, settings, comp_error)
    st.html(ui.home_steps_html(len(bank.misconceptions), bank.subjects))
    st.html(f'<div class="ck home-foot" style="margin-top:4px">Model: {ui.esc(settings.label)}</div>')


# --------------------------------------------------------------------------- syllabus page
def _os_reason(e: OSError) -> str:
    return e.strerror or type(e).__name__


def _save_syllabus(syl: Syllabus) -> bool:
    """Keep the syllabus in this session and save it with the store. False, with a warning, if saving failed."""
    ss = st.session_state
    ss.syllabi[syl.id] = syl
    try:
        ss.store.save(syl)
    except OSError as e:
        ss.unsaved[syl.id] = _os_reason(e)
        ss.toast = (f"Couldn't save “{syl.title}” on this server ({ss.unsaved[syl.id]}). Use Export on the "
                    "My syllabus page to keep a copy.", "⚠️")
        return False
    ss.unsaved.pop(syl.id, None)
    return True


def _taken_ids() -> set[str]:
    """Ids a new syllabus must not reuse: this session's, plus files other visitors saved on disk."""
    ss = st.session_state
    return set(ss.syllabi) | ss.store.ids()


def _read_syllabus(title: str, upload, pasted: str, backend) -> None:
    """Read an upload or pasted text into a draft for review. Results go to session state."""
    ss = st.session_state
    notes: list[str] = []
    if upload is not None and upload.name.lower().endswith(".json"):
        try:
            syl, dropped = syllabus_from_export(upload.getvalue(), _taken_ids())
        except SyllabusImportError as e:
            ss.syl_msg = ("error", str(e))
            return
        _save_syllabus(syl)
        n_l, n_q = len(syl.lessons), len(syl.quizzes)
        skipped = f" {dropped} saved item(s) couldn't be read and were skipped." if dropped else ""
        ss.syl_msg = ("ok", f"Imported “{syl.title}” with {n_l} saved lesson(s) and {n_q} quiz(zes).{skipped}")
        return
    if upload is not None:
        try:
            ex = extract_text(upload.name, upload.getvalue(), backend)
        except IngestError as e:
            ss.syl_msg = ("error", str(e))
            return
        except LLMError as e:
            ss.syl_msg = ("error", f"Couldn't read the image: {e.user_message()}")
            return
        text, source, notes = ex.text, upload.name, ex.notes
    elif pasted.strip():
        text, source = pasted, "pasted text"
    else:
        ss.syl_msg = ("error", "Upload a file or paste your syllabus text first.")
        return
    syl = parse_syllabus_text(text, title=title.strip(), source=source)
    method = "Read offline"
    if not syl.semesters and backend is not None:
        try:
            syl, more = structure_syllabus(backend, text, title=title.strip(), source=source)
            notes += more
            method = "Read with AI"
        except (LLMError, GenerationError) as e:
            msg = e.user_message() if isinstance(e, LLMError) else str(e)
            notes.append(f"The AI couldn't structure it either: {msg}")
    if not syl.semesters:
        notes.append("No units were found automatically. Add rows in the table below, or try “Re-read with AI”.")
    ss.syl_draft = {"title": title.strip() or syl.title, "source": source, "text": text, "rows": syl.to_rows(),
                    "notes": notes, "method": method}
    ss.syl_msg = None


def render_syllabus_add(backend) -> None:
    ss = st.session_state
    st.html('<div class="ck syl-step">Add a syllabus</div>')
    st.caption("PDF, Word or text files are read offline. Photos and scanned PDFs need an AI model "
               "(OpenRouter or Anthropic). A .json export from this app re-imports a saved syllabus.")
    upload = st.file_uploader("Syllabus file", type=[*UPLOAD_TYPES, "json"], key="syl_file")
    pasted = st.text_area("…or paste the syllabus text", key="syl_paste", height=120,
                          placeholder="SEMESTER III\nCourse Code: CS301  Course Title: Data Structures\nUNIT I: …")
    title = st.text_input("Name (optional)", key="syl_title", placeholder="e.g. B.Tech CSE, 2nd year")
    c1, c2 = st.columns(2)
    if c1.button("Read syllabus", type="primary", key="syl_read", width="stretch"):
        with st.spinner("Reading your syllabus…"):
            _read_syllabus(title, upload, pasted, backend)
        st.rerun()
    if c2.button("Try the sample syllabus", key="syl_sample", width="stretch"):
        _read_syllabus(title or "Sample: B.Tech CSE", None, SAMPLE_SYLLABUS.read_text(encoding="utf-8"), backend)
        ss.syl_draft["source"] = "sample syllabus"
        st.rerun()


def render_syllabus_review(backend) -> None:
    ss = st.session_state
    d = ss.syl_draft
    st.html('<div class="ck syl-step">Review what was found</div>')
    n_units = len(d["rows"])
    st.caption(f"{d['method']} from {d['source']}: {n_units} unit{'s' * (n_units != 1)}. Fix anything that looks "
               "wrong. Topics are separated by semicolons. Add or delete rows as needed.")
    for note in d["notes"]:
        st.info(note)
    rows = d["rows"] or [{"Semester": "Semester I", "Course code": "", "Course": "", "Unit": "Unit I",
                          "Unit title": "", "Topics": ""}]
    edited = st.data_editor(pd.DataFrame(rows), num_rows="dynamic", width="stretch", key="syl_editor",
                            column_config={"Topics": st.column_config.TextColumn(width="large")})
    title = st.text_input("Syllabus name", d["title"], key="syl_draft_title")
    c1, c2, c3 = st.columns(3)
    if c1.button("Save syllabus", type="primary", key="syl_save", width="stretch"):
        syl = Syllabus.from_rows(edited.fillna("").to_dict("records"), title=title or "My syllabus", source=d["source"])
        if not syl.semesters:
            st.error("There are no units to save yet. Fill in at least a course and a unit.")
        else:
            syl.id = unique_syllabus_id(syl.title, _taken_ids())
            verb = "Saved" if _save_syllabus(syl) else "Added"     # if saving failed, a warning says so
            ss.syl_draft, ss.syl_msg = None, ("ok", f"{verb} “{syl.title}”. Pick a unit below to start.")
            ss.syl_pick = syl.id
            st.rerun()
    if c2.button("Re-read with AI", key="syl_ai", width="stretch", disabled=backend is None,
                 help=None if backend else "Needs OpenRouter or Anthropic (see Settings)."):
        with st.spinner("Asking the AI to structure your syllabus…"):
            try:
                syl, notes = structure_syllabus(backend, d["text"], title=title, source=d["source"])
                d.update(rows=syl.to_rows(), notes=notes, method="Read with AI")
                st.session_state.pop("syl_editor", None)
            except (LLMError, GenerationError) as e:
                d["notes"] = [e.user_message() if isinstance(e, LLMError) else str(e)]
        st.rerun()
    if c3.button("Discard", key="syl_discard", width="stretch"):
        ss.syl_draft = None
        st.rerun()
    with st.expander("Text that was read"):
        st.text(d["text"][:20000] + ("\n…" if len(d["text"]) > 20000 else ""))


def _unit_lessons(syl: Syllabus, context: str) -> list[dict]:
    return [m for m in syl.lessons if m.get("context") == context]


def _unit_quizzes(syl: Syllabus, context: str) -> list[dict]:
    return [q for q in syl.quizzes if q.get("context") == context]


def render_syllabus_start(backend, settings: Settings) -> None:
    ss = st.session_state
    student, judge, _, comp_error = components()
    ids = list(ss.syllabi)
    if ss.get("syl_pick") not in ids:
        ss.syl_pick = ids[-1]
    st.html('<div class="ck syl-step">Start a chat from your syllabus</div>')
    if len(ids) > 1:
        st.selectbox("Syllabus", ids, format_func=lambda i: ss.syllabi[i].title, key="syl_pick")
    syl = ss.syllabi[ss.syl_pick]
    st.html(ui.syllabus_summary_html(syl))
    c1, c2 = st.columns(2)
    sem = c1.selectbox("Semester", [s.label for s in syl.semesters], key=f"pick_sem_{syl.id}")
    course_names = [c.display for c in syl.semester(sem).courses]
    course_name = c2.selectbox("Course", course_names, key=f"pick_course_{syl.id}_{sem}")
    course = syl.course(sem, course_name)
    c3, c4 = st.columns(2)
    unit_name = c3.selectbox("Unit", [u.name for u in course.units], key=f"pick_unit_{syl.id}_{sem}_{course_name}")
    unit = syl.unit(sem, course_name, unit_name)
    topic = c4.selectbox("Topic", ["Any topic in this unit", *unit.topics],
                         key=f"pick_topic_{syl.id}_{sem}_{course_name}_{unit_name}")
    topic = None if topic.startswith("Any topic") else topic
    mode = st.segmented_control("Mode", ["Teach Sam", "Quiz me"], default="Teach Sam", key="pick_mode",
                                help="Teach: Sam gets a hidden misconception about the unit. "
                                     "Quiz: Sam asks you exam-style questions and the judge grades them.")
    mode = mode or "Teach Sam"
    n_questions = 5
    if mode == "Quiz me":
        n_questions = st.slider("Questions", 3, 8, 5, key="pick_n")
    ai = backend is not None
    if mode == "Teach Sam" and not ai:
        st.info("Teach mode needs an AI model to invent a realistic misconception for your unit. Choose "
                "OpenRouter (free models) or Anthropic under Settings in the sidebar. You can still replay saved lessons.")
    if mode == "Quiz me" and not ai:
        st.caption("Offline mode: you'll get basic template questions checked by keywords. Choose an AI model "
                   "under Settings for real exam-style questions and grading.")
    context = f"{sem} · {course.display} · {unit.name}"
    start = st.button("Start teaching Sam" if mode == "Teach Sam" else "Start the quiz", type="primary",
                      key="syl_start", width="stretch",
                      disabled=student is None or (mode == "Teach Sam" and not ai))
    if comp_error:
        st.warning(f"{comp_error} Paste a key under Settings, or switch to offline mock mode.")
    if start:
        with st.spinner(f"Sam is reading {unit.name}…"):
            try:
                if mode == "Teach Sam":
                    avoid = [m["misconception"] for m in _unit_lessons(syl, context)]
                    m = generate_lesson(backend, syl, sem, course, unit, topic, avoid)
                    syl.lessons.append(misconception_to_dict(m))
                    _save_syllabus(syl)
                    open_chat(TeachingSession(m, student, judge, student_name=CLASSMATE.name,
                                              threshold=settings.threshold, max_turns=settings.max_turns,
                                              confirmations_required=settings.confirmations))
                else:
                    quiz = (generate_quiz(backend, syl, sem, course, unit, n_questions, topic) if ai
                            else offline_quiz(sem, course, unit, n_questions))
                    syl.quizzes.append(quiz_to_dict(quiz))
                    _save_syllabus(syl)
                    open_chat(QuizSession(quiz, student, judge, threshold=settings.threshold))
                st.rerun()
            except LLMError as e:
                st.error(f"Couldn't generate it: {e.user_message()}")
            except GenerationError as e:
                st.error(f"Couldn't generate it: {e} Try again, or pick a specific topic.")

    saved_l, saved_q = _unit_lessons(syl, context), _unit_quizzes(syl, context)
    if saved_l or saved_q:
        with st.expander(f"Saved for this unit: {len(saved_l)} lesson(s), {len(saved_q)} quiz(zes). Replays work offline"):
            for i, raw in enumerate(saved_l):
                concept = raw.get("concept", f"Lesson {i + 1}")
                if st.button(f"🧑‍🏫 Teach again: {concept}", key=f"replay_l_{i}"):
                    try:
                        m = parse_misconception(raw)
                    except (BankError, KeyError, ValueError, TypeError) as e:
                        st.error(f"Couldn't load saved lesson ({e}).")
                    else:
                        open_chat(TeachingSession(m, student, judge, student_name=CLASSMATE.name,
                                                  threshold=settings.threshold, max_turns=settings.max_turns,
                                                  confirmations_required=settings.confirmations))
                        st.rerun()
            for i, raw in enumerate(saved_q):
                label = "AI" if raw.get("source") == "ai" else "offline"
                n_q = len(raw.get("questions", []))
                if st.button(f"📝 Retake quiz ({n_q} {label} questions)", key=f"replay_q_{i}"):
                    try:
                        # QuizSession rejects a quiz with no questions (ValueError), so build it here too.
                        q_sess = QuizSession(quiz_from_dict(raw), student, judge, threshold=settings.threshold)
                    except (KeyError, ValueError, TypeError) as e:
                        st.error(f"Couldn't load saved quiz ({e}).")
                    else:
                        open_chat(q_sess)
                        st.rerun()


def render_syllabus_manage() -> None:
    ss = st.session_state
    st.html('<div class="ck syl-step">Saved syllabi</div>')
    for sid, syl in list(ss.syllabi.items()):
        c1, c2, c3 = st.columns([6, 2, 2], vertical_alignment="center")
        with c1:
            st.html(ui.syllabus_summary_html(syl))
        c2.download_button("Export", json.dumps(syl.to_dict(), indent=2, ensure_ascii=False),
                           file_name=f"{sid}.json", mime="application/json", key=f"syl_export_{sid}",
                           icon=":material/download:", width="stretch")
        if c3.button("Delete", key=f"syl_del_{sid}", icon=":material/delete:", width="stretch"):
            try:
                ss.store.delete(sid)
            except OSError as e:
                ss.syl_msg = ("error", f"Couldn't delete “{syl.title}” from this server ({_os_reason(e)}), "
                                       "so it's still here.")
            else:
                ss.syllabi.pop(sid, None)
                ss.unsaved.pop(sid, None)
            st.rerun()


def render_syllabus_page(settings: Settings) -> None:
    ss = st.session_state
    _, _, backend, _ = components()
    with st.container(key="sylpage"):
        st.html('<div class="ck"><div class="syl-title">📚 My syllabus</div><div class="syl-sub">Upload your '
                'syllabus, pick a semester, course and unit, then choose: <b>Teach Sam</b> (Sam, a confused '
                'classmate, gets an AI-generated misconception about the unit for you to fix) or <b>Quiz me</b> '
                '(Sam asks you exam-style questions and the judge grades each answer).</div></div>')
        unsaved = [(ss.syllabi[i].title, why) for i, why in ss.unsaved.items() if i in ss.syllabi]
        if unsaved:
            names = ", ".join(f"“{title}”" for title, _ in unsaved)
            st.warning(f"Couldn't save {names} on this server ({unsaved[-1][1]}). This browser tab has the only "
                       "copy, so use Export below before you close it.", icon="⚠️")
        if ss.syl_msg:
            kind, text = ss.syl_msg
            (st.success if kind == "ok" else st.error)(text)
        if ss.syllabi and not ss.syl_draft:
            render_syllabus_start(backend, settings)
            st.divider()
        if ss.syl_draft:
            render_syllabus_review(backend)
        else:
            with st.expander("Add a syllabus", expanded=not ss.syllabi):
                render_syllabus_add(backend)
        if ss.syllabi and not ss.syl_draft:
            render_syllabus_manage()
        if ss.store.persistent:
            st.caption("Syllabi and generated lessons are saved on this server, so anyone using it can see them. "
                       "Nothing is sent anywhere except to the model provider you choose.")
        else:
            st.caption("Syllabi and generated lessons stay in this browser tab only and are gone when you close it, "
                       "so use Export to keep a copy. Nothing is sent anywhere except to the model provider you choose.")


# --------------------------------------------------------------------------- main
def main() -> None:
    env = get_env()
    init_state(env)
    bank = get_bank()
    tz = browser_tz()
    st.html(ui.global_css(ui.DARK if theme_type() == "dark" else ui.LIGHT))
    settings, comp_error = sidebar(env, bank, tz)
    st.session_state._settings = settings
    ss = st.session_state

    # Deep link for demos: ?lesson=<misconception id> starts that lesson directly.
    if ss.session is None and "lesson" in st.query_params and comp_error is None:
        start_lesson(lesson_id=st.query_params["lesson"])

    if ss.toast:
        text, icon = ss.toast
        st.toast(text, icon=icon)
        ss.toast = None

    if ss.view == "syllabus":
        render_syllabus_page(settings)
    elif ss.session is None:
        render_home(bank, settings, comp_error)
    else:
        render_chat(ss.session, settings, comp_error, tz)


main()
