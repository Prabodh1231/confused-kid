// Dashboard (Stitch: dashboard): start a lesson, your chats, your syllabi.
import { html, mount } from "../html.js";
import { refresh } from "../store.js";
import { appBar, banner, chatRow, emptyState, icon, page, sectionHead, statTile, subjectCards, subjectIcon } from "../ui.js";

export function providerAlert(p) {
  if (!p.error) return "";
  return banner("warn", `${p.error} Paste a key in Settings, or switch to offline mock mode.`, html`
    <a class="btn btn-secondary btn-sm" href="#/settings">Settings</a>
    <button type="button" class="btn btn-primary btn-sm" data-action="use-mock">Use offline mock mode</button>`);
}

export function modelPill(p) {
  return html`<a href="#/settings" class="hidden sm:inline-flex items-center gap-2 px-3 py-1.5 rounded-full border border-line bg-surface-2 hover:bg-surface font-label text-label-sm text-ink max-w-[18rem]" title="${p.label}">
    <span class="w-2 h-2 rounded-full ${p.error ? "bg-danger" : "bg-primary"}"></span><span class="truncate">${p.label}</span></a>`;
}

export async function render(main, _params, ctx) {
  const s = await refresh();
  if (!ctx.alive()) return;
  const name = s.bank.student_name;
  const chats = s.chats;
  const active = chats.filter((c) => c.is_active);
  const teach = chats.filter((c) => c.kind === "teach");
  const quizzes = chats.filter((c) => c.kind === "quiz" && !c.is_active);
  const fixed = teach.filter((c) => c.end_reason === "understood").length;
  const avgReady = quizzes.length ? Math.round(quizzes.reduce((a, c) => a + c.meter, 0) / quizzes.length) : null;

  const stats = chats.length ? html`
    <section class="grid grid-cols-2 lg:grid-cols-4 gap-gutter-md" aria-label="This session">
      ${statTile("Chats", chats.length, `${active.length} still going`)}
      ${statTile("Misconceptions fixed", fixed, `of ${teach.length} lesson${teach.length === 1 ? "" : "s"}`)}
      ${statTile("Exam readiness", avgReady == null ? "–" : `${avgReady}%`, quizzes.length ? `average of ${quizzes.length} quiz${quizzes.length === 1 ? "" : "zes"}` : "no quizzes finished yet")}
      ${statTile("Syllabi", s.syllabi.length, s.syllabi.length ? "ready to study" : "none uploaded yet")}
    </section>` : "";

  const syllabi = s.syllabi.length ? html`
    <div class="flex flex-col gap-gutter-sm">
      ${s.syllabi.slice(0, 3).map((syl) => html`
        <a href="#/syllabus" class="card-interactive p-4 md:p-5 flex items-center justify-between gap-gutter-md">
          <div class="flex items-center gap-gutter-md min-w-0">
            ${subjectIcon(syl.title, "syllabus")}
            <div class="min-w-0">
              <h3 class="font-title text-title-md text-ink truncate">${syl.title}</h3>
              <p class="font-body text-body-md text-ink-2 truncate">${syl.counts.courses} courses · ${syl.counts.units} units · ${syl.lessons} saved lessons · ${syl.quizzes} saved quizzes</p>
            </div>
          </div>
          <span class="flex items-center gap-1 font-label text-label-lg text-on-primary-soft shrink-0">Study${icon("chevron_right", "text-[20px]")}</span>
        </a>`)}
    </div>` : html`
    <a href="#/syllabus" class="card-interactive p-5 flex items-center justify-between gap-gutter-md">
      <div class="flex items-center gap-gutter-md min-w-0">
        <span class="w-11 h-11 rounded-full bg-secondary-soft text-ink flex items-center justify-center shrink-0">${icon("upload_file", "text-[22px]")}</span>
        <div class="min-w-0">
          <h3 class="font-title text-title-md text-ink">Use your own syllabus</h3>
          <p class="font-body text-body-md text-ink-2">Upload it, pick a unit, then teach Sam or get quizzed on it.</p>
        </div>
      </div>
      ${icon("chevron_right", "text-[20px] text-ink-2")}
    </a>`;

  mount(main, html`
    ${appBar("Dashboard", modelPill(s.provider))}
    ${page(html`
      ${providerAlert(s.provider)}
      <section class="flex flex-col gap-gutter-md">
        <div class="flex flex-col gap-1 max-w-2xl">
          <span class="font-label text-label-sm text-on-primary-soft">Learn by teaching</span>
          <h2 class="font-headline text-headline-lg text-ink">Teach ${name} something</h2>
          <p class="font-body text-body-lg text-ink-2 text-pretty">${name} is 11, curious, and secretly wrong about one thing. Chat with him, find out what he really believes, and fix it. An independent judge decides when he actually gets it.</p>
        </div>
        ${subjectCards(s.bank.subjects, { disabled: Boolean(s.provider.error) })}
      </section>
      ${stats}
      <section class="flex flex-col gap-gutter-md">
        ${sectionHead("Your chats", { count: chats.length, link: chats.length ? "#/teach" : "" })}
        ${chats.length ? html`<div class="flex flex-col gap-gutter-sm">${chats.slice(0, 5).map(chatRow)}</div>`
          : emptyState("forum", "No chats yet", `Pick a subject above to start teaching ${name}, or start from your own syllabus.`)}
      </section>
      <section class="flex flex-col gap-gutter-md">
        ${sectionHead("From your syllabus", { count: s.syllabi.length || null, link: s.syllabi.length ? "#/syllabus" : "" })}
        ${syllabi}
      </section>
      <p class="flex items-center gap-2 font-body text-body-md text-ink-2">${icon("lock", "text-[18px]")}Only the judge can raise the understanding meter.</p>
    `)}`);
}
