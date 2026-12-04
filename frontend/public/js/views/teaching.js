// Teaching: start a lesson with Milo (built-in) or Sam (your syllabus), and every teaching chat.
import { html, mount } from "../html.js";
import { refresh } from "../store.js";
import { appBar, chatRow, emptyState, icon, page, sectionHead, subjectCards } from "../ui.js";
import { modelPill, providerAlert } from "./dashboard.js";

export async function render(main, _params, ctx) {
  const s = await refresh();
  if (!ctx.alive()) return;
  const chats = s.chats.filter((c) => c.kind === "teach");
  const active = chats.filter((c) => c.is_active);
  const done = chats.filter((c) => !c.is_active);
  const name = s.bank.student_name;

  mount(main, html`
    ${appBar("Teaching", modelPill(s.provider))}
    ${page(html`
      ${providerAlert(s.provider)}
      <section class="flex flex-col gap-gutter-md">
        ${sectionHead(`New lesson with ${name}`)}
        <p class="font-body text-body-md text-ink-2 -mt-2">${name} gets one hidden misconception from the subject you pick. Draw out what he believes, then fix it.</p>
        ${subjectCards(s.bank.subjects, { disabled: Boolean(s.provider.error) })}
        <a href="#/syllabus" class="card-interactive p-4 flex items-center justify-between gap-gutter-md">
          <span class="flex items-center gap-gutter-md min-w-0">
            <span class="w-11 h-11 rounded-full bg-secondary-soft flex items-center justify-center shrink-0 text-[22px]" aria-hidden="true">🧑‍🎓</span>
            <span class="min-w-0 flex flex-col">
              <span class="font-title text-title-md text-ink">Teach Sam from your syllabus</span>
              <span class="font-body text-body-md text-ink-2">Sam, a college classmate, gets an AI-written misconception about a unit you pick.</span>
            </span>
          </span>
          ${icon("chevron_right", "text-[20px] text-ink-2")}
        </a>
      </section>
      <section class="flex flex-col gap-gutter-md">
        ${sectionHead("In progress", { count: active.length })}
        ${active.length ? html`<div class="flex flex-col gap-gutter-sm">${active.map(chatRow)}</div>`
          : emptyState("school", "No lessons in progress", "Start one above. Your chats stay here until the server restarts.")}
      </section>
      ${done.length ? html`
        <section class="flex flex-col gap-gutter-md">
          ${sectionHead("Finished", { count: done.length, link: "#/gaps", linkLabel: "See gaps" })}
          <div class="flex flex-col gap-gutter-sm">${done.map(chatRow)}</div>
        </section>` : ""}
    `)}`);
}
