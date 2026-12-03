import json

import pytest
from conftest import FakeBackend

from confused_kid.generate import (GenerationError, generate_lesson, generate_quiz, offline_quiz,
                                   structure_syllabus)
from confused_kid.llm import LLMError
from confused_kid.relevance import classify_relevance

LESSON = {
    "topic": "infix to postfix conversion",
    "concept": "Operator precedence in postfix",
    "misconception": "Converting infix to postfix just means moving every operator to the end.",
    "belief_detail": "Sam thinks a+b*c becomes abc+* because operators simply go last in order.",
    "correct_idea": "Operators are output according to precedence and associativity using a stack...",
    "key_points": [
        {"id": "Precedence Order", "text": "Higher-precedence operators are output first.",
         "probe": "But why would * come before +?", "evidence": ["precedence", "higher", "* before +"]},
        {"id": "uses_stack", "text": "A stack holds operators until lower precedence arrives.",
         "probe": "Where do the operators wait?", "evidence": ["stack", "push", "pop"]},
    ],
    "opening_line": "Postfix is easy right? You just shove the operators at the end lol",
    "check_question": "So a-b-c is abc-- because the minuses just go last?",
    "convinced_line": "Ohh, the stack decides the order by precedence!",
    "keywords": ["postfix", "infix", "operator", "precedence", "stack"],
}


def _ctx(syl):
    sem = syl.semesters[0]
    course = sem.courses[0]
    return sem.label, course, course.units[1]


def test_generate_lesson_builds_a_valid_classmate_lesson(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    backend = FakeBackend("Here you go:\n```json\n" + json.dumps(LESSON) + "\n```")
    m = generate_lesson(backend, sample_syllabus, sem, course, unit, topic="infix to postfix conversion",
                        avoid=["Stacks are FIFO."])
    call = backend.calls[0]
    assert call["role"] == "generator" and call["schema"]["required"][0] == "topic"
    assert "infix to postfix conversion" in call["messages"][0].content and "Stacks are FIFO." in call["messages"][0].content
    assert m.persona == "classmate" and m.source == "syllabus"
    assert m.context == "Semester III · CS301 Data Structures · Unit II: Stacks and Queues"
    assert m.key_point_ids == ["precedence_order", "uses_stack"]
    assert m.key_points[1].mock_keywords == ("stack", "push", "pop")
    assert "queue" in m.keywords                                     # unit topics feed the off-topic gate
    assert classify_relevance("You need a queue for this, not a stack", m) == "on_topic"


def test_generate_lesson_repairs_bad_json_once(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    backend = FakeBackend("Sure! The misconception is...", json.dumps(LESSON))
    assert generate_lesson(backend, sample_syllabus, sem, course, unit).concept == LESSON["concept"]
    assert len(backend.calls) == 2


@pytest.mark.parametrize("bad", [
    {**LESSON, "key_points": LESSON["key_points"][:1]},           # too few key points
    {k: v for k, v in LESSON.items() if k != "misconception"},     # missing field
])
def test_generate_lesson_rejects_incomplete_output(sample_syllabus, bad):
    sem, course, unit = _ctx(sample_syllabus)
    with pytest.raises(GenerationError):
        generate_lesson(FakeBackend(json.dumps(bad)), sample_syllabus, sem, course, unit)


def test_generate_lesson_propagates_api_errors(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    with pytest.raises(LLMError):
        generate_lesson(FakeBackend(LLMError("rate_limit", "429")), sample_syllabus, sem, course, unit)


def test_generate_quiz(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    data = {"questions": [
        {"topic": "circular queue", "question": "Why use a circular queue?", "model_answer": "It reuses space.",
         "points": [{"id": "reuse", "text": "Reuses freed slots", "hint": "What happens to empty slots?",
                     "evidence": ["reuse", "wrap"]},
                    {"id": "modulo", "text": "Indices wrap with modulo", "hint": "", "evidence": ["modulo"]}],
         "keywords": ["queue", "circular"]},
        {"topic": "stack", "question": "What does pop return?", "model_answer": "The top element.",
         "points": [{"id": "top", "text": "Returns and removes the top", "hint": "", "evidence": []}],
         "keywords": ["stack"]},
        {"topic": "x", "question": "", "points": [], "keywords": []},   # unusable, dropped
    ]}
    backend = FakeBackend(json.dumps(data))
    quiz = generate_quiz(backend, sample_syllabus, sem, course, unit, n=3)
    assert "3 questions" in backend.calls[0]["system"].replace("Write 3", "3 questions")
    assert len(quiz.questions) == 2 and quiz.source == "ai" and quiz.persona == "classmate"
    assert quiz.questions[0].point_ids == ["reuse", "modulo"]
    assert quiz.questions[1].points[0].mock_keywords          # evidence filled from the point text


def test_generate_quiz_needs_two_questions(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    with pytest.raises(GenerationError):
        generate_quiz(FakeBackend('{"questions": []}'), sample_syllabus, sem, course, unit)


def test_offline_quiz_templates(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    quiz = offline_quiz(sem, course, unit, n=5)
    assert len(quiz.questions) == 5 and quiz.source == "offline"
    assert {len(q.points) for q in quiz.questions} <= {2, 3}
    assert all(q.topic in [t[0].lower() + t[1:] if t[0].isupper() and t[1].islower() else t for t in unit.topics]
               for q in quiz.questions)
    assert "Stack operations" not in quiz.questions[0].question     # lowercased mid-sentence
    one_topic = type(unit)(label="Unit X", title="Graphs", topics=[])
    assert len(offline_quiz(sem, course, one_topic).questions) == 2


def test_structure_syllabus(sample_text):
    data = {"title": "From AI", "semesters": [
        {"label": "Semester V", "courses": [
            {"code": "CS501", "name": "Compilers", "units": [{"label": "Unit I", "title": "Lexing", "topics": ["DFA"]}]},
            {"code": "", "name": "Empty", "units": []}]}]}
    backend = FakeBackend(json.dumps(data))
    syl, notes = structure_syllabus(backend, "x" * 70_000, source="scan.pdf")
    assert syl.counts == (1, 1, 1, 1) and syl.source == "scan.pdf" and notes     # long text noted, not silent
    assert len(backend.calls[0]["messages"][0].content) < 61_000
    with pytest.raises(GenerationError):
        structure_syllabus(FakeBackend('{"title": "x", "semesters": []}'), sample_text)


def test_generate_lesson_rejects_blank_fields_and_offline_quiz_handles_blank_unit(sample_syllabus):
    sem, course, unit = _ctx(sample_syllabus)
    with pytest.raises(GenerationError):
        generate_lesson(FakeBackend(json.dumps({**LESSON, "concept": "   "})), sample_syllabus, sem, course, unit)
    blank_unit = type(unit)(label="Unit X", title="", topics=[])
    q = offline_quiz(sem, course, blank_unit, n=3)
    assert all(item.question and item.points[0].mock_keywords for item in q.questions)
