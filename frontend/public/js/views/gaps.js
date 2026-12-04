// Gaps (Stitch: gaps): every finished lesson and quiz, and every gap left across them.
import { api } from "../api.js";
import { html, mount } from "../html.js";
import { appBar, emptyState, icon, page, sectionHead, STATUS_DOT, statCell, statusPill, subjectIcon } from "../ui.js";

export async function render(main, _params, ctx) {
  const g = await api("/api/gaps");
  if (!ctx.alive()) return;
  if (!g.finished.length) {
    mount(main, html`${appBar("Gaps")}${page(emptyState("analytics", "No gap maps yet",
      "Finish a lesson or a quiz (or end one early) to see which key ideas landed and what's still missing.",
      html`<a class="btn btn-primary" href="#/teach">${icon("school", "text-[18px]")}Teach a lesson</a>
           <a class="btn btn-secondary" href="#/quiz">${icon("quiz", "text-[18px]")}Take a quiz</a>`))}`);
    return;
  }
  const fixed = g.finished.filter((c) => c.done).length;
  mount(main, html`
    ${appBar("Gaps")}
    ${page(html`
      <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg">
        <div class="flex flex-col gap-1">
          <h2 class="font-headline text-headline-lg text-ink">What's landed, and what hasn't</h2>
          <p class="font-body text-body-lg text-ink-2">From the lessons and quizzes you've finished this session.</p>
        </div>
        <div class="grid grid-cols-3 gap-gutter-md pt-gutter-md border-t border-line">
          ${statCell(g.finished.length, "Finished")}
          ${statCell(fixed, "Fully fixed or all correct", true)}
          ${statCell(g.weak.length, "Gaps left")}
        </div>
      </section>

      <section class="flex flex-col gap-gutter-md">
        ${sectionHead("Results", { count: g.finished.length })}
        <div class="bg-surface border border-line rounded-lg divide-y divide-line overflow-hidden">
          ${g.finished.map((c) => html`
            <a href="#/review/${c.id}" class="p-4 flex items-center justify-between gap-4 hover:bg-surface-2 transition-colors duration-state-change">
              <div class="flex items-center gap-3 min-w-0">
                ${subjectIcon(c.subject, c.origin, "w-10 h-10", "text-[20px]")}
                <div class="min-w-0 flex flex-col gap-0.5">
                  <div class="flex flex-wrap items-center gap-2">
                    <h3 class="font-title text-title-md text-ink">${c.kind === "quiz" ? "Quiz: " : ""}${c.title}</h3>
                    ${c.done ? html`<span class="pill bg-primary-soft text-on-primary-soft">${c.kind === "quiz" ? "All correct" : "Fixed"}</span>` : ""}
                  </div>
                  <p class="font-body text-body-md text-ink-2">${c.persona.name} · ${c.headline}</p>
                </div>
              </div>
              <div class="flex items-center gap-3 shrink-0">
                <span class="font-title text-title-md text-ink tabular-nums" title="${c.kind === "quiz" ? "answers confirmed correct" : "key ideas landed"}">${c.score.correct}/${c.score.total}</span>
                ${icon("chevron_right", "text-[20px] text-ink-2")}
              </div>
            </a>`)}
        </div>
      </section>

      <section class="flex flex-col gap-gutter-md">
        ${sectionHead("Weak topics and missed concepts", { count: g.weak.length })}
        ${g.weak.length ? html`
          <div class="bg-surface border border-line rounded-lg divide-y divide-line overflow-hidden">
            ${g.weak.map((w) => html`
              <a href="#/review/${w.chat_id}" class="p-4 flex items-center justify-between gap-4 hover:bg-surface-2 transition-colors duration-state-change">
                <div class="flex items-start gap-3 min-w-0">
                  <span class="w-2.5 h-2.5 rounded-full ${STATUS_DOT[w.status] || "bg-line"} mt-2 shrink-0" aria-hidden="true"></span>
                  <div class="min-w-0 flex flex-col gap-1">
                    <div class="flex flex-wrap items-center gap-2">
                      <h3 class="font-title text-title-md text-ink">${w.title}</h3>${statusPill(w.status)}
                    </div>
                    <p class="font-body text-body-md text-ink-2">${w.source} · ${w.kind === "quiz" ? w.detail : `${w.detail ? `Would ask: “${w.detail}”` : ""}`}</p>
                    ${w.missing.length ? html`<p class="font-body text-body-md text-ink-2">Missing: ${w.missing.join("; ")}</p>` : ""}
                  </div>
                </div>
                ${icon("chevron_right", "text-[20px] text-ink-2 shrink-0")}
              </a>`)}
          </div>`
          : html`<p class="font-body text-body-md text-ink-2">Nothing left to review. Every key idea landed.</p>`}
      </section>
    `)}`);
}
