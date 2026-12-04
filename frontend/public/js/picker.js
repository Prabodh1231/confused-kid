// Semester -> course -> unit -> topic picker for a syllabus (used by the Syllabus and Quiz screens).
import { html } from "./html.js";
import { store } from "./store.js";

/** A valid pick for ``syl``, keeping as much of the previous pick as still exists. */
export function validPick(syl, prev = store.picks[syl.id] || {}) {
  const sem = syl.semesters.find((s) => s.label === prev.semester) || syl.semesters[0];
  const course = sem.courses.find((c) => c.display === prev.course) || sem.courses[0];
  const unit = course.units.find((u) => u.name === prev.unit) || course.units[0];
  const topic = unit.topics.includes(prev.topic) ? prev.topic : "";
  const pick = { semester: sem.label, course: course.display, unit: unit.name, topic };
  store.picks[syl.id] = pick;
  return { pick, sem, course, unit };
}

const select = (name, label, options, value, help = "") => html`
  <label class="flex flex-col gap-1.5 w-full min-w-0">
    <span class="field-label">${label}</span>
    <select name="${name}" class="field">
      ${options.map((o) => html`<option value="${o.value}" ${o.value === value ? "selected" : ""}>${o.label}</option>`)}
    </select>
    ${help ? html`<span class="field-help">${help}</span>` : ""}
  </label>`;

export function pickerFields(syl) {
  const { pick, sem, course, unit } = validPick(syl);
  const opts = (xs) => xs.map((v) => ({ value: v, label: v }));
  return html`
    <div class="grid grid-cols-1 md:grid-cols-2 gap-gutter-md" data-picker>
      ${select("semester", "Semester", opts(syl.semesters.map((s) => s.label)), pick.semester)}
      ${select("course", "Course", opts(sem.courses.map((c) => c.display)), pick.course)}
      ${select("unit", "Unit", opts(course.units.map((u) => u.name)), pick.unit,
        `${unit.topics.length} topic${unit.topics.length === 1 ? "" : "s"} in this unit`)}
      ${select("topic", "Topic", [{ value: "", label: "Any topic in this unit" }, ...opts(unit.topics)], pick.topic)}
    </div>`;
}

/** Re-render the picker when a choice changes the options below it. */
export function bindPicker(root, syl, onChange) {
  root.querySelectorAll("[data-picker] select").forEach((sel) => {
    sel.addEventListener("change", () => {
      const p = { ...store.picks[syl.id], [sel.name]: sel.value };
      if (sel.name === "semester") Object.assign(p, { course: "", unit: "", topic: "" });
      if (sel.name === "course") Object.assign(p, { unit: "", topic: "" });
      if (sel.name === "unit") p.topic = "";
      store.picks[syl.id] = p;
      validPick(syl, p);
      onChange();
    });
  });
}

/** The unit currently picked, with its context string (matches saved lessons and quizzes). */
export function pickedUnit(syl) {
  const { pick, unit } = validPick(syl);
  return { pick, unit, context: unit.context };
}
