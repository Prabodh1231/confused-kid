"""The offline keyword judge: negation, restated misconceptions, and honest labels in the UI."""

from dataclasses import replace

from confused_kid import chat_ui as ui
from confused_kid.engine import TeachingSession
from confused_kid.mock import MockJudge, MockStudent, asserted, restates_misconception
from confused_kid.quiz import QuizGapMap

TEACH = [
    "Actually if you drop a bowling ball and a marble together they hit the ground at the same time, "
    "gravity makes them speed up at the same rate.",
    "Yes gravity pulls harder on the bowling ball, but it also has more inertia, so it needs more force to "
    "speed up. The bigger pull and the bigger mass cancel out.",
    "The feather is slow because of air resistance, not because it is light. Astronauts dropped a hammer and a "
    "feather on the Moon where there is no air and they landed together.",
]


def _lesson(m, last: str) -> TeachingSession:
    s = TeachingSession(m, MockStudent(), MockJudge())
    for msg in [*TEACH, last]:
        s.teach(msg)
    return s


def test_negated_or_dismissed_keywords_do_not_count():
    assert not asserted("air resistance does not matter for that", "air resistance")
    assert not asserted("it's not air resistance", "air resistance")
    assert asserted("the feather is slow because of air resistance, not because it is light", "air resistance")
    assert asserted("without air resistance they land together", "air resistance")


def test_restated_misconception_is_caught_unless_negated_or_reported(falling):
    assert restates_misconception("right, the heavy one always wins because it is heavier", falling)
    assert not restates_misconception("lots of people think heavier objects fall faster, but they don't", falling)
    assert not restates_misconception("it's not true that heavier objects fall faster", falling)


def test_wrong_answer_to_the_check_question_keeps_the_lesson_open(falling):
    s = _lesson(falling, "Right, on Earth the heavy one always wins because it is heavier, "
                         "air resistance does not matter for that.")
    assert s.meter == 50 and s.is_active
    assert "not_resolved" in s.turns[-2].events


def test_keyword_confirmations_are_labelled_as_offline_checks(falling):
    s = _lesson(falling, "No, on Earth a bowling ball and a marble still land at the same time, because air "
                         "resistance is tiny for both of them.")
    assert s.end_reason == "understood"
    assert all(t.verdict.source == "keyword" for t in s.turns if t.verdict is not None)
    gm = s.gap_map()
    assert gm.keyword_confirmations == 2
    assert "keyword check" in gm.headline and "fixed" not in gm.headline
    html = ui.conversation_html(s, None, show_judge=False)
    assert "Offline keyword check passed" in html and "The judge confirmed" not in html


def test_offline_quiz_is_not_called_exam_ready():
    gm = QuizGapMap(title="Unit I", course="CS301", context="x", end_reason="quiz_done", meter=100, correct=2,
                    total=2, items=[], weak_topics=[], not_reached=[], timeline=[], stats={}, teacher_turns=2,
                    keyword_graded=2)
    assert "keyword check" in gm.headline and "exam-ready" not in gm.headline


def test_syllabus_lessons_flag_the_ai_written_answer_key(falling):
    assert "AI-generated" not in TeachingSession(falling, MockStudent(), MockJudge()).intro_chip
    s = TeachingSession(replace(falling, source="syllabus", persona="classmate"), MockStudent(), MockJudge())
    assert "AI-generated" in s.intro_chip
    s.end()
    gm = s.gap_map()
    assert gm.ai_generated and "AI-generated" in gm.to_markdown()
    assert "AI-generated: check it against your course notes" in ui.gap_map_html(gm, "Sam", None)


def test_asserted_respects_word_boundaries():
    assert not asserted("i am confused about this", "used")
    assert not asserted("try 120 divided by 2", "12")
    assert not asserted("think about it twice", "ice")
    assert not asserted("force equals mass times acceleration", "accelerate")
    assert asserted("they accelerate at the same rate", "accelerate")


def test_asserted_accepts_plurals_and_inflections():
    assert asserted("stacks are lifo and queues are fifo", "stack")
    assert asserted("stacks are lifo and queues are fifo", "queue")
    assert asserted("you can add trailing zeros", "trailing zero")
    assert asserted("the earth is tilted", "tilt")
    assert asserted("the car accelerated", "accelerate")
    assert not asserted("12345 is big", "12")                # digits never take a suffix
    assert not asserted("a stackoverflow post", "stack")      # a longer word, not an inflection
    assert not asserted("it's not stacks", "stack")           # still negated


def test_force_lesson_credits_acceleration(bank):
    m = bank.get("phys_force_keeps_moving")
    kp = next(k for k in m.key_points if k.id == "force_changes_motion")
    assert any(asserted("a force is what causes acceleration", k) for k in kp.mock_keywords)


def test_offline_quiz_credits_plural_topic_words():
    from confused_kid.generate import offline_quiz
    from confused_kid.quiz import QuizSession
    from confused_kid.syllabus import Course, Unit

    unit = Unit("Unit II", "Stacks and Queues", ["Stacks", "Queues"])
    quiz = offline_quiz("Sem III", Course("Data Structures", "CS301", [unit]), unit, n=3)
    s = QuizSession(quiz, MockStudent(), MockJudge())
    s.teach("Stacks are used because they let you undo actions in the order they happened, last in first out.")
    assert s.correct == 1


def test_check_question_still_required_after_clarify_detour(falling):
    s = TeachingSession(falling, MockStudent(), MockJudge())
    for msg in TEACH:
        s.teach(msg)
    assert s.meter == 50 and s.turns[-1].mode == "check"
    s.teach("ok")                                        # triggers clarify, not a check answer
    assert s.turns[-1].mode == "clarify"
    s.teach("Just think about what I explained to you earlier please.")
    assert s.meter == 50 and s.is_active                 # still hasn't answered the check doubt
    s.teach("No, on Earth air resistance is what slows the feather.")
    assert s.meter == 100 and s.end_reason == "understood"
