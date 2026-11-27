from confused_kid.syllabus import SessionStore, Syllabus, SyllabusStore, parse_syllabus_text, store_from_env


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
