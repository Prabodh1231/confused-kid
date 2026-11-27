"""Confused Kid: a messenger-style Streamlit app where you teach an AI student that secretly
holds a misconception.

Run:  streamlit run app.py
"""

from __future__ import annotations

import json
import os
import random

import altair as alt
import pandas as pd
import streamlit as st

from confused_kid import chat_ui as ui
from confused_kid.bank import load_bank
from confused_kid.config import (KEY_VARS, PROVIDER_LABELS, PROVIDERS, Settings, build_components,
                                 default_models, resolve_provider)
from confused_kid.engine import GapMap, TeachingSession

st.set_page_config(page_title="Confused Kid", page_icon="🧒", layout="wide", initial_sidebar_state="auto")

SUBJECT_BUTTONS = [("Physics", "⚛️"), ("Biology", "🌱"), ("Math", "➗"), ("Surprise", "🎲")]


# --------------------------------------------------------------------------- setup
@st.cache_resource
def get_bank():
    return load_bank()


def get_env() -> dict[str, str]:
    """Environment variables, overlaid with Streamlit secrets when a secrets file exists."""
    env = dict(os.environ)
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
    ss.setdefault("session", None)        # the open lesson
    ss.setdefault("lessons", [])          # every lesson in this browser session (the chat list)
    ss.setdefault("recent", [])
    ss.setdefault("components", None)
    ss.setdefault("anim_from", None)
    ss.setdefault("celebrated", set())
    ss.setdefault("show_judge", False)
    ss.setdefault("start_error", None)


# --------------------------------------------------------------------------- callbacks
def switch_to_mock() -> None:
    st.session_state.provider = "mock"


def start_lesson(subject: str | None = None, lesson_id: str | None = None) -> None:
    ss = st.session_state
    bank = get_bank()
    _, student, judge, error = ss.components or (None, None, None, "Provider not ready.")
    if student is None:
        ss.start_error = error or "Provider not ready."
        return
    if subject not in bank.subjects:
        subject = None                     # "Surprise me"
    try:
        m = bank.get(lesson_id) if lesson_id else None
    except KeyError:
        m = None
    m = m or bank.pick(subject, random.Random(), exclude=set(ss.recent))
    ss.recent = ([m.id] + ss.recent)[: max(len(bank.misconceptions) - 2, 1)]
    settings: Settings | None = ss.get("_settings")
    sess = TeachingSession(
        m, student, judge, student_name=bank.student_name,
        threshold=settings.threshold if settings else 0.6,
        max_turns=settings.max_turns if settings else 10,
        confirmations_required=settings.confirmations if settings else 2,
    )
    ss.lessons.append(sess)
    ss.session = sess
    ss.anim_from, ss.start_error = None, None


def open_lesson(index: int) -> None:
    ss = st.session_state
    ss.session = ss.lessons[index]
    ss.anim_from = None


def end_lesson() -> None:
    if st.session_state.session is not None:
        st.session_state.session.end()


# --------------------------------------------------------------------------- sidebar (chat list)
def sidebar(env: dict[str, str], bank, tz: str | None) -> tuple[Settings, str | None]:
    ss = st.session_state
    name = bank.student_name
    with st.sidebar:
        st.html(f'<div class="ck"><div class="side-top"><span class="side-title">Chats</span></div>'
                f'<div class="side-sub">Teach {name} and fix what he secretly gets wrong</div>'
                f'<div class="side-label">New chat</div></div>')
        cols = st.columns(2, gap="small")
        for i, (subject, icon) in enumerate(SUBJECT_BUTTONS):
            cols[i % 2].button(subject, icon=icon, key=f"new_{subject}", on_click=start_lesson,
                               kwargs={"subject": subject}, width="stretch")

        st.html('<div class="ck side-label">Your lessons</div>')
        if not ss.lessons:
            st.html(f'<div class="ck side-empty">No chats yet. Pick a subject above to start teaching {name}.</div>')
        for i in reversed(range(len(ss.lessons))):
            lesson = ss.lessons[i]
            with st.container(key=f"lrow_{i}"):
                st.html(ui.chat_row_html(lesson, name, tz, active=lesson is ss.session))
                st.button(f"Open lesson {i + 1}", key=f"lbtn_{i}", on_click=open_lesson, args=(i,))

        st.html('<div class="ck side-label">Settings</div>')
        provider = st.radio("Model provider", PROVIDERS, format_func=PROVIDER_LABELS.get, key="provider")
        api_key = None
        student_model, judge_model = default_models(provider, env)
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
                student_model = st.text_input("Student model", student_model, key=f"sm_{provider}")
                judge_model = st.text_input("Judge model", judge_model, key=f"jm_{provider}")
                if provider == "openrouter":
                    st.caption("Free models end in `:free`. See openrouter.ai/models.")
        with st.expander("Lesson settings"):
            threshold = st.slider("Judge confidence threshold", 0.3, 0.9, 0.6, 0.05,
                                  help="Below this, the student asks a clarifying question instead "
                                       "of trusting the verdict.")
            max_turns = st.slider("Max teaching turns", 4, 20, 10)
            confirmations = st.slider("Judge confirmations to finish", 1, 3, 2,
                                      help="Applies to the next lesson. With 2, the student tests its new "
                                           "understanding with a tricky follow-up after the first confirmation.")
        with st.expander("How it works"):
            st.markdown(
                "- Each message goes to **two separate model calls**. The **judge** decides whether the "
                "hidden misconception is fixed and returns `{resolved, confidence, missing_points}`. "
                "Then the **student** replies in character and probes whatever is still missing.\n"
                "- The **meter only rises when the judge confirms** the misconception is addressed "
                f"with confidence ≥ {threshold:.2f}.\n"
                "- A low-confidence verdict makes the student ask a clarifying question. Off-topic "
                "messages skip the judge. If an API call fails, the student uses a backup reply and "
                "the meter pauses for that turn."
            )

    settings = Settings(provider=provider, api_key=api_key, student_model=student_model.strip(),
                        judge_model=judge_model.strip(), threshold=threshold, max_turns=max_turns,
                        confirmations=confirmations,
                        mock_delay=float(env.get("CK_MOCK_DELAY", "0.8") or 0),
                        student_effort=env.get("ANTHROPIC_STUDENT_EFFORT", "low"),
                        judge_effort=env.get("ANTHROPIC_JUDGE_EFFORT", "medium"))
    return settings, sync_components(settings, bank.student_name)


def sync_components(settings: Settings, name: str) -> str | None:
    """(Re)build the student and judge when provider settings change. Returns an error, if any."""
    ss = st.session_state
    sig = (settings.provider, settings.api_key, settings.student_model, settings.judge_model, settings.mock_delay)
    if ss.components is None or ss.components[0] != sig:
        try:
            student, judge = build_components(settings, name)
            ss.components = (sig, student, judge, None)
        except ValueError as e:
            ss.components = (sig, None, None, str(e))
    _, student, judge, error = ss.components
    sess: TeachingSession | None = ss.session
    if sess is not None and student is not None:
        sess.set_components(student, judge)
        sess.threshold, sess.max_turns = settings.threshold, settings.max_turns
    return error


# --------------------------------------------------------------------------- main pane
def render_header(sess: TeachingSession, name: str):
    """Sticky conversation header. Returns a placeholder for the status line ("typing…")."""
    with st.container(key="chathead"):
        c1, c2, c3 = st.columns([6, 3, 0.7], vertical_alignment="center", gap="small")
        with c1:
            status = st.empty()
            status.html(ui.header_identity_html(sess, name))
        with c2:
            st.html(ui.header_meter_html(sess, st.session_state.anim_from))
        with c3:
            with st.popover(":material/more_vert:", help="Lesson options"):
                st.toggle("Show judge verdicts (spoilers)", key="show_judge")
                st.button("End lesson and see the gap map", key="end", on_click=end_lesson,
                          disabled=not sess.is_active, width="stretch")
        st.html(ui.pin_html(sess, name))
    st.session_state.anim_from = None
    return status


def render_alerts(sess: TeachingSession | None, settings: Settings, comp_error: str | None) -> None:
    ss = st.session_state
    msg = None
    if ss.start_error:
        msg = ss.start_error
    elif comp_error:
        msg = f"{comp_error} Paste a key under Settings in the sidebar, or switch to offline mock mode."
    elif (sess is not None and sess.last_error is not None and sess.last_error.persistent
          and settings.provider != "mock" and sess.is_active):
        msg = f"{sess.last_error.user_message()} The lesson can keep going in offline mock mode."
    if not msg:
        return
    with st.container(key="alertbar"):
        st.warning(msg, icon="⚠️")
        if settings.provider != "mock":
            st.button("Use offline mock mode", on_click=switch_to_mock, key="mock_switch", type="primary")


def timeline_chart(gm: GapMap, threshold: float):
    rows = []
    for t in gm.timeline:
        rows.append({"Turn": t["turn"], "Series": "Meter", "Value": t["meter"], "Outcome": t["outcome"]})
        # Turns with no verdict (off-topic, judge unavailable) sit on the baseline.
        conf = round(t["confidence"] * 100) if t["confidence"] is not None else 0
        rows.append({"Turn": t["turn"], "Series": "Judge confidence", "Value": conf, "Outcome": t["outcome"]})
    if not rows:
        return None
    df = pd.DataFrame(rows)
    x = alt.X("Turn:O", title="Teaching turn", axis=alt.Axis(labelAngle=0))
    y = alt.Y("Value:Q", title="%", scale=alt.Scale(domain=[0, 100]))
    meter = alt.Chart(df[df.Series == "Meter"]).mark_line(interpolate="step-after", strokeWidth=3,
                                                          color="#00a884").encode(x=x, y=y)
    colors = alt.Scale(domain=["Resolved", "Not resolved", "Unsure (clarify)", "Judge unavailable", "Off-topic"],
                       range=["#00a884", "#e5534b", "#e9b949", "#8696a0", "#b7c0c6"])
    conf = alt.Chart(df[df.Series == "Judge confidence"]).mark_circle(size=130, opacity=.95).encode(
        x=x, y=y, color=alt.Color("Outcome:N", scale=colors,
                                  legend=alt.Legend(orient="bottom", title=None, columns=3, labelLimit=220)),
        tooltip=["Turn", "Outcome", alt.Tooltip("Value:Q", title="Confidence %")])
    rule = alt.Chart(pd.DataFrame({"y": [threshold * 100]})).mark_rule(strokeDash=[4, 4], opacity=.5).encode(y="y:Q")
    return (rule + meter + conf).properties(height=220)


def render_gap_map(sess: TeachingSession, name: str) -> None:
    gm = sess.gap_map()
    last = sess.turns[-1].text if sess.turns and sess.turns[-1].role == "student" else None
    with st.container(key="gapcard"):
        st.html(ui.gap_map_html(gm, name, last))
        chart = timeline_chart(gm, sess.threshold)
        if chart is not None:
            st.altair_chart(chart, width="stretch")
        transcript = [t.to_dict() for t in sess.turns]
        with st.container(horizontal=True):
            st.download_button("Gap map (.md)", gm.to_markdown(), file_name=f"gap-map-{sess.misconception.id}.md",
                               mime="text/markdown", icon=":material/download:")
            st.download_button("Session (.json)",
                               json.dumps({"gap_map": gm.to_dict(), "transcript": transcript}, indent=2),
                               file_name=f"session-{sess.misconception.id}.json", mime="application/json",
                               icon=":material/download:")
            st.button("Teach another concept", on_click=start_lesson, type="primary",
                      kwargs={"subject": sess.misconception.subject}, key="again")


def render_home(bank, settings: Settings, comp_error: str | None) -> None:
    st.html(ui.home_html(bank.student_name))
    with st.container(key="homepick"):
        cols = st.columns(4, gap="small")
        for col, (subject, icon) in zip(cols, SUBJECT_BUTTONS):
            col.button(subject, icon=icon, key=f"home_{subject}", on_click=start_lesson,
                       kwargs={"subject": subject}, width="stretch", disabled=comp_error is not None)
    render_alerts(None, settings, comp_error)
    st.html(ui.home_steps_html(len(bank.misconceptions), bank.subjects))
    st.html(f'<div class="ck home-foot" style="margin-top:4px">Model: {ui.esc(settings.label)}</div>')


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
    name = bank.student_name

    # Deep link for demos: ?lesson=<misconception id> starts that lesson directly.
    if ss.session is None and "lesson" in st.query_params and comp_error is None:
        start_lesson(lesson_id=st.query_params["lesson"])

    sess: TeachingSession | None = ss.session
    if sess is None:
        render_home(bank, settings, comp_error)
        return

    status = render_header(sess, name)
    render_alerts(sess, settings, comp_error)
    st.html(ui.conversation_html(sess, name, tz, ss.show_judge))

    if sess.is_active:
        prompt = st.chat_input("Type a message", max_chars=1500, disabled=comp_error is not None)
        if prompt:
            # Show the message right away, with the student typing, while the two model calls run.
            status.html(ui.header_identity_html(sess, name, status="typing"))
            st.html(ui.pending_html(prompt, tz))
            before = sess.meter
            sess.teach(prompt)
            if sess.meter != before:
                ss.anim_from = before
            st.rerun()
    else:
        if sess.end_reason == "understood" and id(sess) not in ss.celebrated:
            st.balloons()
            ss.celebrated.add(id(sess))
        render_gap_map(sess, name)
        st.chat_input("Lesson over. Start a new chat.", disabled=True)


main()
