"""Confused Kid: a Streamlit app where you teach an AI student that secretly holds a misconception.

Run:  streamlit run app.py
"""

from __future__ import annotations

import json
import os
import random

import altair as alt
import pandas as pd
import streamlit as st

from confused_kid.bank import load_bank
from confused_kid.config import (KEY_VARS, PROVIDER_LABELS, PROVIDERS, Settings, build_components,
                                 default_models, resolve_provider)
from confused_kid.engine import GapMap, TeachingSession

st.set_page_config(page_title="Confused Kid", page_icon="🤔", layout="wide")

STUDENT_AVATAR, TEACHER_AVATAR = "🧒", "🧑‍🏫"

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1100px;}
.ck-card {border: 1px solid rgba(128,128,128,.25); border-radius: 14px; padding: 16px 18px;
          background: rgba(128,128,128,.06); height: 100%;}
.ck-eyebrow {font-size: .75rem; letter-spacing: .08em; text-transform: uppercase; opacity: .65;
             margin-bottom: 4px;}
.ck-concept {font-size: 1.35rem; font-weight: 700; line-height: 1.25; margin: 0 0 6px;}
.ck-muted {opacity: .72; font-size: .92rem;}
.ck-chip {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .78rem;
          font-weight: 600; border: 1px solid rgba(128,128,128,.35); margin-right: 6px;}
.ck-meter-top {display: flex; justify-content: space-between; align-items: baseline;}
.ck-meter-val {font-size: 1.6rem; font-weight: 800; font-variant-numeric: tabular-nums;}
.ck-track {height: 14px; border-radius: 999px; background: rgba(128,128,128,.18); overflow: hidden;
           margin: 8px 0 6px;}
.ck-fill {height: 100%; border-radius: 999px; background: linear-gradient(90deg, #f4a261, #2a9d8f);
          animation: ck-grow .9s cubic-bezier(.2,.8,.2,1) both;}
@keyframes ck-grow {from {width: var(--from);} to {width: var(--to);}}
.ck-steps {display: flex; justify-content: space-between; font-size: .78rem; opacity: .55;}
.ck-steps span.on {opacity: 1; font-weight: 700;}
.ck-note {font-size: .85rem; opacity: .8; margin: -4px 0 6px 52px;}
.ck-verdict {font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .78rem;
             opacity: .75; margin: -4px 0 8px 52px;}
.ck-point {border-radius: 12px; padding: 12px 14px; border: 1px solid rgba(128,128,128,.25);
           height: 100%;}
.ck-point.covered {border-color: rgba(42,157,143,.6); background: rgba(42,157,143,.10);}
.ck-point.missing {border-color: rgba(231,111,81,.6); background: rgba(231,111,81,.10);}
.ck-point.unassessed {background: rgba(128,128,128,.06);}
.ck-point b {display: block; margin-bottom: 4px;}
.ck-step-num {display:inline-flex; width: 26px; height: 26px; border-radius: 50%; align-items:center;
              justify-content:center; font-weight:700; background: rgba(42,157,143,.18); margin-bottom: 8px;}
</style>
"""

NOTICES = {
    "off_topic": "↩️ That looked off-topic, so the judge skipped it and {name} steered back. The meter didn't move.",
    "meta": "🛡️ {name} stayed in character. The judge skipped this message.",
    "low_confidence": "🤔 The judge wasn't sure what you meant, so {name} asked a clarifying question. The meter didn't move.",
    "judge_failed": "⚠️ The judge is unavailable ({error}). The meter is paused for this turn.",
    "student_fallback": "⚠️ {name}'s model didn't answer ({error}). Showing a backup reply.",
    "confirmed": "✅ The judge confirmed the misconception is addressed. Meter is now {meter}%.",
}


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


def init_state(env: dict[str, str]) -> None:
    ss = st.session_state
    ss.setdefault("provider", resolve_provider(env.get("LLM_PROVIDER"), env))
    ss.setdefault("session", None)
    ss.setdefault("recent", [])
    ss.setdefault("components", None)
    ss.setdefault("anim_from", None)
    ss.setdefault("celebrated", False)
    ss.setdefault("subject_choice", "Random")


def switch_to_mock() -> None:
    st.session_state.provider = "mock"


def sidebar(env: dict[str, str], bank) -> tuple[Settings, str | None]:
    ss = st.session_state
    with st.sidebar:
        st.markdown("## 🤔 Confused Kid")
        st.caption("Teach a kid who's secretly wrong about something.")
        if ss.session is not None:
            st.markdown(meter_html(ss.session, ss.anim_from, compact=True), unsafe_allow_html=True)
            st.write("")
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
        st.toggle("Show judge verdicts (spoilers)", key="show_judge")

        if ss.session is not None:
            st.divider()
            st.markdown("**New lesson**")
            st.selectbox("Subject", ["Random", *bank.subjects], key="subject_choice",
                         label_visibility="collapsed")
            st.button("Start a new lesson", on_click=start_lesson, width="stretch")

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
                        student_effort=env.get("ANTHROPIC_STUDENT_EFFORT", "low"),
                        judge_effort=env.get("ANTHROPIC_JUDGE_EFFORT", "medium"))
    return settings, sync_components(settings, bank.student_name)


def sync_components(settings: Settings, name: str) -> str | None:
    """(Re)build the student and judge when provider settings change. Returns an error, if any."""
    ss = st.session_state
    sig = (settings.provider, settings.api_key, settings.student_model, settings.judge_model)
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


def start_lesson(lesson_id: str | None = None) -> None:
    ss = st.session_state
    bank = get_bank()
    _, student, judge, error = ss.components or (None, None, None, "not ready")
    if student is None:
        ss.start_error = error or "Provider not ready."
        return
    subject = None if ss.subject_choice == "Random" else ss.subject_choice
    try:
        m = bank.get(lesson_id) if lesson_id else None
    except KeyError:
        m = None
    m = m or bank.pick(subject, random.Random(), exclude=set(ss.recent))
    ss.recent = ([m.id] + ss.recent)[: max(len(bank.misconceptions) - 2, 1)]
    st_settings = ss.get("_settings")
    ss.session = TeachingSession(
        m, student, judge, student_name=bank.student_name,
        threshold=st_settings.threshold if st_settings else 0.6,
        max_turns=st_settings.max_turns if st_settings else 10,
        confirmations_required=st_settings.confirmations if st_settings else 2,
    )
    ss.anim_from, ss.celebrated, ss.start_error = None, False, None


# --------------------------------------------------------------------------- rendering
def meter_html(sess: TeachingSession, anim_from: int | None, compact: bool = False) -> str:
    n = sess.confirmations_required
    labels = ["Confused", *(["Getting it", "Almost"][: n - 1]), "Understands"]
    reached = min(sess.confirmations, n)
    steps = "".join(f'<span class="{"on" if i <= reached else ""}">{lab}</span>' for i, lab in enumerate(labels))
    start = anim_from if anim_from is not None else sess.meter
    title = "Understanding" if compact else "Understanding meter"
    footer = "" if compact else (
        '<div class="ck-muted" style="margin-top:8px">Rises only when the judge confirms the '
        f"misconception is fixed · {sess.confirmations}/{n} confirmations · "
        f"turn {sess.teacher_turns}/{sess.max_turns}</div>")
    return f"""
<div class="ck-card">
  <div class="ck-meter-top"><span class="ck-eyebrow">{title}</span>
    <span class="ck-meter-val">{sess.meter}%</span></div>
  <div class="ck-track"><div class="ck-fill" style="--from:{start}%; --to:{sess.meter}%; width:{sess.meter}%"></div></div>
  <div class="ck-steps">{steps}</div>{footer}
</div>"""


def render_header(sess: TeachingSession, provider_label: str) -> None:
    m = sess.misconception
    c1, c2 = st.columns([3, 2], gap="medium")
    with c1:
        st.markdown(f"""
<div class="ck-card">
  <div class="ck-eyebrow">{m.subject} · lesson</div>
  <div class="ck-concept">{m.teach_prompt}</div>
  <div class="ck-muted">Milo secretly believes something wrong about this. Draw it out with questions,
  then fix it. Model: {provider_label}</div>
</div>""", unsafe_allow_html=True)
    with c2:
        st.markdown(meter_html(sess, st.session_state.anim_from), unsafe_allow_html=True)
    st.session_state.anim_from = None


def render_notices(turn, name: str, show_judge: bool) -> None:
    for ev in turn.events:
        if ev in NOTICES:
            text = NOTICES[ev].format(name=name, error=(turn.error or "unknown error").rstrip("."),
                                      meter=turn.meter_after)
            st.markdown(f'<div class="ck-note">{text}</div>', unsafe_allow_html=True)
    if show_judge and turn.verdict is not None:
        v = turn.verdict
        missing = ", ".join(v.missing_points) or "none"
        extra = f" · notes: {'; '.join(v.notes)}" if v.notes else ""
        st.markdown(f'<div class="ck-verdict">judge → resolved={str(v.resolved).lower()} · '
                    f'confidence={v.confidence:.2f} · missing_points=[{missing}]{extra}</div>',
                    unsafe_allow_html=True)


def render_chat(sess: TeachingSession, name: str, show_judge: bool) -> None:
    for turn in sess.turns:
        if turn.role == "teacher":
            with st.chat_message("user", avatar=TEACHER_AVATAR):
                st.markdown(turn.text)
            render_notices(turn, name, show_judge)
        else:
            with st.chat_message("assistant", avatar=STUDENT_AVATAR):
                st.markdown(turn.text)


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
                                                          color="#2a9d8f").encode(x=x, y=y)
    colors = alt.Scale(domain=["Resolved", "Not resolved", "Unsure (clarify)", "Judge unavailable", "Off-topic"],
                       range=["#2a9d8f", "#e76f51", "#e9c46a", "#8d99ae", "#adb5bd"])
    conf = alt.Chart(df[df.Series == "Judge confidence"]).mark_circle(size=140, opacity=.9).encode(
        x=x, y=y, color=alt.Color("Outcome:N", scale=colors, legend=alt.Legend(orient="bottom", title=None, columns=3, labelLimit=220)),
        tooltip=["Turn", "Outcome", alt.Tooltip("Value:Q", title="Confidence %")])
    rule = alt.Chart(pd.DataFrame({"y": [threshold * 100]})).mark_rule(strokeDash=[4, 4], opacity=.5).encode(y="y:Q")
    return (rule + meter + conf).properties(height=240)


def render_gap_map(sess: TeachingSession, name: str) -> None:
    gm = sess.gap_map()
    st.divider()
    st.subheader("🗺️ Gap map")
    if gm.end_reason == "understood":
        last = sess.turns[-1].text if sess.turns and sess.turns[-1].role == "student" else ""
        st.success(f"**{gm.headline}** {name} understands it now.\n\n> {STUDENT_AVATAR} {last}")
    else:
        reason = {"max_turns": "Out of turns.", "ended_by_user": "Lesson ended."}.get(gm.end_reason, "")
        st.warning(f"**{reason} {gm.headline}**")

    st.markdown(f"**{name}'s hidden misconception:** *{gm.misconception}*")
    cols = st.columns(len(gm.points))
    label = {"covered": "✅ Landed", "missing": "❌ Gap", "unassessed": "⬜ Not reached"}
    for col, p in zip(cols, gm.points):
        when = f"Landed on turn {p['first_covered_turn']}." if p["status"] == "covered" and p["first_covered_turn"] else \
            f"{name} would still ask: “{p['student_question']}”"
        with col:
            st.markdown(f'<div class="ck-point {p["status"]}"><span class="ck-chip">{label[p["status"]]}</span>'
                        f'<b>{p["id"].replace("_", " ").capitalize()}</b>'
                        f'<div class="ck-muted">{p["text"]}</div>'
                        f'<div class="ck-muted" style="margin-top:6px"><i>{when}</i></div></div>',
                        unsafe_allow_html=True)

    st.write("")
    c1, c2 = st.columns([3, 2], gap="medium")
    with c1:
        chart = timeline_chart(gm, sess.threshold)
        if chart is not None:
            st.markdown("**Turn by turn**: judge confidence (dots) and the meter (line)")
            st.altair_chart(chart, width="stretch")
        else:
            st.info("No teaching turns yet.")
    with c2:
        s = gm.stats
        m1, m2 = st.columns(2)
        m1.metric("Teaching turns", gm.teacher_turns)
        m2.metric("Key ideas landed", f"{gm.covered}/{len(gm.points)}")
        m1.metric("Clarifications", s["clarifications"])
        m2.metric("Off-topic / fallbacks", s["off_topic"] + s["meta"] + s["judge_failures"] + s["student_fallbacks"])
    with st.expander("The correct idea"):
        st.write(gm.correct_idea)

    transcript = [t.to_dict() for t in sess.turns]
    d1, d2, d3 = st.columns([1, 1, 2])
    d1.download_button("Download gap map (.md)", gm.to_markdown(), file_name=f"gap-map-{sess.misconception.id}.md",
                       mime="text/markdown", width="stretch")
    d2.download_button("Download session (.json)",
                       json.dumps({"gap_map": gm.to_dict(), "transcript": transcript}, indent=2),
                       file_name=f"session-{sess.misconception.id}.json", mime="application/json",
                       width="stretch")
    d3.button("Teach another concept", on_click=start_lesson, type="primary", width="stretch")


def render_home(bank, settings: Settings, error: str | None) -> None:
    st.title("🤔 Confused Kid")
    st.markdown("##### Teach an AI kid who's secretly wrong about something. Find the misconception, "
                "fix it, and watch the understanding meter rise, but only when an independent judge agrees.")
    st.write("")
    cols = st.columns(3, gap="medium")
    steps = [
        ("Pick a subject", f"{bank.student_name} gets one hidden misconception from a bank of "
                           f"{len(bank.misconceptions)} across {', '.join(bank.subjects)}."),
        ("Teach and probe", f"Explain, ask questions, use examples. {bank.student_name} pushes back from "
                            "his wrong belief with follow-ups."),
        ("Read the gap map", "At the end you see which key ideas landed, which didn't, and how the judge "
                             "scored each turn."),
    ]
    for i, (col, (title, body)) in enumerate(zip(cols, steps), start=1):
        col.markdown(f'<div class="ck-card"><div class="ck-step-num">{i}</div><b>{title}</b>'
                     f'<div class="ck-muted" style="margin-top:4px">{body}</div></div>', unsafe_allow_html=True)
    st.write("")
    c1, c2 = st.columns([2, 3])
    with c1:
        st.selectbox("Subject", ["Random", *bank.subjects], key="subject_choice")
        st.button("Start lesson", type="primary", on_click=start_lesson, width="stretch",
                  disabled=error is not None)
    with c2:
        st.write("")
        if error:
            st.warning(f"{error} Paste a key in the sidebar, or switch to offline mock mode.")
            st.button("Use offline mock mode", on_click=switch_to_mock)
        else:
            st.caption(f"Model: **{settings.label}**")
            if settings.provider == "mock":
                st.caption("Mock mode runs offline with scripted replies and a keyword judge. "
                           "Choose OpenRouter or Anthropic in the sidebar for real LLM calls.")


# --------------------------------------------------------------------------- main
def main() -> None:
    env = get_env()
    init_state(env)
    bank = get_bank()
    st.markdown(CSS, unsafe_allow_html=True)
    settings, comp_error = sidebar(env, bank)
    st.session_state._settings = settings
    ss = st.session_state
    name = bank.student_name

    if ss.get("start_error"):
        st.error(ss.start_error)
    # Deep link for demos: ?lesson=<misconception id> starts that lesson directly.
    if ss.session is None and "lesson" in st.query_params and comp_error is None:
        start_lesson(st.query_params["lesson"])
    sess: TeachingSession | None = ss.session
    if sess is None:
        render_home(bank, settings, comp_error)
        return

    render_header(sess, settings.label)
    if comp_error:
        st.warning(f"{comp_error} Paste a key in the sidebar or switch to offline mock mode.")
        st.button("Use offline mock mode", on_click=switch_to_mock, key="mock_from_err")
    err = sess.last_error
    if err is not None and err.persistent and settings.provider != "mock" and sess.is_active:
        st.error(f"**{err.user_message()}** The lesson can keep going in offline mock mode.")
        st.button("Switch to offline mock mode", on_click=switch_to_mock, key="mock_from_api")

    if sess.is_active:
        render_chat(sess, name, ss.show_judge)
        prompt = st.chat_input(f"Explain it to {name}…", max_chars=1500, disabled=comp_error is not None)
        if st.button("End lesson and see the gap map", key="end"):
            sess.end()
            st.rerun()
        if prompt:
            with st.chat_message("user", avatar=TEACHER_AVATAR):
                st.markdown(prompt)
            with st.chat_message("assistant", avatar=STUDENT_AVATAR):
                with st.spinner(f"{name} is thinking…"):
                    before = sess.meter
                    sess.teach(prompt)
            if sess.meter != before:
                ss.anim_from = before
            st.rerun()
    else:
        if sess.end_reason == "understood" and not ss.celebrated:
            st.balloons()
            ss.celebrated = True
        render_gap_map(sess, name)
        with st.expander(f"Lesson transcript ({sess.teacher_turns} teaching turns)"):
            render_chat(sess, name, ss.show_judge)


main()
