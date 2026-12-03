import pytest
from conftest import FakeBackend, RecordingStudent, ScriptedJudge, verdict

from confused_kid.generate import offline_quiz
from confused_kid.judge import JudgeParseError, LLMJudge
from confused_kid.llm import LLMError
from confused_kid.mock import MockJudge, MockStudent
from confused_kid.quiz import QuizSession, quiz_from_dict, quiz_to_dict
from confused_kid.student import LLMStudent


@pytest.fixture
def quiz(sample_syllabus):
    sem = sample_syllabus.semesters[0]
    course = sem.courses[0]
    return offline_quiz(sem.label, course, course.units[1], n=3)


def test_quiz_opens_with_greeting_and_first_question(quiz):
    s = QuizSession(quiz, RecordingStudent(), ScriptedJudge())
    assert [t.mode for t in s.turns] == ["open", "ask"]
    assert quiz.questions[0].question in s.turns[1].text
    assert s.meter == 0 and s.persona.name == "Sam"


def test_correct_answers_raise_meter_and_finish(quiz):
    judge = ScriptedJudge(*[verdict(True, 0.9)] * 3)
    s = QuizSession(quiz, RecordingStudent(), judge)
    meters = []
    for _ in range(3):
        s.teach("A stack is LIFO and it's used because it helps with undo.")
        meters.append(s.meter)
    assert meters == [33, 67, 100]
    assert s.status == "complete" and s.end_reason == "quiz_done"
    assert [t.mode for t in s.turns if t.role == "student"][-2:] == ["praise", "done"]
    gm = s.gap_map()
    assert gm.correct == 3 and gm.weak_topics == [] and "exam-ready" in gm.headline


def test_wrong_answer_gets_one_nudge_then_moves_on(quiz):
    q = quiz.questions[0]
    judge = ScriptedJudge(verdict(False, 0.9, [q.point_ids[1]]), verdict(False, 0.9, [q.point_ids[1]]))
    student = RecordingStudent()
    s = QuizSession(quiz, student, judge)
    s.teach("A stack is a list where you push and pop things.")
    assert student.directives[-1].mode == "probe" and student.directives[-1].focus.id == q.point_ids[1]
    assert s.index == 0
    s.teach("It's just a data structure for storing things.")
    assert s.index == 1 and s.results[q.id].status == "partial"
    assert "moved_on" in s.turns[-3].events and s.meter == 0
    assert judge.last_transcript[0].mode == "ask"          # the judge only sees this question's exchange


def test_low_confidence_and_failures_dont_use_attempts(quiz):
    q = quiz.questions[0]
    judge = ScriptedJudge(verdict(False, 0.3, q.point_ids), LLMError("timeout", "slow"),
                          JudgeParseError("bad"), verdict(True, 0.9))
    s = QuizSession(quiz, RecordingStudent(), judge)
    for _ in range(4):
        s.teach("A stack is a structure for storing data in order.")
    assert s.results[q.id].status == "correct" and s.results[q.id].attempts == 1
    assert s.stats.clarifications == 1 and s.stats.judge_failures == 2


def test_skip_and_off_topic(quiz):
    judge = ScriptedJudge()
    s = QuizSession(quiz, RecordingStudent(), judge)
    s.teach("What's your favorite pizza?")
    assert s.turns[-2].events == ["off_topic"] and judge.calls == 0 and s.index == 0
    s.teach("skip")
    assert s.results[quiz.questions[0].id].status == "skipped" and s.index == 1
    assert s.gap_map().weak_topics == [quiz.questions[0].topic]


def test_student_failure_uses_backup_line(quiz):
    s = QuizSession(quiz, RecordingStudent(error=LLMError("auth", "bad key")), ScriptedJudge(verdict(True, 0.9)))
    s.teach("A stack is LIFO and it's used because it helps with undo.")
    assert "student_fallback" in s.turns[2].events and s.turns[3].text and s.last_error.persistent


def test_offline_quiz_with_mock_components(quiz):
    s = QuizSession(quiz, MockStudent(), MockJudge())
    s.teach("Stack operations are push and pop on a LIFO structure. They are used because they help with undo.")
    assert s.correct == 1
    s.end()
    md = s.gap_map().to_markdown()
    assert "✅ Q1." in md and "## Not reached" in md and "Topics to review" not in md


def test_quiz_round_trips_through_dict(quiz):
    again = quiz_from_dict(quiz_to_dict(quiz))
    assert again == quiz


def test_llm_judge_and_student_quiz_prompts(quiz):
    q = quiz.questions[0]
    jb = FakeBackend('{"resolved": false, "confidence": 0.8, "missing_points": ["purpose", "bogus"]}')
    s = QuizSession(quiz, RecordingStudent(), LLMJudge(jb))
    r = LLMJudge(jb.__class__('{"resolved": true, "confidence": 0.9, "missing_points": []}')).evaluate_answer(
        quiz, q, s.turns[1:])
    assert r.resolved
    v = s.judge.evaluate_answer(quiz, q, s.turns[1:] + [type(s.turns[0])("teacher", "It's LIFO.")])
    assert v.missing_points == ["purpose"]
    prompt = jb.calls[0]["messages"][0].content
    assert q.question in prompt and "USER: It's LIFO." in prompt and "exam grader" in jb.calls[0]["system"]

    sb = FakeBackend("Sam: Wait, but why do we even need it?")
    from confused_kid.core import Directive

    out = LLMStudent(sb).quiz_reply(quiz, q, s.turns[1:], Directive("probe", focus=q.points[1]))
    assert out == "Wait, but why do we even need it?"
    assert q.question in sb.calls[0]["system"] and q.points[1].text in sb.calls[0]["system"]


def test_quiz_completion_ends_with_user_message_for_llm_student(quiz):
    from confused_kid.quiz import Quiz

    short_quiz = Quiz(id=quiz.id, title=quiz.title, course=quiz.course, context=quiz.context,
                      questions=quiz.questions[:1], source=quiz.source, persona=quiz.persona)
    sb = FakeBackend("Nice, that makes sense!", "Thanks for helping me review!")
    s = QuizSession(short_quiz, LLMStudent(sb), ScriptedJudge(verdict(True, 0.9)))
    s.teach("A stack is LIFO and helps with undo.")
    assert s.status == "complete" and s.end_reason == "quiz_done"
    assert len(sb.calls) == 2
    assert sb.calls[0]["messages"][-1].role == "user"
    assert sb.calls[1]["messages"][-1].role == "user"


def test_not_sure_does_not_skip_and_empty_quiz_is_rejected(quiz):
    from confused_kid.quiz import Quiz

    with pytest.raises(ValueError, match="at least one question"):
        QuizSession(Quiz(id="empty", title="U", course="C", context="ctx", questions=()),
                    RecordingStudent(), ScriptedJudge())
    s = QuizSession(quiz, RecordingStudent(), ScriptedJudge(verdict(False, 0.3, quiz.questions[0].point_ids)))
    s.teach("not sure")
    assert s.index == 0 and "skipped" not in s.turns[-2].events
    assert "low_confidence" in s.turns[-2].events


def test_duplicate_student_fallback_on_final_question_does_not_duplicate_chip(quiz):
    from confused_kid.quiz import Quiz

    short_quiz = Quiz(id=quiz.id, title=quiz.title, course=quiz.course, context=quiz.context,
                      questions=quiz.questions[:1], source=quiz.source, persona=quiz.persona)
    s = QuizSession(short_quiz, RecordingStudent(error=LLMError("timeout", "slow")),
                    ScriptedJudge(verdict(True, 0.9)))
    s.teach("A stack is LIFO and helps with undo.")
    assert s.turns[-3].events.count("student_fallback") == 1
