"""JSON views of sessions, gap maps and syllabi for the web frontend.

Pure functions over the engine's objects, so they can be tested without a server. Text goes out
as plain strings: the browser escapes it before it reaches the page.
"""

from __future__ import annotations

import re

from .engine import AI_KEY_NOTE
from .personas import Persona


def _strip_emoji(text: str) -> str:
    """The engine's chips start with an emoji for Streamlit; the web page draws its own icon."""
    return re.sub(r"^\W+", "", text)


PERSONA_ROLE = {"kid": "11-year-old", "classmate": "college classmate"}

# (kind, icon, template). kind picks the chip colour: ok | warn | err | neutral.
NOTICE_CHIPS = {
    "off_topic": ("neutral", "undo", "Off-topic, so the judge skipped it and {name} steered back. Meter unchanged."),
    "meta": ("neutral", "shield", "{name} stayed in character. The judge skipped this message."),
    "low_confidence": ("warn", "help", "The judge wasn't sure what you meant, so {name} asked a clarifying "
                                       "question. Meter unchanged."),
    "judge_failed": ("err", "warning", "The judge is unavailable ({error}). The meter is paused for this turn."),
    "student_fallback": ("err", "warning", "{name}'s model didn't answer ({error}). Showing a backup reply."),
    "confirmed": ("ok", "verified", "The judge confirmed the misconception is addressed. Meter is now {meter}%."),
    "confirmed_keyword": ("ok", "spellcheck", "Offline keyword check passed: every key idea has been mentioned. "
                                              "Meter is now {meter}%. It can't tell right from wrong; pick an AI "
                                              "model for a real judge."),
}
QUIZ_CHIPS = {
    **NOTICE_CHIPS,
    "low_confidence": ("warn", "help", "The judge wasn't sure what you meant, so {name} asked you to clarify. "
                                       "No attempt used."),
    "confirmed": ("ok", "verified", "The judge confirmed your answer is correct. Exam readiness is now {meter}%."),
    "confirmed_keyword": ("ok", "spellcheck", "Offline keyword check passed: your answer mentions the expected "
                                              "points. Exam readiness is now {meter}%. It can't tell right from "
                                              "wrong; pick an AI model for real grading."),
    "skipped": ("neutral", "skip_next", "Skipped. This topic goes on your review list."),
    "moved_on": ("warn", "arrow_forward", "Not quite yet, so moving on. This topic goes on your review list."),
}


def persona_dict(p: Persona) -> dict:
    return {"key": p.key, "name": p.name, "avatar": p.avatar, "role": PERSONA_ROLE.get(p.key, "")}


def chips_for(turn, name: str, kind: str) -> list[dict]:
    table = QUIZ_CHIPS if kind == "quiz" else NOTICE_CHIPS
    out = []
    for ev in turn.events:
        if ev == "confirmed" and turn.verdict is not None and turn.verdict.source == "keyword":
            ev = "confirmed_keyword"
        if ev not in table:
            continue
        tone, icon, template = table[ev]
        err = (turn.errors.get(ev) or turn.error or "unknown error").rstrip(".")
        out.append({"event": ev, "kind": tone, "icon": icon,
                    "text": template.format(name=name, meter=turn.meter_after, error=err)})
    return out


def _done(sess) -> bool:
    """Finished with full marks: understood, or every quiz answer confirmed."""
    if sess.kind == "quiz":
        return not sess.is_active and sess.correct == len(sess.quiz.questions)
    return sess.end_reason == "understood"


def end_chip(sess) -> dict | None:
    if sess.is_active:
        return None
    if sess.kind == "quiz":
        n = len(sess.quiz.questions)
        return {"text": f"Quiz finished: {sess.correct}/{n} answers confirmed correct.", "ok": _done(sess)}
    text = {"understood": f"{sess.persona.name} gets it now! Lesson complete.",
            "max_turns": "Out of teaching turns. Lesson over."}.get(sess.end_reason or "", "Lesson ended.")
    return {"text": text, "ok": _done(sess)}


def origin_of(sess) -> str:
    if sess.kind == "quiz":
        return "syllabus"
    return "syllabus" if getattr(sess.misconception, "source", "bank") == "syllabus" else "bank"


def chat_summary(chat_id: str, sess) -> dict:
    last = sess.turns[-1]
    who = "You" if last.role == "teacher" else sess.persona.name
    if sess.kind == "quiz":
        total = len(sess.quiz.questions)
        badge = f"{sess.correct}/{total}" if sess.correct else ""
    else:
        badge = f"{sess.meter}%" if sess.meter else ""
    return {
        "id": chat_id, "kind": sess.kind, "title": sess.title, "subject": sess.subject_label,
        "context": sess.context, "persona": persona_dict(sess.persona), "origin": origin_of(sess),
        "is_active": sess.is_active, "end_reason": sess.end_reason, "done": _done(sess),
        "meter": sess.meter, "meter_label": sess.meter_label, "badge": badge,
        "preview": f"{who}: {last.text}", "last_at": last.at,
    }


def chat_detail(chat_id: str, sess) -> dict:
    name = sess.persona.name
    messages = []
    for t in sess.turns:
        msg = {"role": t.role, "text": t.text, "at": t.at}
        if t.role == "teacher":
            msg["chips"] = chips_for(t, name, sess.kind)
            msg["verdict"] = t.verdict.to_public_dict() if t.verdict is not None else None
        messages.append(msg)
    steps = None
    if sess.meter_steps:
        labels, reached = sess.meter_steps
        steps = {"labels": labels, "reached": reached}
    d = chat_summary(chat_id, sess)
    d.update({
        "mission": sess.mission, "intro": _strip_emoji(sess.intro_chip), "meter_caption": sess.meter_caption,
        "meter_steps": steps, "messages": messages, "end_chip": end_chip(sess),
        "threshold": sess.threshold, "gap_map": None if sess.is_active else gap_map_dict(sess),
    })
    if sess.kind == "quiz":
        d["question"] = {"index": min(sess.index + 1, len(sess.quiz.questions)), "total": len(sess.quiz.questions)}
    return d


def gap_map_dict(sess) -> dict:
    gm = sess.gap_map()
    d = gm.to_dict()
    d["kind"] = sess.kind
    if sess.kind == "teach":
        d["covered"] = gm.covered
        last = sess.turns[-1]
        d["last_student_line"] = last.text if last.role == "student" else None
        d["points"] = [{**p, "label": p["id"].replace("_", " ").capitalize()} for p in d["points"]]
    if d.get("ai_generated"):
        d["ai_note"] = AI_KEY_NOTE
    return d


# ---------------------------------------------------------------- syllabi
def unit_context(semester: str, course_display: str, unit_name: str) -> str:
    """The context string saved with a unit's generated lessons and quizzes."""
    return f"{semester} · {course_display} · {unit_name}"


def syllabus_summary(syl, unsaved: str | None = None) -> dict:
    n_sem, n_course, n_unit, n_topic = syl.counts
    return {"id": syl.id, "title": syl.title, "source": syl.source,
            "counts": {"semesters": n_sem, "courses": n_course, "units": n_unit, "topics": n_topic},
            "lessons": len(syl.lessons), "quizzes": len(syl.quizzes), "unsaved": unsaved}


def syllabus_detail(syl, unsaved: str | None = None) -> dict:
    d = syllabus_summary(syl, unsaved)
    d["semesters"] = [
        {"label": s.label, "courses": [
            {"display": c.display, "name": c.name, "code": c.code, "units": [
                {"name": u.name, "label": u.label, "title": u.title, "topics": list(u.topics),
                 "context": unit_context(s.label, c.display, u.name)} for u in c.units]}
            for c in s.courses]}
        for s in syl.semesters]
    d["saved_lessons"] = [{"index": i, "context": m.get("context", ""), "concept": m.get("concept") or f"Lesson {i + 1}"}
                          for i, m in enumerate(syl.lessons)]
    d["saved_quizzes"] = [{"index": i, "context": q.get("context", ""), "source": q.get("source", "ai"),
                           "questions": len(q.get("questions") or [])}
                          for i, q in enumerate(syl.quizzes)]
    return d


# ---------------------------------------------------------------- gaps overview
def gaps_overview(chats: list[tuple[str, object]]) -> dict:
    """Finished chats with their headlines, plus every gap left across them, weakest first."""
    finished, weak = [], []
    for chat_id, sess in chats:
        if sess.is_active:
            continue
        gm = sess.gap_map()
        item = chat_summary(chat_id, sess)
        item["headline"] = gm.headline
        if sess.kind == "quiz":
            item["score"] = {"correct": gm.correct, "total": gm.total}
            for it in gm.items:
                if it["status"] in ("partial", "missed", "skipped"):
                    weak.append({"chat_id": chat_id, "kind": "quiz", "title": it["topic"], "detail": it["question"],
                                 "status": it["status"], "source": sess.title, "missing": it["missing"]})
        else:
            item["score"] = {"correct": gm.covered, "total": len(gm.points)}
            for p in gm.points:
                if p["status"] != "covered":
                    weak.append({"chat_id": chat_id, "kind": "teach", "title": p["text"], "detail": p["student_question"],
                                 "status": p["status"], "source": sess.title, "missing": []})
        finished.append(item)
    rank = {"missed": 0, "missing": 0, "skipped": 1, "partial": 2, "unassessed": 3}
    weak.sort(key=lambda w: rank.get(w["status"], 9))
    finished.sort(key=lambda c: c["last_at"], reverse=True)
    return {"finished": finished, "weak": weak}
