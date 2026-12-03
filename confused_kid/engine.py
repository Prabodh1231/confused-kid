"""Session engine: one teaching session, with the meter, the fallbacks and the gap map.

Each teacher message goes through:

1. Off-topic gate (local, no LLM). Off-topic or character-breaking input skips the judge,
   so the meter can't move, and the student steers back to the lesson.
2. Judge call -> {resolved, confidence, missing_points}. On API failure the meter is paused
   for that turn and the lesson goes on.
3. Decide how the student replies:
   * confidence < threshold (or a contradictory verdict) -> the student asks a clarifying question
   * resolved with enough confidence -> the meter rises (the only way it can rise)
   * not resolved -> the student probes the first key point that's still missing
4. Student call. On API failure the student falls back to a hand-written in-character line.

The meter rises in steps: one per judge-confirmed resolution. After the first confirmation
the student "checks" its new understanding with a tricky follow-up, and a second
confirmation is needed to reach 100%. That guards against a single lucky verdict.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .bank import Misconception
from .core import Directive, JudgeResult, Turn, keyword_confirmations
from .judge import Judge, JudgeParseError
from .llm import LLMError
from .personas import Persona, persona_for
from .relevance import classify_relevance
from .student import Student, fallback_reply

DEFAULT_THRESHOLD = 0.6
DEFAULT_MAX_TURNS = 10
DEFAULT_CONFIRMATIONS = 2

# Syllabus lessons and quizzes are written by the same model that grades against them, so their
# "correct" answers are unchecked. Shown wherever those answers appear.
AI_KEY_NOTE = "The lesson and its answer key are AI-generated, so check anything surprising against your course notes."


class SessionOver(RuntimeError):
    pass


@dataclass
class PointStatus:
    covered: bool = False
    assessed: bool = False
    first_covered_turn: int | None = None


@dataclass
class TurnOutcome:
    teacher: Turn
    student: Turn
    meter_before: int
    meter_after: int

    @property
    def events(self) -> list[str]:
        return self.teacher.events


@dataclass
class SessionStats:
    off_topic: int = 0
    meta: int = 0
    clarifications: int = 0
    judge_failures: int = 0
    student_fallbacks: int = 0


@dataclass
class TeachingSession:
    misconception: Misconception
    student: Student
    judge: Judge
    student_name: str = "Milo"
    threshold: float = DEFAULT_THRESHOLD
    max_turns: int = DEFAULT_MAX_TURNS
    confirmations_required: int = DEFAULT_CONFIRMATIONS
    turns: list[Turn] = field(default_factory=list)
    meter: int = 0
    confirmations: int = 0
    status: str = "active"                      # "active" | "complete"
    end_reason: str | None = None               # "understood" | "max_turns" | "ended_by_user"
    stats: SessionStats = field(default_factory=SessionStats)
    points: dict[str, PointStatus] = field(default_factory=dict)
    last_error: LLMError | None = None

    def __post_init__(self):
        self.points = {kp.id: PointStatus() for kp in self.misconception.key_points}
        if not self.turns:
            self.turns.append(Turn("student", self.misconception.opening_line, mode="open"))

    # ------------------------------------------------------------------ UI-facing properties
    @property
    def kind(self) -> str:
        return "teach"

    @property
    def persona(self) -> Persona:
        return persona_for(self.misconception.persona)

    @property
    def title(self) -> str:
        return self.misconception.concept

    @property
    def subject_label(self) -> str:
        return self.misconception.subject

    @property
    def context(self) -> str:
        return self.misconception.context or f"{self.misconception.subject}: {self.misconception.concept}"

    @property
    def mission(self) -> str:
        p = self.persona
        return (f"{self.misconception.teach_prompt} {p.name} secretly believes something wrong about it. "
                "Only the judge can raise the meter.")

    @property
    def intro_chip(self) -> str:
        text = (f"🔒 {self.persona.name} has one hidden misconception about {self.misconception.concept.lower()}. "
                "The understanding meter only rises when an independent judge confirms it's fixed.")
        if self.misconception.source == "syllabus":
            text += f" {AI_KEY_NOTE}"
        return text

    @property
    def meter_label(self) -> str:
        return "Understanding"

    @property
    def meter_caption(self) -> str:
        return f"{self.confirmations}/{self.confirmations_required} judge confirmations · turn {self.teacher_turns}/{self.max_turns}"

    @property
    def meter_steps(self) -> tuple[list[str], int]:
        n = self.confirmations_required
        return ["Confused", *(["Getting it", "Almost"][: n - 1]), "Gets it"], min(self.confirmations, n)

    # ------------------------------------------------------------------ helpers
    @property
    def teacher_turns(self) -> int:
        return sum(1 for t in self.turns if t.role == "teacher")

    @property
    def is_active(self) -> bool:
        return self.status == "active"

    def set_components(self, student: Student, judge: Judge) -> None:
        """Swap providers mid-lesson (e.g. switch to mock mode after an API failure)."""
        self.student, self.judge = student, judge

    def _focus(self, verdict: JudgeResult | None):
        """First missing key point in the bank's teaching order (not the judge's list order)."""
        if verdict is None:
            return None
        missing = set(verdict.missing_points)
        return next((kp for kp in self.misconception.key_points if kp.id in missing), None)

    def _record_points(self, verdict: JudgeResult, turn_no: int) -> None:
        for kp_id, status in self.points.items():
            status.assessed = True
            status.covered = kp_id not in verdict.missing_points
            if status.covered and status.first_covered_turn is None:
                status.first_covered_turn = turn_no

    def _decide(self, verdict: JudgeResult | None, teacher: Turn, turn_no: int) -> Directive:
        if verdict is None:
            return Directive("probe", after_failure=True)
        if verdict.confidence < self.threshold or not verdict.consistent:
            teacher.events.append("low_confidence")
            self.stats.clarifications += 1
            return Directive("clarify", focus=self._focus(verdict))
        self._record_points(verdict, turn_no)
        if verdict.resolved:
            self.confirmations += 1
            teacher.events.append("confirmed")
            step = min(self.confirmations, self.confirmations_required)
            self.meter = max(self.meter, round(100 * step / self.confirmations_required))
            if self.confirmations >= self.confirmations_required:
                self.status, self.end_reason = "complete", "understood"
                return Directive("convinced")
            return Directive("check")
        teacher.events.append("not_resolved")
        return Directive("probe", focus=self._focus(verdict))

    # ------------------------------------------------------------------ main API
    def teach(self, text: str) -> TurnOutcome:
        if not self.is_active:
            raise SessionOver("This lesson is over. Start a new one.")
        text = (text or "").strip()
        if not text:
            raise ValueError("Empty message")

        meter_before = self.meter
        turn_no = self.teacher_turns + 1
        teacher = Turn("teacher", text)
        self.turns.append(teacher)
        m = self.misconception

        relevance = classify_relevance(text, m)
        verdict: JudgeResult | None = None
        if relevance != "on_topic":
            teacher.events.append(relevance)
            if relevance == "meta":
                self.stats.meta += 1
            else:
                self.stats.off_topic += 1
            directive = Directive("redirect", meta=relevance == "meta")
        else:
            try:
                verdict = self.judge.evaluate(m, self.turns)
            except LLMError as e:
                self._fail(teacher, "judge_failed", e)
            except JudgeParseError as e:
                self._fail(teacher, "judge_failed", LLMError("invalid", f"Unreadable judge reply: {e}"))
            teacher.verdict = verdict
            directive = self._decide(verdict, teacher, turn_no)

        try:
            reply = self.student.reply(m, self.turns, directive)
        except LLMError as e:
            self._fail(teacher, "student_fallback", e)
            reply = fallback_reply(m, self.turns, directive, self.student_name)
        student = Turn("student", reply, mode=directive.mode)
        self.turns.append(student)

        teacher.meter_after = self.meter
        if self.is_active and self.teacher_turns >= self.max_turns:
            self.status, self.end_reason = "complete", "max_turns"
        return TurnOutcome(teacher, student, meter_before, self.meter)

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

    def end(self, reason: str = "ended_by_user") -> None:
        if self.is_active:
            self.status, self.end_reason = "complete", reason

    # ------------------------------------------------------------------ gap map
    def gap_map(self) -> "GapMap":
        return GapMap.from_session(self)


@dataclass
class GapMap:
    misconception: str
    concept: str
    subject: str
    correct_idea: str
    end_reason: str | None
    meter: int
    confirmations: int
    confirmations_required: int
    teacher_turns: int
    points: list[dict]
    timeline: list[dict]
    stats: dict
    keyword_confirmations: int = 0              # confirmations from the offline keyword judge
    ai_generated: bool = False                  # syllabus lesson: the correct idea is AI-written and unchecked

    @property
    def covered(self) -> int:
        return sum(1 for p in self.points if p["status"] == "covered")

    @property
    def headline(self) -> str:
        if self.end_reason == "understood" and self.keyword_confirmations:
            return ("Every key idea was mentioned, by offline keyword check. It can't tell right from wrong, "
                    "so use an AI judge to check the reasoning.")
        if self.end_reason == "understood":
            n = self.confirmations_required
            times = {1: "", 2: " twice"}.get(n, f" {n} times")
            return f"Misconception fixed. The judge confirmed it{times}."
        gaps = len(self.points) - self.covered
        if gaps == 0 and self.meter > 0:
            return "Almost there. Every key idea landed, but the student's last doubt wasn't settled."
        return f"{gaps} gap{'s' if gaps != 1 else ''} left in the student's understanding."

    @classmethod
    def from_session(cls, s: TeachingSession) -> "GapMap":
        m = s.misconception
        points = []
        for kp in m.key_points:
            st = s.points[kp.id]
            status = "covered" if st.covered else ("missing" if st.assessed else "unassessed")
            points.append({"id": kp.id, "text": kp.text, "status": status,
                           "first_covered_turn": st.first_covered_turn,
                           "student_question": kp.probe})
        timeline, n = [], 0
        for t in s.turns:
            if t.role != "teacher":
                continue
            n += 1
            if "off_topic" in t.events or "meta" in t.events:
                outcome = "Off-topic"
            elif "judge_failed" in t.events:
                outcome = "Judge unavailable"
            elif "low_confidence" in t.events:
                outcome = "Unsure (clarify)"
            elif "confirmed" in t.events:
                outcome = "Resolved"
            else:
                outcome = "Not resolved"
            timeline.append({
                "turn": n, "outcome": outcome, "meter": t.meter_after or 0,
                "confidence": t.verdict.confidence if t.verdict else None,
                "missing": len(t.verdict.missing_points) if t.verdict else None,
                "teacher": t.text,
            })
        return cls(
            misconception=m.misconception, concept=m.concept, subject=m.subject,
            correct_idea=m.correct_idea, end_reason=s.end_reason, meter=s.meter,
            confirmations=s.confirmations, confirmations_required=s.confirmations_required,
            teacher_turns=s.teacher_turns, points=points, timeline=timeline,
            stats=vars(s.stats).copy(), keyword_confirmations=keyword_confirmations(s.turns),
            ai_generated=m.source == "syllabus",
        )

    def to_dict(self) -> dict:
        d = {k: v for k, v in vars(self).items()}
        d["headline"] = self.headline
        return d

    def to_markdown(self) -> str:
        icon = {"covered": "✅", "missing": "❌", "unassessed": "⬜"}
        lines = [
            f"# Gap map: {self.concept} ({self.subject})", "",
            f"**{self.headline}**", "",
            f"- Understanding meter: **{self.meter}%** ({self.confirmations}/{self.confirmations_required} judge confirmations)",
            f"- Teaching turns: {self.teacher_turns}",
            f"- Hidden misconception: *{self.misconception}*", "",
            "## Key ideas", "",
        ]
        for p in self.points:
            when = f" (landed on turn {p['first_covered_turn']})" if p["first_covered_turn"] else ""
            lines.append(f"- {icon[p['status']]} **{p['id']}**: {p['text']}{when}")
        lines += ["", "## The correct idea", ""]
        if self.ai_generated:
            lines += [f"*{AI_KEY_NOTE}*", ""]
        lines += [self.correct_idea, "", "## Turn by turn", "",
                  "| Turn | Judge outcome | Confidence | Missing points | Meter |",
                  "|---|---|---|---|---|"]
        for t in self.timeline:
            conf = f"{t['confidence']:.2f}" if t["confidence"] is not None else "–"
            miss = t["missing"] if t["missing"] is not None else "–"
            lines.append(f"| {t['turn']} | {t['outcome']} | {conf} | {miss} | {t['meter']}% |")
        s = self.stats
        lines += ["", "## Fallbacks used", "",
                  f"- Clarifying questions (low judge confidence): {s['clarifications']}",
                  f"- Off-topic redirects: {s['off_topic']}",
                  f"- Character-break attempts: {s['meta']}",
                  f"- Judge unavailable: {s['judge_failures']}",
                  f"- Student backup replies: {s['student_fallbacks']}"]
        return "\n".join(lines) + "\n"
