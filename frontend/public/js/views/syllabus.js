// Syllabus (Stitch: syllabus): upload or paste a syllabus, review what was found, study a unit.
import { api } from "../api.js";
import { html, mount } from "../html.js";
import { bindPicker, pickedUnit, pickerFields } from "../picker.js";
import { refresh, store } from "../store.js";
import { appBar, banner, countBadge, icon, page, sectionHead, setBusy, subjectIcon, toast } from "../ui.js";
import { providerAlert } from "./dashboard.js";
import { loadSyllabus, replay, savedFor, startStudy } from "./quiz.js";

const COLUMNS = [
  ["Semester", "Semester I", "w-32"], ["Course code", "CS301", "w-28"], ["Course", "Data Structures", "w-48"],
  ["Unit", "Unit I", "w-28"], ["Unit title", "Stacks and queues", "w-48"], ["Topics", "Topic one; topic two", "min-w-[16rem]"],
];
const blankRow = () => Object.fromEntries(COLUMNS.map(([k]) => [k, ""]));
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const enc = encodeURIComponent;

let chosenFile = null;

function addCard(s) {
  const types = s.upload.types.map((t) => `.${t}`).join(",");
  return html`
    <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg" data-add>
      <div class="flex flex-col gap-1">
        <h3 class="font-headline text-headline-md text-ink">Add a syllabus</h3>
        <p class="font-body text-body-md text-ink-2">It's split into semester → course → unit → topics, and you check the result before saving.</p>
      </div>
      <label class="flex flex-col gap-1.5 max-w-md">
        <span class="field-label">Name <span class="font-body text-ink-2">(optional)</span></span>
        <input type="text" name="title" maxlength="200" class="field" placeholder="e.g. B.Tech CSE, 2nd year">
        <span class="field-help">Used to name the syllabus in your list</span>
      </label>
      <label for="syl-file" data-drop
        class="bg-surface-2 border-2 border-dashed border-line rounded-lg p-8 flex flex-col items-center justify-center gap-3 text-center cursor-pointer hover:border-primary transition-colors duration-state-change">
        <span class="w-12 h-12 rounded-full bg-surface border border-line flex items-center justify-center text-ink-2">${icon("cloud_upload", "text-[24px]")}</span>
        <span class="font-title text-title-md text-ink">Drop your syllabus here, or <span class="text-on-primary-soft underline">browse files</span></span>
        <span class="font-body text-body-md text-ink-2">PDF, Word (.docx), text, or a photo · a .json export re-imports a saved syllabus · up to ${s.upload.max_mb} MB</span>
        <span data-file class="empty:hidden"></span>
        <input id="syl-file" type="file" class="sr-only" accept="${types}">
      </label>
      <details class="group">
        <summary class="cursor-pointer list-none inline-flex items-center gap-1 font-label text-label-lg text-on-primary-soft">
          ${icon("expand_more", "text-[18px] group-open:rotate-180 transition-transform")}Or paste the text instead
        </summary>
        <textarea name="text" rows="7" class="field mt-3 font-mono text-[13px]" placeholder="SEMESTER III&#10;Course Code: CS301  Course Title: Data Structures&#10;UNIT I: Introduction - arrays; linked lists"></textarea>
      </details>
      <div class="flex flex-wrap items-center justify-between gap-gutter-md pt-gutter-md border-t border-line">
        <span class="flex items-center gap-2 font-body text-body-md text-ink-2">${icon("info", "text-[18px]")}PDF, Word and text are read offline. Photos and scans need an AI model.</span>
        <div class="flex flex-wrap gap-gutter-sm">
          <button type="button" class="btn btn-secondary" data-sample>${icon("auto_awesome", "text-[18px]")}Try the sample syllabus</button>
          <button type="button" class="btn btn-primary" data-read>${icon("document_scanner", "text-[18px]")}Read syllabus</button>
        </div>
      </div>
    </section>`;
}

function reviewCard(s, d) {
  const rows = d.rows.length ? d.rows : [blankRow()];
  if (!d.rows.length) d.rows = rows;
  const text = d.text.length > 20000 ? `${d.text.slice(0, 20000)}\n…` : d.text;
  return html`
    <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg" data-review>
      <div class="flex flex-col gap-1">
        <h3 class="font-headline text-headline-md text-ink">Review what was found</h3>
        <p class="font-body text-body-md text-ink-2">${d.method} from ${d.source}: ${plural(rows.filter((r) => r.Course || r.Unit).length, "unit")}. Fix anything that looks wrong. Separate topics with semicolons.</p>
      </div>
      ${d.notes.map((n) => banner("info", n))}
      <div class="overflow-x-auto border border-line rounded-md">
        <table class="w-full min-w-[960px] text-left border-collapse">
          <thead class="bg-surface-2 border-b border-line">
            <tr>${COLUMNS.map(([k]) => html`<th scope="col" class="px-3 py-2.5 font-label text-label-sm text-ink-2">${k}</th>`)}<th class="w-12"><span class="sr-only">Delete</span></th></tr>
          </thead>
          <tbody class="divide-y divide-line">
            ${rows.map((r, i) => html`
              <tr class="align-top">
                ${COLUMNS.map(([k, ph, w]) => html`<td class="p-1.5 ${w}">
                  ${k === "Topics"
                    ? html`<textarea rows="2" data-row="${i}" data-key="${k}" aria-label="${k}, row ${i + 1}" placeholder="${ph}" class="field px-2.5 py-1.5 text-[13px] leading-5">${r[k]}</textarea>`
                    : html`<input type="text" data-row="${i}" data-key="${k}" value="${r[k]}" aria-label="${k}, row ${i + 1}" placeholder="${ph}" class="field px-2.5 py-1.5 text-[13px]">`}
                </td>`)}
                <td class="p-1.5 text-center"><button type="button" class="w-9 h-9 rounded-full inline-flex items-center justify-center text-ink-2 hover:bg-danger-soft hover:text-danger" data-del="${i}" aria-label="Delete row ${i + 1}">${icon("delete", "text-[18px]")}</button></td>
              </tr>`)}
          </tbody>
        </table>
      </div>
      <button type="button" class="btn btn-secondary self-start btn-sm" data-add-row>${icon("add", "text-[18px]")}Add row</button>
      <label class="flex flex-col gap-1.5 max-w-md">
        <span class="field-label">Syllabus name</span>
        <input type="text" maxlength="200" class="field" data-draft-title value="${d.title}">
      </label>
      <div class="flex flex-wrap items-center justify-between gap-gutter-md pt-gutter-md border-t border-line">
        <button type="button" class="btn btn-danger" data-discard>${icon("close", "text-[18px]")}Discard</button>
        <div class="flex flex-wrap gap-gutter-sm">
          <button type="button" class="btn btn-secondary" data-ai ${s.provider.ai ? "" : "disabled"}
            title="${s.provider.ai ? "Ask the AI model to structure the text again" : "Needs OpenRouter or Anthropic (see Settings)"}">${icon("auto_fix_high", "text-[18px]")}Re-read with AI</button>
          <button type="button" class="btn btn-primary" data-save>${icon("save", "text-[18px]")}Save syllabus</button>
        </div>
      </div>
      <details class="group">
        <summary class="cursor-pointer list-none inline-flex items-center gap-1 font-label text-label-lg text-on-primary-soft">
          ${icon("expand_more", "text-[18px] group-open:rotate-180 transition-transform")}Text that was read
        </summary>
        <pre class="mt-3 max-h-72 overflow-auto whitespace-pre-wrap bg-surface-2 border border-line rounded-md p-3 font-mono text-[12px] text-ink">${text}</pre>
      </details>
    </section>`;
}

function studyCard(s, syl) {
  const mode = store.studyMode || "teach";
  const { pick, context } = pickedUnit(syl);
  const saved = savedFor(syl, context);
  const questions = store.quizQuestions || 5;
  const noAi = !s.provider.ai;
  const startDisabled = Boolean(s.provider.error) || (mode === "teach" && noAi);
  const c = syl.counts;
  return html`
    <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg" data-study id="study">
      <div class="flex flex-col gap-1">
        <h3 class="font-headline text-headline-md text-ink">Study a unit</h3>
        <p class="font-body text-body-md text-ink-2">Pick a unit, then teach Sam or let Sam quiz you.</p>
      </div>
      ${s.syllabi.length > 1 ? html`
        <label class="flex flex-col gap-1.5">
          <span class="field-label">Syllabus</span>
          <select name="syllabus" class="field">${s.syllabi.map((x) => html`<option value="${x.id}" ${x.id === syl.id ? "selected" : ""}>${x.title}</option>`)}</select>
          <span class="field-help">${plural(c.semesters, "semester")} · ${plural(c.courses, "course")} · ${plural(c.units, "unit")} · ${plural(c.topics, "topic")}</span>
        </label>` : html`<p class="font-body text-body-md text-ink"><span class="font-label text-label-lg">${syl.title}</span> · ${plural(c.semesters, "semester")} · ${plural(c.courses, "course")} · ${plural(c.units, "unit")}</p>`}
      ${pickerFields(syl)}
      <div class="flex flex-col gap-2">
        <span class="field-label">Mode</span>
        <div class="segmented self-start" role="group" aria-label="Mode">
          <button type="button" data-mode="teach" aria-pressed="${String(mode === "teach")}">Teach Sam</button>
          <button type="button" data-mode="quiz" aria-pressed="${String(mode === "quiz")}">Quiz me</button>
        </div>
        <p class="field-help">${mode === "teach" ? "Sam gets a hidden, AI-written misconception about this unit for you to find and fix."
          : "Sam asks you exam-style questions, and the judge grades each answer."}</p>
      </div>
      ${mode === "quiz" ? html`
        <label class="flex flex-col gap-1.5 max-w-md">
          <span class="field-label">Questions: <span class="tabular-nums" data-q-out>${questions}</span></span>
          <input type="range" class="range" name="questions" min="3" max="8" step="1" value="${questions}">
        </label>` : ""}
      ${mode === "teach" && noAi ? banner("info", "Teach mode needs an AI model to invent a realistic misconception for your unit. Choose OpenRouter (free models) or Anthropic in Settings. You can still replay saved lessons below.",
        html`<a class="btn btn-secondary btn-sm" href="#/settings">Settings</a>`) : ""}
      ${mode === "quiz" && noAi ? banner("info", "Offline mode: you'll get basic template questions checked by keywords. Choose an AI model in Settings for real exam-style questions and grading.") : ""}
      <div class="flex flex-wrap items-center justify-between gap-gutter-md pt-gutter-md border-t border-line">
        <span class="font-body text-body-md text-ink-2 min-w-0 truncate">${pick.unit}${pick.topic ? ` · ${pick.topic}` : ""}</span>
        <button type="button" class="btn btn-primary" data-start ${startDisabled ? "disabled" : ""}>
          ${icon(mode === "teach" ? "school" : "quiz", "text-[18px]")}${mode === "teach" ? "Start teaching Sam" : "Start the quiz"}</button>
      </div>
      ${saved.lessons.length || saved.quizzes.length ? html`
        <div class="flex flex-col gap-gutter-sm">
          <div class="flex items-center gap-2"><span class="field-label">Saved for this unit</span>${countBadge(saved.lessons.length + saved.quizzes.length)}</div>
          <p class="field-help -mt-1">Replays reuse what was generated, so they work offline and cost nothing.</p>
          <div class="flex flex-wrap gap-gutter-sm">
            ${saved.lessons.map((l) => html`<button type="button" class="btn btn-secondary btn-sm" data-replay="lesson" data-index="${l.index}">${icon("school", "text-[16px]")}Teach again: ${l.concept}</button>`)}
            ${saved.quizzes.map((q) => html`<button type="button" class="btn btn-secondary btn-sm" data-replay="quiz" data-index="${q.index}">${icon("replay", "text-[16px]")}Retake quiz (${q.questions} ${q.source === "ai" ? "AI" : "offline"} questions)</button>`)}
          </div>
        </div>` : ""}
    </section>`;
}

function savedList(s) {
  return html`
    <section class="flex flex-col gap-gutter-md">
      ${sectionHead("Saved syllabi", { count: s.syllabi.length })}
      <div class="bg-surface border border-line rounded-lg divide-y divide-line overflow-hidden">
        ${s.syllabi.map((x) => html`
          <div class="p-4 flex flex-wrap items-center justify-between gap-4">
            <div class="flex items-center gap-3 min-w-0">
              ${subjectIcon(x.title, "syllabus", "w-10 h-10", "text-[20px]")}
              <div class="min-w-0">
                <div class="flex flex-wrap items-center gap-2">
                  <h3 class="font-title text-title-md text-ink">${x.title}</h3>
                  ${x.unsaved ? html`<span class="pill bg-warning-soft text-ink border border-warning/40" title="${x.unsaved}">Not saved on server</span>` : ""}
                </div>
                <p class="font-body text-body-md text-ink-2">${plural(x.counts.courses, "course")} · ${plural(x.counts.units, "unit")} · ${plural(x.counts.topics, "topic")}${x.source ? ` · ${x.source}` : ""}</p>
              </div>
            </div>
            <div class="flex flex-wrap gap-gutter-sm">
              <button type="button" class="btn btn-soft btn-sm" data-study-id="${x.id}">${icon("school", "text-[16px]")}Study</button>
              <a class="btn btn-secondary btn-sm" href="/api/syllabi/${enc(x.id)}/export" download>${icon("download", "text-[16px]")}Export</a>
              <button type="button" class="btn btn-danger btn-sm" data-delete="${x.id}" data-title="${x.title}">${icon("delete", "text-[16px]")}Delete</button>
            </div>
          </div>`)}
      </div>
    </section>`;
}

export async function render(main, _params, ctx) {
  const s = await refresh();
  if (!ctx.alive()) return;
  const ids = s.syllabi.map((x) => x.id);
  if (!ids.includes(store.studySyllabus)) store.studySyllabus = ids[ids.length - 1];
  const syl = !store.draft && store.studySyllabus ? await loadSyllabus(store.studySyllabus) : null;
  if (!ctx.alive()) return;
  chosenFile = null;

  const unsaved = s.syllabi.filter((x) => x.unsaved);
  const storageNote = s.storage.persistent
    ? "Syllabi and generated lessons are saved on this server, so anyone using it can see them. Nothing is sent anywhere except to the model provider you choose."
    : "Syllabi and generated lessons stay in this browser session only and are gone when the server restarts or you close the browser, so use Export to keep a copy. Nothing is sent anywhere except to the model provider you choose.";

  const draw = () => {
    mount(main, html`
      ${appBar("Syllabus")}
      ${page(html`
        <section class="flex flex-wrap items-start justify-between gap-gutter-md">
          <div class="flex flex-col gap-1 max-w-xl">
            <span class="font-label text-label-sm text-on-primary-soft">Your course material</span>
            <h2 class="font-headline text-headline-lg text-ink">Study from your syllabus</h2>
            <p class="font-body text-body-md text-ink-2 text-pretty">Upload your syllabus as a PDF, Word file, photo or text. Then pick a unit and either teach Sam a misconception about it, or let Sam quiz you.</p>
          </div>
          ${store.draft ? "" : html`<button type="button" class="btn btn-secondary" data-upload>${icon("upload_file", "text-[18px]")}Upload file</button>`}
        </section>
        ${providerAlert(s.provider)}
        ${unsaved.length ? banner("warn", `Couldn't save ${unsaved.map((x) => `“${x.title}”`).join(", ")} on this server (${unsaved[0].unsaved}). This browser session has the only copy, so use Export to keep it.`) : ""}
        ${store.draft ? reviewCard(s, store.draft) : ""}
        ${syl ? studyCard(s, syl) : ""}
        ${store.draft ? "" : addCard(s)}
        ${!store.draft && s.syllabi.length ? savedList(s) : ""}
        <p class="flex items-start gap-2 font-body text-body-md text-ink-2">${icon("shield", "text-[18px]")}${storageNote}</p>
      `, "max-w-5xl")}`);
    bind();
  };

  const rerender = () => render(main, [], ctx);

  const bind = () => {
    main.querySelector("[data-upload]")?.addEventListener("click", () => main.querySelector("#syl-file")?.click());

    // ---- add
    const add = main.querySelector("[data-add]");
    if (add) {
      const fileInput = add.querySelector("#syl-file");
      const showFile = () => {
        add.querySelector("[data-file]").innerHTML = chosenFile ? String(html`
          <span class="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-surface border border-line font-label text-label-lg text-ink">
            ${icon("description", "text-[18px]")}${chosenFile.name}
            <button type="button" data-clear-file class="text-ink-2 hover:text-danger" aria-label="Remove file">${icon("close", "text-[16px]")}</button></span>`) : "";
      };
      fileInput.addEventListener("change", () => { chosenFile = fileInput.files[0] || null; showFile(); });
      const drop = add.querySelector("[data-drop]");
      drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("border-primary"); });
      drop.addEventListener("dragleave", () => drop.classList.remove("border-primary"));
      drop.addEventListener("drop", (e) => {
        e.preventDefault();
        drop.classList.remove("border-primary");
        if (e.dataTransfer.files.length) { chosenFile = e.dataTransfer.files[0]; showFile(); }
      });
      drop.addEventListener("click", (e) => {
        if (e.target.closest("[data-clear-file]")) {
          e.preventDefault();
          chosenFile = null;
          fileInput.value = "";
          showFile();
        }
      });
      add.querySelector("[data-read]").addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        const text = add.querySelector("[name=text]").value;
        if (!chosenFile && !text.trim()) {
          toast("Choose a file, or paste your syllabus text first.", "warn");
          return;
        }
        if (chosenFile && chosenFile.size > s.upload.max_mb * 1024 * 1024) {
          toast(`Files can be up to ${s.upload.max_mb} MB.`, "error");
          return;
        }
        const form = new FormData();
        form.append("title", add.querySelector("[name=title]").value);
        form.append("text", text);
        if (chosenFile) form.append("file", chosenFile, chosenFile.name);
        setBusy(btn, true, "Reading your syllabus…");
        try {
          const r = await api("/api/syllabi/read", { method: "POST", form });
          if (r.imported) {
            toast(r.message, "ok");
            if (r.warning) toast(r.warning, "warn");
            store.studySyllabus = r.imported.id;
          } else {
            store.draft = r.draft;
          }
          rerender();
        } catch (err) {
          setBusy(btn, false);
          toast(err.message, "error");
        }
      });
      add.querySelector("[data-sample]").addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        setBusy(btn, true, "Reading…");
        try {
          const r = await api("/api/syllabi/sample", { method: "POST", body: { title: add.querySelector("[name=title]").value } });
          store.draft = r.draft;
          rerender();
        } catch (err) {
          setBusy(btn, false);
          toast(err.message, "error");
        }
      });
    }

    // ---- review
    const review = main.querySelector("[data-review]");
    if (review) {
      const d = store.draft;
      review.addEventListener("input", (e) => {
        const el = e.target;
        if (el.dataset.row != null) d.rows[Number(el.dataset.row)][el.dataset.key] = el.value;
        if (el.matches("[data-draft-title]")) d.title = el.value;
      });
      review.querySelector("[data-add-row]").addEventListener("click", () => { d.rows.push(blankRow()); draw(); });
      review.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", () => {
        d.rows.splice(Number(b.dataset.del), 1);
        draw();
      }));
      review.querySelector("[data-discard]").addEventListener("click", () => { store.draft = null; rerender(); });
      review.querySelector("[data-ai]").addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        setBusy(btn, true, "Asking the AI…");
        try {
          const r = await api("/api/syllabi/structure", { method: "POST", body: { text: d.text, title: d.title, source: d.source } });
          store.draft = { ...r.draft, title: d.title || r.draft.title };
          draw();
        } catch (err) {
          setBusy(btn, false);
          toast(err.message, "error");
        }
      });
      review.querySelector("[data-save]").addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        setBusy(btn, true, "Saving…");
        try {
          const r = await api("/api/syllabi", { method: "POST", body: { title: d.title, source: d.source, rows: d.rows } });
          store.draft = null;
          store.studySyllabus = r.syllabus.id;
          toast(r.message, "ok");
          if (r.warning) toast(r.warning, "warn");
          await rerender();
          main.querySelector("#study")?.scrollIntoView({ behavior: "smooth", block: "start" });
        } catch (err) {
          setBusy(btn, false);
          toast(err.message, "error");
        }
      });
    }

    // ---- study
    const study = main.querySelector("[data-study]");
    if (study) {
      bindPicker(study, syl, draw);
      study.querySelector("[name=syllabus]")?.addEventListener("change", (e) => { store.studySyllabus = e.target.value; rerender(); });
      study.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => { store.studyMode = b.dataset.mode; draw(); }));
      study.querySelector("[name=questions]")?.addEventListener("input", (e) => {
        store.quizQuestions = Number(e.target.value);
        study.querySelector("[data-q-out]").textContent = e.target.value;
      });
      study.querySelector("[data-start]").addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        const mode = store.studyMode || "teach";
        const { pick, unit } = pickedUnit(syl);
        setBusy(btn, true, mode === "teach" || s.provider.ai ? `Sam is reading ${unit.label}…` : "Starting…");
        try {
          await startStudy(syl.id, mode, pick, store.quizQuestions || 5);
        } catch (err) {
          setBusy(btn, false);
          toast(err.message, "error");
        }
      });
      study.querySelectorAll("[data-replay]").forEach((b) => b.addEventListener("click", async () => {
        b.disabled = true;
        try {
          await replay(syl.id, b.dataset.replay, Number(b.dataset.index));
        } catch (err) {
          b.disabled = false;
          toast(err.message, "error");
        }
      }));
    }

    // ---- saved list
    main.querySelectorAll("[data-study-id]").forEach((b) => b.addEventListener("click", async () => {
      store.studySyllabus = b.dataset.studyId;
      await rerender();
      main.querySelector("#study")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }));
    main.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
      if (!window.confirm(`Delete “${b.dataset.title}” and its saved lessons and quizzes? This can't be undone. Export it first if you want a copy.`)) return;
      b.disabled = true;
      try {
        await api(`/api/syllabi/${enc(b.dataset.delete)}`, { method: "DELETE" });
        toast(`Deleted “${b.dataset.title}”.`, "ok");
        rerender();
      } catch (err) {
        b.disabled = false;
        toast(err.message, "error");
      }
    }));
  };

  draw();
}
