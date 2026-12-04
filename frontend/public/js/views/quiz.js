// Quiz (Stitch: quiz): set up an exam-style quiz on a unit of your syllabus, and your quizzes.
import { api } from "../api.js";
import { navigate } from "../app.js";
import { html, mount } from "../html.js";
import { bindPicker, pickedUnit, pickerFields } from "../picker.js";
import { refresh, store } from "../store.js";
import { appBar, banner, chatRow, emptyState, icon, page, sectionHead, setBusy, toast } from "../ui.js";
import { prime } from "./chat.js";
import { providerAlert } from "./dashboard.js";

export function loadSyllabus(id) {
  return api(`/api/syllabi/${encodeURIComponent(id)}`);
}

export function savedFor(syl, context) {
  return {
    lessons: syl.saved_lessons.filter((x) => x.context === context),
    quizzes: syl.saved_quizzes.filter((x) => x.context === context),
  };
}

export async function replay(sylId, kind, index) {
  const d = await api(`/api/syllabi/${encodeURIComponent(sylId)}/replay`, { method: "POST", body: { kind, index } });
  prime(d);
  await refresh();
  navigate(`#/chat/${d.id}`);
}

export async function startStudy(sylId, mode, pick, questions) {
  const d = await api(`/api/syllabi/${encodeURIComponent(sylId)}/study`, { method: "POST", body: { mode, questions, ...pick } });
  if (d.warning) toast(d.warning, "warn");
  prime(d);
  await refresh();
  navigate(`#/chat/${d.id}`);
}

export async function render(main, _params, ctx) {
  const s = await refresh();
  if (!ctx.alive()) return;
  const quizzes = s.chats.filter((c) => c.kind === "quiz");
  const ids = s.syllabi.map((x) => x.id);
  if (!ids.includes(store.quizSyllabus)) store.quizSyllabus = ids[ids.length - 1];
  const syl = store.quizSyllabus ? await loadSyllabus(store.quizSyllabus) : null;
  if (!ctx.alive()) return;
  let questions = store.quizQuestions || 5;

  const draw = () => {
    const setup = syl ? (() => {
      const { pick, context } = pickedUnit(syl);
      const saved = savedFor(syl, context).quizzes;
      return html`
        <form class="card p-5 md:p-6 flex flex-col gap-gutter-lg" data-quiz-form>
          <h3 class="font-headline text-headline-md text-ink">Quiz setup</h3>
          ${ids.length > 1 ? html`
            <label class="flex flex-col gap-1.5">
              <span class="field-label">Syllabus</span>
              <select name="syllabus" class="field">${s.syllabi.map((x) => html`<option value="${x.id}" ${x.id === syl.id ? "selected" : ""}>${x.title}</option>`)}</select>
            </label>` : ""}
          ${pickerFields(syl)}
          <label class="flex flex-col gap-1.5 max-w-md">
            <span class="field-label">Questions: <span class="tabular-nums" data-q-out>${questions}</span></span>
            <input type="range" class="range" name="questions" min="3" max="8" step="1" value="${questions}">
            <span class="field-help">Sam asks them one at a time. A wrong answer gets one nudge, then the quiz moves on.</span>
          </label>
          ${s.provider.ai ? "" : banner("info", "Offline mode: you'll get basic template questions checked by keywords. They check that you engage with each topic, not that you're right. Choose an AI model in Settings for real exam-style questions and grading.")}
          <div class="flex flex-wrap items-center justify-between gap-gutter-md pt-gutter-md border-t border-line">
            <span class="font-body text-body-md text-ink-2">${pick.unit}${pick.topic ? ` · ${pick.topic}` : ""}</span>
            <button type="submit" class="btn btn-primary" ${s.provider.error ? "disabled" : ""}>${icon("play_arrow", "text-[18px]")}Begin quiz</button>
          </div>
        </form>
        ${saved.length ? html`
          <section class="flex flex-col gap-gutter-md">
            ${sectionHead("Saved for this unit", { count: saved.length })}
            <p class="font-body text-body-md text-ink-2 -mt-2">Retakes use the same questions and work offline.</p>
            <div class="flex flex-col gap-gutter-sm">
              ${saved.map((q, i) => html`
                <button type="button" class="card-interactive p-4 flex items-center justify-between gap-gutter-md text-left" data-replay="${q.index}">
                  <span class="flex items-center gap-gutter-md">
                    <span class="w-10 h-10 rounded-full bg-surface-2 border border-line flex items-center justify-center">${icon("replay")}</span>
                    <span class="flex flex-col"><span class="font-title text-title-md text-ink">Retake quiz ${i + 1}</span>
                      <span class="font-body text-body-md text-ink-2">${q.questions} ${q.source === "ai" ? "AI-written" : "offline"} questions</span></span>
                  </span>${icon("chevron_right", "text-[20px] text-ink-2")}
                </button>`)}
            </div>
          </section>` : ""}`;
    })() : emptyState("upload_file", "Add a syllabus first",
      "Quizzes come from your own course material. Upload your syllabus (or try the sample one), then pick a unit here.",
      html`<a class="btn btn-primary" href="#/syllabus">${icon("description", "text-[18px]")}Go to Syllabus</a>`);

    mount(main, html`
      ${appBar("Quiz")}
      ${page(html`
        ${providerAlert(s.provider)}
        <section class="flex flex-wrap items-start justify-between gap-gutter-md">
          <div class="flex flex-col gap-1 max-w-xl">
            <span class="font-label text-label-sm text-on-primary-soft">Exam practice</span>
            <h2 class="font-headline text-headline-lg text-ink">Get quizzed by Sam</h2>
            <p class="font-body text-body-md text-ink-2 text-pretty">Sam asks you exam-style questions from a unit of your syllabus. The judge grades each answer, and exam readiness only rises for answers it confirms are correct.</p>
          </div>
          <a href="#/gaps" class="btn btn-secondary">${icon("analytics", "text-[18px]")}View gaps</a>
        </section>
        ${setup}
        <section class="flex flex-col gap-gutter-md">
          ${sectionHead("Your quizzes", { count: quizzes.length })}
          ${quizzes.length ? html`<div class="flex flex-col gap-gutter-sm">${quizzes.map(chatRow)}</div>`
            : html`<p class="font-body text-body-md text-ink-2">No quizzes yet. They'll show here with your score.</p>`}
        </section>
      `, "max-w-4xl")}`);

    const form = main.querySelector("[data-quiz-form]");
    if (!form) return;
    bindPicker(form, syl, draw);
    form.querySelector("[name=syllabus]")?.addEventListener("change", (e) => {
      store.quizSyllabus = e.target.value;
      render(main, [], ctx);
    });
    form.querySelector("[name=questions]").addEventListener("input", (e) => {
      questions = Number(e.target.value);
      store.quizQuestions = questions;
      form.querySelector("[data-q-out]").textContent = questions;
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button[type=submit]");
      setBusy(btn, true, s.provider.ai ? "Sam is writing questions…" : "Starting…");
      try {
        await startStudy(syl.id, "quiz", pickedUnit(syl).pick, questions);
      } catch (err) {
        setBusy(btn, false);
        toast(err.message, "error");
      }
    });
    main.querySelectorAll("[data-replay]").forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        await replay(syl.id, "quiz", Number(b.dataset.replay));
      } catch (err) {
        b.disabled = false;
        toast(err.message, "error");
      }
    }));
  };
  draw();
}
