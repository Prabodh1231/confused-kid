"""Syllabus model (semester -> course -> unit -> topics), an offline text parser, and storage.

The rule-based parser handles the usual university layouts ("SEMESTER III", "Course Code: CS301",
"UNIT II (8 Hours)", "Module 3:", "Unit-1: Title - topic, topic"). Real syllabi vary a lot, so
the app always shows the result in an editable table, and can re-read the text with an AI model.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .bank import BankError, parse_misconception
from .quiz import quiz_from_dict

DEFAULT_STORE = Path(__file__).resolve().parent.parent / "data" / "syllabi"


class SyllabusImportError(ValueError):
    """An uploaded .json file isn't a usable syllabus export. The message is shown to the user."""


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _dicts(value) -> list[dict]:
    """The objects in a JSON list. Anything else (a hand-edited or damaged file) is ignored."""
    return [x for x in _list(value) if isinstance(x, dict)]


def _replayable(parse, raw: dict) -> bool:
    try:
        parse(raw)
    except (BankError, KeyError, ValueError, TypeError, AttributeError):
        return False
    return True


@dataclass
class Unit:
    label: str                 # "Unit II"
    title: str                 # "Stacks and Queues"
    topics: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{self.label}: {self.title}" if self.title else self.label


@dataclass
class Course:
    name: str
    code: str = ""
    units: list[Unit] = field(default_factory=list)

    @property
    def display(self) -> str:
        return f"{self.code} {self.name}".strip()


@dataclass
class Semester:
    label: str                 # "Semester III"
    courses: list[Course] = field(default_factory=list)


@dataclass
class Syllabus:
    title: str
    semesters: list[Semester] = field(default_factory=list)
    source: str = ""           # file name or "pasted text"
    id: str = ""
    lessons: list[dict] = field(default_factory=list)   # AI-generated misconceptions (cached)
    quizzes: list[dict] = field(default_factory=list)   # generated quizzes (cached)

    def __post_init__(self):
        if not self.id:
            self.id = slugify(self.title) or "syllabus"

    # ---------------------------------------------------------------- navigation
    def semester(self, label: str) -> Semester:
        return next(s for s in self.semesters if s.label == label)

    def course(self, semester: str, course: str) -> Course:
        return next(c for c in self.semester(semester).courses if c.display == course)

    def unit(self, semester: str, course: str, unit: str) -> Unit:
        return next(u for u in self.course(semester, course).units if u.name == unit)

    @property
    def counts(self) -> tuple[int, int, int, int]:
        courses = [c for s in self.semesters for c in s.courses]
        units = [u for c in courses for u in c.units]
        return len(self.semesters), len(courses), len(units), sum(len(u.topics) for u in units)

    # ---------------------------------------------------------------- (de)serialization
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Syllabus":
        """Build from a dict, skipping parts of the wrong type. Raises TypeError if ``d`` isn't a dict."""
        if not isinstance(d, dict):
            raise TypeError(f"A syllabus must be a JSON object, not {type(d).__name__}.")
        sems = []
        for s in _dicts(d.get("semesters")):
            courses = []
            for c in _dicts(s.get("courses")):
                units = [Unit(label=_text(u.get("label")) or f"Unit {i + 1}", title=_text(u.get("title")),
                              topics=[_text(t) for t in _list(u.get("topics")) if _text(t)])
                         for i, u in enumerate(_dicts(c.get("units")))]
                courses.append(Course(name=_text(c.get("name")) or "Course", code=_text(c.get("code")), units=units))
            sems.append(Semester(label=_text(s.get("label")) or "Semester", courses=courses))
        return cls(title=_text(d.get("title")) or "My syllabus", semesters=sems,
                   source=_text(d.get("source")), id=_text(d.get("id")),
                   lessons=_dicts(d.get("lessons")), quizzes=_dicts(d.get("quizzes")))

    def tidy(self) -> None:
        """Drop empty semesters and courses, and saved lessons or quizzes that can't be replayed.

        Exports can be hand-edited, so imports and files on disk go through this before the app uses them.
        """
        for s in self.semesters:
            s.courses = [c for c in s.courses if c.units]
        self.semesters = [s for s in self.semesters if s.courses]
        self.lessons = [x for x in self.lessons if _replayable(parse_misconception, x)]
        self.quizzes = [x for x in self.quizzes if _replayable(quiz_from_dict, x)]

    # ---------------------------------------------------------------- editable table
    def to_rows(self) -> list[dict]:
        rows = []
        for s in self.semesters:
            for c in s.courses:
                for u in c.units:
                    rows.append({"Semester": s.label, "Course code": c.code, "Course": c.name,
                                 "Unit": u.label, "Unit title": u.title, "Topics": "; ".join(u.topics)})
        return rows

    @classmethod
    def from_rows(cls, rows: list[dict], title: str, source: str = "", keep: "Syllabus | None" = None) -> "Syllabus":
        sems: dict[str, dict[tuple[str, str], list[Unit]]] = {}
        for r in rows:
            sem = str(r.get("Semester") or "").strip() or "Semester"
            course = str(r.get("Course") or "").strip()
            unit = str(r.get("Unit") or "").strip()
            if not course and not unit:
                continue                      # blank row from the editor
            key = (str(r.get("Course code") or "").strip(), course or "Course")
            topics = [t.strip() for t in re.split(r"[;\n]", str(r.get("Topics") or "")) if t.strip()]
            sems.setdefault(sem, {}).setdefault(key, []).append(
                Unit(label=unit or "Unit", title=str(r.get("Unit title") or "").strip(), topics=topics))
        semesters = [Semester(label=s, courses=[Course(name=n, code=c, units=_dedup_units(us))
                                                for (c, n), us in cs.items()])
                     for s, cs in sems.items()]
        syl = cls(title=title, semesters=semesters, source=source)
        if keep is not None:
            syl.id, syl.lessons, syl.quizzes = keep.id, keep.lessons, keep.quizzes
        return syl


def _dedup_units(units: list[Unit]) -> list[Unit]:
    """Ensure unit names within a course are unique so every unit stays selectable."""
    seen: set[str] = set()
    for u in units:
        if u.name in seen:
            base, k = u.label, 2
            u.label = f"{base} ({k})"
            while u.name in seen:
                k += 1
                u.label = f"{base} ({k})"
        seen.add(u.name)
    return units


def unique_syllabus_id(title: str, existing: set[str] | dict[str, object]) -> str:
    """A slug id for ``title`` that is new and also saves to a new file name.

    Ids become file names through :func:`slugify`, which caps them at 60 characters, so the base is
    shortened enough to keep a "-2" style suffix, and existing ids are compared by their file names.
    """
    taken = set(existing) | {slugify(i) for i in existing}
    base = slugify(title) or "syllabus"
    if base not in taken:
        return base
    base = base[:54].rstrip("-") or "syllabus"
    k = 2
    while f"{base}-{k}" in taken:
        k += 1
    return f"{base}-{k}"


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def syllabus_from_export(data: bytes, taken: Iterable[str] = ()) -> tuple[Syllabus, int]:
    """Read a .json export from this app (possibly hand-edited). Raises SyllabusImportError.

    The syllabus gets a new id that isn't in ``taken``, so importing never replaces a saved syllabus.
    Saved lessons and quizzes that can't be replayed are dropped; the count comes back with it.
    """
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise SyllabusImportError("That file isn't valid JSON, so it can't be imported.") from e
    if not isinstance(raw, dict):
        raise SyllabusImportError("That JSON file isn't a Confused Kid syllabus export.")
    syl = Syllabus.from_dict(raw)
    syl.tidy()
    dropped = (len(_list(raw.get("lessons"))) + len(_list(raw.get("quizzes")))
               - len(syl.lessons) - len(syl.quizzes))
    if not syl.semesters:
        raise SyllabusImportError("That JSON file has no units in it, so there's nothing to study. "
                                  "Use a syllabus exported from this app, or upload the syllabus itself.")
    syl.id = unique_syllabus_id(syl.title, set(taken))
    return syl, dropped


# ==================================================================== offline parser
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10,
          "xi": 11, "xii": 12}
_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
            "eighth": 8, "ninth": 9, "tenth": 10}
_NUM = r"(?:[ivxlc]{1,5}|\d{1,2}|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)"

_SEM_RE = re.compile(rf"^\W*(?:semester|sem)\.?\s*[-–:]?\s*(?P<n>{_NUM})\b(?P<rest>.*)$", re.I)
_SEM_RE2 = re.compile(rf"^\W*(?P<n>{_NUM})(?:st|nd|rd|th)?\s+semester\b(?P<rest>.*)$", re.I)
_UNIT_RE = re.compile(rf"^\W*(?P<kind>unit|module|chapter|block)\s*[-–:.]?\s*(?P<n>{_NUM})\b\W*?(?P<rest>.*)$", re.I)
_CODE = r"[A-Z]{2,6}[-\s]?\d{3,4}[A-Z]?"
_COURSE_KV = re.compile(r"(?:course|subject|paper)\s*(?:title|name)\s*[:\-–]\s*(?P<name>[^|\t]+?)(?:\s{2,}|\t|\||$|L\s*-\s*T\s*-\s*P|credits)", re.I)
_CODE_KV = re.compile(rf"(?:course|subject|paper)\s*code\s*[:\-–]\s*(?P<code>{_CODE})", re.I)
_CODE_LINE = re.compile(rf"^\W*(?P<code>{_CODE})\s*[:\-–|.]?\s*(?P<name>[A-Za-z][A-Za-z0-9&,()/' .+-]{{2,80}}?)\s*(?:\(|\||(?i:l\s*-\s*t|credits)|$)")
_STOP_RE = re.compile(r"^\W*(text\s*books?|reference\s*books?|references|suggested\s*readings?|course\s*outcomes?|"
                      r"learning\s*outcomes?|list\s*of\s*(experiments|practicals)|practicals?|lab(oratory)?\s*(work|experiments)?|"
                      r"evaluation|assessment|total\s*(hours|lectures)|web\s*resources|e-?resources|mode\s*of\s*evaluation)\b", re.I)
_HOURS_RE = re.compile(r"\(?\b\d{1,2}\s*(?:hours?|hrs?\.?|lectures?|periods?|l)\b\)?|\[\s*\d{1,2}\s*(?:hours?|hrs?)?\s*\]", re.I)
_NOISE_RE = re.compile(r"^(l\s*-\s*t\s*-\s*p|credits?|contact hours|max(imum)? marks|cie|see|exam duration)\b", re.I)


def _num(token: str) -> int | None:
    t = token.lower()
    if t.isdigit():
        return int(t)
    return _ROMAN.get(t) or _ORDINAL.get(t)


def _roman(n: int) -> str:
    vals = [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, r in vals:
        while n >= v:
            out, n = out + r, n - v
    return out


def _split_topics(text: str) -> list[str]:
    text = _HOURS_RE.sub(" ", text)
    parts = re.split(r"[;••●▪]|,(?![^()]*\))|\s[-–]\s|\.\s+(?=[A-Z])|\n", text)
    topics = []
    for p in parts:
        p = re.sub(r"^\W*(\d+[.)]\s*)?", "", p).strip(" .:-–\t")
        p = re.sub(r"\s+", " ", p)
        if 2 <= len(p) <= 120 and re.search(r"[A-Za-z]", p) and not _NOISE_RE.match(p):
            topics.append(p)
    seen, out = set(), []
    for t in topics:
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def parse_syllabus_text(text: str, title: str = "", source: str = "") -> Syllabus:
    """Best-effort structure from plain syllabus text. Never raises; may return no units."""
    lines = [ln.rstrip() for ln in text.replace("\r", "\n").split("\n")]
    semesters: list[Semester] = []
    sem: Semester | None = None
    course: Course | None = None
    unit: Unit | None = None
    unit_text: list[str] = []
    stopped = False
    doc_title = title

    def flush_unit():
        nonlocal unit, unit_text
        if unit is not None:
            body = " \n".join(unit_text)
            if not unit.title:
                # "Introduction: ADTs, arrays" -> title "Introduction", topics after the colon
                m = re.match(r"^\s*([^:]{3,60}):\s*(.+)$", body, re.S)
                if m:
                    unit.title, body = m.group(1).strip(), m.group(2)
            unit.topics = _split_topics(body)
            if not unit.title and unit.topics:
                unit.title = unit.topics[0][:60]
            ensure_course().units.append(unit)
        unit, unit_text = None, []

    def ensure_sem() -> Semester:
        nonlocal sem
        if sem is None:
            sem = Semester(label="Semester")
            semesters.append(sem)
        return sem

    def ensure_course() -> Course:
        nonlocal course
        if course is None:
            course = Course(name=doc_title or "My course")
            ensure_sem().courses.append(course)
        return course

    def start_course(name: str, code: str = ""):
        nonlocal course
        flush_unit()
        name = re.sub(r"\s+", " ", name).strip(" :-–|")
        if course is not None and not course.units and (not course.code or not code or course.code == code):
            course.name, course.code = name or course.name, code or course.code   # same course, more detail
        else:
            course = Course(name=name or "Course", code=code)
            ensure_sem().courses.append(course)

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if not doc_title and len(line) < 120:
            doc_title = line.strip(" :-–")
        m = _SEM_RE.match(line) or _SEM_RE2.match(line)
        if m and len(line) < 80 and _num(m.group("n")):
            flush_unit()
            n = _num(m.group("n"))
            sem = Semester(label=f"Semester {_roman(n)}")
            semesters.append(sem)
            course, stopped = None, False
            continue
        code_kv, name_kv = _CODE_KV.search(line), _COURSE_KV.search(line)
        if code_kv or name_kv:
            start_course(name_kv.group("name") if name_kv else (course.name if course and not course.units else ""),
                         code_kv.group("code").replace(" ", "") if code_kv else "")
            stopped = False
            continue
        m = _UNIT_RE.match(line)
        if m and _num(m.group("n")):
            flush_unit()
            stopped = False
            rest = _HOURS_RE.sub(" ", m.group("rest")).strip(" :-–.)\t")
            n = _num(m.group("n"))
            unit = Unit(label=f"{m.group('kind').capitalize()} {_roman(n)}", title="")
            tm = re.match(r"^([^:–]{3,70}?)\s*[:–]\s*(.+)$", rest) or re.match(r"^([^-]{3,70}?)\s+-\s+(.+)$", rest)
            if tm:
                unit.title, rest = tm.group(1).strip(), tm.group(2)
                unit_text = [rest]
            elif rest and len(rest) <= 70 and "," not in rest:
                unit.title = rest
            elif rest:
                unit_text = [rest]
            continue
        if _STOP_RE.match(line):
            flush_unit()
            stopped = True
            continue
        cm = _CODE_LINE.match(line)
        if cm and unit is None and len(line) < 110:
            start_course(cm.group("name"), cm.group("code").replace(" ", ""))
            stopped = False
            continue
        if unit is not None and not stopped:
            unit_text.append(line)
    flush_unit()

    # Drop empty containers.
    for s in semesters:
        s.courses = [c for c in s.courses if c.units]
    semesters = [s for s in semesters if s.courses]
    return Syllabus(title=title or doc_title or "My syllabus", semesters=semesters, source=source)


# ==================================================================== storage
class SyllabusStore:
    """Saves syllabi (and their generated lessons) as JSON files on disk.

    Everyone using the same server shares this folder, so use :class:`SessionStore` for a public deployment.
    """

    persistent = True

    def __init__(self, root: Path = DEFAULT_STORE):
        self.root = Path(root)

    def _path(self, syl_id: str) -> Path:
        return self.root / f"{slugify(syl_id) or 'syllabus'}.json"

    def save(self, syl: Syllabus) -> None:
        """Write the syllabus to disk. Raises OSError if it can't (read-only hosting, full disk).

        It goes to a temporary file first, so a failed save leaves any earlier copy intact.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        target = self._path(syl.id)
        tmp = target.with_name(target.name + ".tmp")
        try:
            tmp.write_text(json.dumps(syl.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, target)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise

    def load_all(self) -> list[Syllabus]:
        """Every saved syllabus that has units. Damaged files are skipped, not raised."""
        out = []
        if self.root.is_dir():
            for p in sorted(self.root.glob("*.json")):
                try:
                    syl = Syllabus.from_dict(json.loads(p.read_text(encoding="utf-8")))
                except (OSError, ValueError, TypeError, AttributeError):
                    continue
                syl.tidy()
                if syl.semesters:
                    out.append(syl)
        return out

    def ids(self) -> set[str]:
        """File names in use, including ones saved by other visitors since this session loaded."""
        try:
            return {p.stem for p in self.root.glob("*.json")} if self.root.is_dir() else set()
        except OSError:
            return set()

    def delete(self, syl_id: str) -> None:
        """Remove the syllabus's file (found by name, or by the id inside it). Raises OSError if it can't."""
        target = self._path(syl_id)
        if target.exists():
            target.unlink(missing_ok=True)
            return
        if self.root.is_dir():
            for p in self.root.glob("*.json"):
                try:
                    found = json.loads(p.read_text(encoding="utf-8")).get("id") == syl_id
                except (OSError, ValueError, TypeError, AttributeError):
                    continue          # an unreadable file can't be checked; it isn't this one as far as we know
                if found:
                    p.unlink(missing_ok=True)


class SessionStore:
    """Writes nothing to disk: syllabi live only in the visitor's browser session (they can Export a copy).

    For public deployments, where a shared folder would show every visitor's uploads to everyone else.
    """

    persistent = False

    def save(self, syl: Syllabus) -> None:
        pass

    def load_all(self) -> list[Syllabus]:
        return []

    def ids(self) -> set[str]:
        return set()

    def delete(self, syl_id: str) -> None:
        pass


STORAGE_MODES = ("disk", "session")


def store_from_env(env) -> SyllabusStore | SessionStore:
    """CK_SYLLABUS_STORAGE=session keeps uploads private to each visitor; the default "disk" saves them
    to CK_SYLLABUS_DIR (data/syllabi/), shared by everyone who uses this server."""
    if (env.get("CK_SYLLABUS_STORAGE") or "disk").strip().lower() == "session":
        return SessionStore()
    return SyllabusStore(Path(env.get("CK_SYLLABUS_DIR") or DEFAULT_STORE))
