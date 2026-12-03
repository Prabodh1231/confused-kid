import json

import pytest

from confused_kid.bank import misconception_to_dict
from confused_kid.generate import offline_quiz
from confused_kid.quiz import quiz_to_dict
from confused_kid.syllabus import (SessionStore, Syllabus, SyllabusImportError, SyllabusStore, parse_syllabus_text,
                                   store_from_env, syllabus_from_export, unique_syllabus_id)


def test_store_from_env_picks_session_or_disk(tmp_path, sample_syllabus):
    session = store_from_env({"CK_SYLLABUS_STORAGE": "session", "CK_SYLLABUS_DIR": str(tmp_path)})
    assert isinstance(session, SessionStore) and not session.persistent
    session.save(sample_syllabus)
    assert session.load_all() == [] and not list(tmp_path.iterdir())
    disk = store_from_env({"CK_SYLLABUS_DIR": str(tmp_path)})
    assert isinstance(disk, SyllabusStore) and disk.persistent and disk.root == tmp_path


def test_sample_parses_into_semesters_courses_units(sample_syllabus):
    s = sample_syllabus
    assert s.counts[:3] == (2, 4, 18)
    assert [x.label for x in s.semesters] == ["Semester III", "Semester IV"]
    courses = {c.code: c for sem in s.semesters for c in sem.courses}
    assert set(courses) == {"CS301", "CS302", "CS401", "CS402"}
    assert courses["CS301"].name == "Data Structures"
    assert courses["CS401"].name == "Operating Systems"           # code and title on separate lines
    u2 = courses["CS301"].units[1]
    assert (u2.label, u2.title) == ("Unit II", "Stacks and Queues")
    assert "infix to postfix conversion" in u2.topics
    assert not any("Hours" in t for c in courses.values() for u in c.units for t in u.topics)
    assert not any("Thareja" in t for u in courses["CS301"].units for t in u.topics)   # textbooks ignored
    os_units = courses["CS401"].units
    assert os_units[0].label == "Module I" and "Semaphores and mutex locks" in os_units[2].topics   # bullets
    dld = courses["CS302"].units[1]
    assert dld.title == "Boolean Algebra" and "Karnaugh maps" in dld.topics                  # "Unit-2: X - a; b"


def test_minimal_text_without_semester_or_code():
    text = "Physics 101\nUnit 1: Kinematics, displacement, velocity, acceleration\nUnit 2: Forces, Newton's laws, friction"
    s = parse_syllabus_text(text)
    assert s.counts[:3] == (1, 1, 2)
    unit = s.semesters[0].courses[0].units[0]
    assert unit.title == "Kinematics" and "velocity" in unit.topics


def test_text_with_no_units_gives_empty_syllabus():
    assert parse_syllabus_text("Just some notes about nothing in particular.").semesters == []


def test_navigation_helpers(sample_syllabus):
    s = sample_syllabus
    u = s.unit("Semester III", "CS301 Data Structures", "Unit IV: Trees")
    assert "binary search trees" in u.topics


def test_rows_round_trip_keeps_structure_and_generated_content(sample_syllabus):
    s = sample_syllabus
    s.lessons.append({"id": "x"})
    rows = s.to_rows()
    assert len(rows) == 18 and rows[0]["Topics"].count(";") >= 2
    rows.append({"Semester": "", "Course": "", "Unit": "", "Topics": ""})        # blank editor row
    rows[0]["Topics"] += "; extra topic"
    again = Syllabus.from_rows(rows, title="Sample", keep=s)
    assert again.counts[:3] == (2, 4, 18)
    assert again.lessons == [{"id": "x"}] and again.id == s.id
    assert "extra topic" in again.semesters[0].courses[0].units[0].topics


def test_from_dict_tolerates_missing_fields():
    s = Syllabus.from_dict({"title": "", "semesters": [{"courses": [{"units": [{"topics": ["a", " ", "b"]}]}]}]})
    unit = s.semesters[0].courses[0].units[0]
    assert s.title == "My syllabus" and unit.label == "Unit 1" and unit.topics == ["a", "b"]


def test_store_save_load_delete(tmp_path, sample_syllabus):
    store = SyllabusStore(tmp_path)
    store.save(sample_syllabus)
    (tmp_path / "broken.json").write_text("{not json")
    loaded = store.load_all()
    assert [x.title for x in loaded] == ["Sample"] and loaded[0].counts == sample_syllabus.counts
    store.delete(sample_syllabus.id)
    assert store.load_all() == []


def test_code_line_ignores_lowercase_prose_and_dedups_units(tmp_path):
    text = "See 101 - read the handbook before class.\nUnit 1: Sets, logic\n"
    s = parse_syllabus_text(text, title="Discrete Math")
    assert s.semesters[0].courses[0].code == ""

    dup = Syllabus.from_rows([
        {"Semester": "Sem I", "Course code": "CS101", "Course": "Intro", "Unit": "Unit I",
         "Unit title": "Basics", "Topics": "a"},
        {"Semester": "Sem I", "Course code": "CS101", "Course": "Intro", "Unit": "Unit I",
         "Unit title": "Basics", "Topics": "b"},
    ], title="Dup")
    names = [u.name for u in dup.semesters[0].courses[0].units]
    assert names == ["Unit I: Basics", "Unit I (2): Basics"]

    assert unique_syllabus_id("My syllabus", {"my-syllabus"}) == "my-syllabus-2"
    assert unique_syllabus_id("My syllabus", {"My Syllabus"}) == "my-syllabus-2"   # same file name

    store = SyllabusStore(tmp_path)
    (tmp_path / "different-filename.json").write_text('{"id": "custom-id", "title": "T", "semesters": []}',
                                                     encoding="utf-8")
    store.delete("custom-id")
    assert not list(tmp_path.glob("*.json"))


def test_long_titles_get_distinct_files(tmp_path):
    title = "Bachelor of Technology Computer Science and Engineering Second Year Syllabus 2024"
    store, ids = SyllabusStore(tmp_path), {}
    for n in (1, 2, 3):
        s = Syllabus.from_rows([{"Semester": "S1", "Course": "C", "Unit": "U1", "Unit title": f"t{n}"}], title=title)
        s.id = unique_syllabus_id(s.title, ids)
        ids[s.id] = s
        store.save(s)
    assert len(list(tmp_path.glob("*.json"))) == 3
    store.delete(list(ids)[1])
    assert sorted(x.semesters[0].courses[0].units[0].title for x in store.load_all()) == ["t1", "t3"]


# ---------------------------------------------------------------- .json import
def _export(syl: Syllabus, **changes) -> bytes:
    return json.dumps({**syl.to_dict(), **changes}).encode("utf-8")


@pytest.mark.parametrize("data", [b"{not json", b"\xff\xfe\x00", b"[1, 2]", b'"text"',
                                  b'{"title": "T", "semesters": []}',
                                  b'{"title": "T", "semesters": [{"courses": [{"name": "C", "units": []}]}]}',
                                  b'{"title": "T", "semesters": "Semester I"}'])
def test_import_rejects_files_with_nothing_to_study(data):
    with pytest.raises(SyllabusImportError):
        syllabus_from_export(data)


def test_import_never_replaces_a_saved_syllabus(tmp_path, sample_syllabus):
    store = SyllabusStore(tmp_path)
    store.save(sample_syllabus)
    other = Syllabus.from_rows([{"Semester": "S1", "Course": "Other", "Unit": "U1"}], title="Sample")
    imported, dropped = syllabus_from_export(_export(other, id=sample_syllabus.id), store.ids())
    assert imported.id != sample_syllabus.id and dropped == 0
    store.save(imported)
    assert sorted(s.counts[:3] for s in store.load_all()) == [(1, 1, 1), sample_syllabus.counts[:3]]


def test_import_cleans_bad_types_and_keeps_replayable_lessons(sample_syllabus, bank):
    sem = sample_syllabus.semesters[0]
    course = sem.courses[0]
    lesson = misconception_to_dict(bank.get("phys_heavier_falls_faster"))
    quiz = quiz_to_dict(offline_quiz(sem.label, course, course.units[0]))
    raw = sample_syllabus.to_dict()
    raw["semesters"][0]["courses"][0]["units"][0]["topics"] = "not a list"
    raw["semesters"].append("not a semester")
    raw.update(id=123, source=None, lessons=[lesson, "oops", {"concept": "no fields"}],
               quizzes=[quiz, {"questions": 5}, 7])
    syl, dropped = syllabus_from_export(json.dumps(raw).encode("utf-8-sig"), {"sample"})
    assert syl.id == "sample-2" and syl.source == "" and dropped == 4
    assert syl.lessons == [lesson] and syl.quizzes == [quiz]
    assert syl.semesters[0].courses[0].units[0].topics == []
    assert len(syl.semesters) == len(sample_syllabus.semesters)


def test_load_all_skips_files_without_units_and_drops_broken_lessons(tmp_path, sample_syllabus):
    store = SyllabusStore(tmp_path)
    sample_syllabus.lessons = ["oops", {"concept": "no fields"}]
    store.save(sample_syllabus)
    (tmp_path / "empty.json").write_text('{"id": "empty", "title": "T", "semesters": []}', encoding="utf-8")
    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    loaded = store.load_all()
    assert [s.id for s in loaded] == [sample_syllabus.id] and loaded[0].lessons == []
    assert store.ids() == {"empty", "list", sample_syllabus.id}
    assert SessionStore().ids() == set()


# ---------------------------------------------------------------- storage failures
def test_store_save_failure_raises_and_keeps_the_earlier_copy(tmp_path, sample_syllabus, monkeypatch):
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("x", encoding="utf-8")
    with pytest.raises(OSError):
        SyllabusStore(blocked).save(sample_syllabus)            # e.g. read-only hosting

    store = SyllabusStore(tmp_path / "store")
    store.save(sample_syllabus)
    saved = tmp_path / "store" / f"{sample_syllabus.id}.json"
    before = saved.read_bytes()

    def fail(*args):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("confused_kid.syllabus.os.replace", fail)
    sample_syllabus.title = "Changed"
    with pytest.raises(PermissionError):
        store.save(sample_syllabus)
    assert saved.read_bytes() == before
    assert [p.name for p in saved.parent.iterdir()] == [saved.name]     # no temp file left behind


def test_store_delete_failure_raises(tmp_path):
    (tmp_path / "stuck.json").mkdir()                           # a folder can't be removed like a file
    with pytest.raises(OSError):
        SyllabusStore(tmp_path).delete("stuck")
