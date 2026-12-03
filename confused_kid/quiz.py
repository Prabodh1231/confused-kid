"""Quiz mode: the classmate asks exam-style questions from a syllabus unit and the judge grades
each answer with the same {resolved, confidence, missing_points} verdict.

Per question: a confident "resolved" marks it correct (the only thing that raises the meter);
a confident "not resolved" gets one follow-up nudge toward the first missing point, then the
quiz moves on; low confidence makes the classmate ask you to clarify (no attempt used). Off-topic
input skips the judge, "skip" / "I don't know" moves on, and API failures fall back like teach mode.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .bank import KeyPoint
from .core import Directive, JudgeResult, Turn, keyword_confirmations
from .engine import SessionOver, SessionStats
from .judge import JudgeParseError
from .llm import LLMError
from .personas import CLASSMATE, Persona
from .relevance import classify_relevance

SKIP_PHRASES = {"skip", "pass", "next", "idk", "i dont know", "i don't know", "no idea", "dont know",
                "don't know", "skip this", "next question"}


@dataclass(frozen=True)
class QuizQuestion:
    id: str
    topic: str
    question: str
    model_answer: str
    points: tuple[KeyPoint, ...]          # what a complete answer must cover (judge rubric)
    keywords: tuple[str, ...] = ()

    @property
    def point_ids(self) -> list[str]:
        return [p.id for p in self.points]

    def point(self, pid: str) -> KeyPoint | None:
        return next((p for p in self.points if p.id == pid), None)


@dataclass(frozen=True)
class Quiz:
    id: str
    title: str                            # unit name, e.g. "Unit II: Stacks and Queues"
    course: str                           # "CS301 Data Structures"
    context: str                          # "Semester III · CS301 Data Structures · Unit II"
    questions: tuple[QuizQuestion, ...]
    source: str = "ai"                    # "ai" or "offline"
    persona: str = "classmate"

    # duck-typed fields used by the off-topic gate
    @property
    def subject(self) -> str:
        return self.course

    @property
    def keywords(self) -> tuple[str, ...]:
        words: set[str] = set()
        for q in self.questions:
            words.update(k.lower() for k in q.keywords)
            words.update(_words(q.topic))
            words.update(_words(q.question))
        words.update(_words(self.title))
        words.update(_words(self.course))          # "data", "structures", "database", ...
        return tuple(sorted(words))


_STOP = {"what", "which", "when", "where", "does", "with", "from", "that", "this", "your", "their", "them",
         "explain", "describe", "give", "example", "between", "difference", "different", "words", "using",
         "about", "into", "they", "have", "been", "will", "would", "could", "should", "there", "unit", "how",
         "why", "the", "and", "for", "are", "its", "it's", "one", "own"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9+#-]{2,}", text.lower()) if w not in _STOP}


def quiz_to_dict(q: Quiz) -> dict:
    return {"id": q.id, "title": q.title, "course": q.course, "context": q.context, "source": q.source,
            "persona": q.persona,
            "questions": [{"id": x.id, "topic": x.topic, "question": x.question, "model_answer": x.model_answer,
                           "keywords": list(x.keywords),
                           "points": [{"id": p.id, "text": p.text, "hint": p.probe, "evidence": list(p.mock_keywords)}
                                      for p in x.points]} for x in q.questions]}


def quiz_from_dict(d: dict) -> Quiz:
    qs = []
    for i, x in enumerate(d["questions"]):
        pts = tuple(KeyPoint(id=p["id"], text=p["text"], probe=p.get("hint", ""),
                             mock_keywords=tuple(e.lower() for e in p.get("evidence", [])))
                    for p in x["points"])
        qs.append(QuizQuestion(id=x.get("id") or f"q{i + 1}", topic=x["topic"], question=x["question"],
                               model_answer=x.get("model_answer", ""), points=pts,
                               keywords=tuple(k.lower() for k in x.get("keywords", []))))
    return Quiz(id=d["id"], title=d["title"], course=d["course"], context=d.get("context", ""),
                questions=tuple(qs), source=d.get("source", "ai"), persona=d.get("persona", "classmate"))


@dataclass
class QuestionResult:
    status: str = "unanswered"            # correct | partial | missed | skipped | unanswered
    attempts: int = 0
    covered: set[str] = field(default_factory=set)
    correct_turn: int | None = None


class _RelevanceView:
    """Adapter so the off-topic gate can read a quiz like a misconception."""

    def __init__(self, quiz: Quiz):
        self.keywords, self.subject, self.source, self.persona = quiz.keywords, quiz.subject, "syllabus", quiz.persona


@dataclass
class QuizSession:
    quiz: Quiz
    student: object
    judge: object
    persona: Persona = CLASSMATE
    threshold: float = 0.6
    max_attempts: int = 2
    turns: list[Turn] = field(default_factory=list)
    index: int = 0
    meter: int = 0
    status: str = "active"
    end_reason: str | None = None
    stats: SessionStats = field(default_factory=SessionStats)
    results: dict[str, QuestionResult] = field(default_factory=dict)
    last_error: LLMError | None = None
    q_start: int = 0                      # index in turns where the current question was asked
    kind: str = "quiz"

    def __post_init__(self):
        if not self.quiz.questions:
            raise ValueError("Quiz must contain at least one question.")
        self.results = {q.id: QuestionResult() for q in self.quiz.questions}
        self._relevance = _RelevanceView(self.quiz)
        if not self.turns:
            first = self.quiz.questions[0]
            self.turns.append(Turn("student", f"Hey! I'm revising {self.quiz.title} for {self.quiz.course} and "
                                              f"I'm stuck on a few questions. Can you help me out?", mode="open"))
            self._ask(first, first_question=True)

    # ---------------------------------------------------------------- UI-facing properties
    @property
    def title(self) -> str:
        return self.quiz.title

    @property
    def subject_label(self) -> str:
        return self.quiz.course

    @property
    def context(self) -> str:
        return self.quiz.context

    @property
    def mission(self) -> str:
        return (f"Answer {self.persona.name}'s {len(self.quiz.questions)} exam questions from {self.quiz.title}. "
                "Only answers the judge confirms as correct raise the meter. Type “skip” to move on.")

    @property
    def intro_chip(self) -> str:
        src = "AI-generated" if self.quiz.source == "ai" else "basic offline"
        text = (f"📝 Quiz mode: {len(self.quiz.questions)} {src} questions. The judge grades every answer, and "
                "the meter only rises when it confirms an answer is correct.")
        if self.quiz.source == "ai":
            text += " The questions and model answers are AI-generated, so check anything surprising against your notes."
        return text

    @property
    def meter_label(self) -> str:
        return "Exam readiness"

    @property
    def meter_caption(self) -> str:
        return f"{self.correct}/{len(self.quiz.questions)} correct · question {min(self.index + 1, len(self.quiz.questions))}/{len(self.quiz.questions)}"

    @property
    def meter_steps(self) -> None:
        return None

    @property
    def correct(self) -> int:
        return sum(1 for r in self.results.values() if r.status == "correct")

    @property
    def teacher_turns(self) -> int:
        return sum(1 for t in self.turns if t.role == "teacher")

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    @property
    def current(self) -> QuizQuestion:
        return self.quiz.questions[min(self.index, len(self.quiz.questions) - 1)]

    @property
    def max_turns(self) -> int:
        return len(self.quiz.questions) * (self.max_attempts + 2)

    @max_turns.setter
    def max_turns(self, _value) -> None:          # the app sets this on teach sessions; quizzes ignore it
        pass

    def set_components(self, student, judge) -> None:
        self.student, self.judge = student, judge

    # ---------------------------------------------------------------- flow
    def _ask(self, q: QuizQuestion, first_question: bool = False) -> None:
        n = self.quiz.questions.index(q) + 1
        lead = "First one" if first_question else f"Next one ({n}/{len(self.quiz.questions)})"
        self.q_start = len(self.turns)
        self.turns.append(Turn("student", f"{lead}, on {q.topic}: {q.question}", mode="ask"))

    def _student(self, teacher: Turn, d: Directive, q: QuizQuestion) -> None:
        from .student import fallback_quiz_reply

        try:
            text = self.student.quiz_reply(self.quiz, q, self.turns[self.q_start:], d)
        except LLMError as e:
            self._fail(teacher, "student_fallback", e)
            text = fallback_quiz_reply(self.quiz, q, self.turns[self.q_start:], d, self.persona.name)
        self.turns.append(Turn("student", text, mode=d.mode))

    def _fail(self, teacher: Turn, event: str, error: LLMError) -> None:
        if event not in teacher.events:
            teacher.events.append(event)
        msg = error.user_message()
        teacher.errors[event] = msg
        teacher.error = teacher.error or msg
        self.last_error = error
        if event == "judge_failed":
            self.stats.judge_failures += 1
        else:
            self.stats.student_fallbacks += 1

    def _advance(self, teacher: Turn) -> None:
        self.index += 1
        if self.index >= len(self.quiz.questions):
            self.status, self.end_reason = "complete", "quiz_done"
            self._student(teacher, Directive("done"), self.quiz.questions[-1])
        else:
            self._ask(self.quiz.questions[self.index])

    def teach(self, text: str):
        if not self.is_active:
            raise SessionOver("This quiz is over. Start a new one.")
        text = (text or "").strip()
        if not text:
            raise ValueError("Empty message")
        q = self.current
        res = self.results[q.id]
        teacher = Turn("teacher", text)
        self.turns.append(teacher)
        turn_no = self.teacher_turns

        if re.sub(r"[^a-z' ]", "", text.lower()).strip() in SKIP_PHRASES:
            teacher.events.append("skipped")
            res.status = "skipped" if not res.covered else "partial"
            self._student(teacher, Directive("skip_ack"), q)
            self._advance(teacher)
            teacher.meter_after = self.meter
            return

        relevance = classify_relevance(text, self._relevance)
        if relevance != "on_topic":
            teacher.events.append(relevance)
            if relevance == "meta":
                self.stats.meta += 1
            else:
                self.stats.off_topic += 1
            self._student(teacher, Directive("redirect", meta=relevance == "meta"), q)
            teacher.meter_after = self.meter
            return

        verdict: JudgeResult | None = None
        try:
            verdict = self.judge.evaluate_answer(self.quiz, q, self.turns[self.q_start:])
        except LLMError as e:
            self._fail(teacher, "judge_failed", e)
        except JudgeParseError as e:
            self._fail(teacher, "judge_failed", LLMError("invalid", f"Unreadable judge reply: {e}"))
        teacher.verdict = verdict

        if verdict is None:
            self._student(teacher, Directive("clarify", after_failure=True), q)
        elif verdict.confidence < self.threshold or not verdict.consistent:
            teacher.events.append("low_confidence")
            self.stats.clarifications += 1
            self._student(teacher, Directive("clarify"), q)
        else:
            res.covered |= {pid for pid in q.point_ids if pid not in verdict.missing_points}
            res.attempts += 1
            if verdict.resolved:
                res.status, res.correct_turn = "correct", turn_no
                teacher.events.append("confirmed")
                self.meter = round(100 * self.correct / len(self.quiz.questions))
                self._student(teacher, Directive("praise"), q)
                self._advance(teacher)
            elif res.attempts < self.max_attempts:
                teacher.events.append("not_resolved")
                missing = set(verdict.missing_points)
                focus = next((p for p in q.points if p.id in missing), None)
                self._student(teacher, Directive("probe", focus=focus), q)
            else:
                teacher.events += ["not_resolved", "moved_on"]
                res.status = "partial" if res.covered else "missed"
                self._student(teacher, Directive("move_on"), q)
                self._advance(teacher)
        teacher.meter_after = self.meter

    def end(self, reason: str = "ended_by_user") -> None:
        if self.is_active:
            self.status, self.end_reason = "complete", reason

    def gap_map(self) -> "QuizGapMap":
        return QuizGapMap.from_session(self)


@dataclass
class QuizGapMap:
    title: str
    course: str
    context: str
    end_reason: str | None
    meter: int
    correct: int
    total: int
    items: list[dict]
    weak_topics: list[str]
    not_reached: list[str]
    timeline: list[dict]
    stats: dict
    teacher_turns: int
    keyword_graded: int = 0               # answers passed by the offline keyword judge
    ai_generated: bool = False            # model answers were written by the AI and are unchecked

    @property
    def headline(self) -> str:
        if self.correct == self.total and self.keyword_graded:
            return (f"All {self.total} answers passed the offline keyword check. It checks topic words, not "
                    "correctness, so use an AI model for real grading.")
        if self.correct == self.total:
            return f"All {self.total} answers confirmed correct. You're exam-ready for this unit."
        extra = f" ({len(self.not_reached)} not reached)" if self.not_reached else ""
        return f"{self.correct}/{self.total} answers confirmed correct{extra}. Review the topics marked below."

    @classmethod
    def from_session(cls, s: QuizSession) -> "QuizGapMap":
        items = []
        for q in s.quiz.questions:
            r = s.results[q.id]
            items.append({
                "id": q.id, "topic": q.topic, "question": q.question, "status": r.status,
                "attempts": r.attempts, "correct_turn": r.correct_turn, "model_answer": q.model_answer,
                "covered": [p.text for p in q.points if p.id in r.covered],
                "missing": [p.text for p in q.points if p.id not in r.covered],
            })
        weak = list(dict.fromkeys(it["topic"] for it in items if it["status"] in ("partial", "missed", "skipped")))
        done = {it["topic"] for it in items if it["status"] != "unanswered"}
        not_reached = list(dict.fromkeys(it["topic"] for it in items
                                         if it["status"] == "unanswered" and it["topic"] not in done))
        timeline, n = [], 0
        for t in s.turns:
            if t.role != "teacher":
                continue
            n += 1
            ev = t.events
            outcome = ("Off-topic" if ("off_topic" in ev or "meta" in ev) else "Skipped" if "skipped" in ev
                       else "Judge unavailable" if "judge_failed" in ev else "Unsure (clarify)" if "low_confidence" in ev
                       else "Correct" if "confirmed" in ev else "Not yet")
            timeline.append({"turn": n, "outcome": outcome, "meter": t.meter_after or 0,
                             "confidence": t.verdict.confidence if t.verdict else None,
                             "missing": len(t.verdict.missing_points) if t.verdict else None, "teacher": t.text})
        return cls(title=s.quiz.title, course=s.quiz.course, context=s.quiz.context, end_reason=s.end_reason,
                   meter=s.meter, correct=s.correct, total=len(s.quiz.questions), items=items, weak_topics=weak,
                   not_reached=not_reached,
                   timeline=timeline, stats=vars(s.stats).copy(), teacher_turns=s.teacher_turns,
                   keyword_graded=keyword_confirmations(s.turns), ai_generated=s.quiz.source == "ai")

    def to_dict(self) -> dict:
        d = dict(vars(self))
        d["headline"] = self.headline
        return d

    def to_markdown(self) -> str:
        icon = {"correct": "✅", "partial": "🟡", "missed": "❌", "skipped": "⏭️", "unanswered": "⬜"}
        lines = [f"# Quiz gap map: {self.title}", "", f"{self.context}", "", f"**{self.headline}**", "",
                 f"- Exam readiness: **{self.meter}%**", f"- Answers: {self.teacher_turns}", ""]
        if self.weak_topics:
            lines += ["## Topics to review", ""] + [f"- {t}" for t in self.weak_topics] + [""]
        if self.not_reached:
            lines += ["## Not reached", ""] + [f"- {t}" for t in self.not_reached] + [""]
        lines += ["## Questions", ""]
        for i, it in enumerate(self.items, 1):
            lines.append(f"### {icon[it['status']]} Q{i}. {it['question']}")
            lines.append(f"*Topic: {it['topic']} · {it['status']}*")
            if it["covered"]:
                lines.append("- Covered: " + "; ".join(it["covered"]))
            if it["missing"] and it["status"] != "correct":
                lines.append("- Missing: " + "; ".join(it["missing"]))
            if it["model_answer"]:
                note = " (AI-generated: check it against your notes)" if self.ai_generated else ""
                lines.append(f"- Model answer{note}: {it['model_answer']}")
            lines.append("")
        return "\n".join(lines)
