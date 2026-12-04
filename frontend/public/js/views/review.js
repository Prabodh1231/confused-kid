// One finished chat's gap map (Stitch: lesson_review for lessons, gaps for quizzes).
import { api } from "../api.js";
import { setActiveNav } from "../app.js";
import { timelineChart } from "../chart.js";
import { html, mount } from "../html.js";
import { refresh } from "../store.js";
import { appBar, banner, emptyState, icon, page, personaLabel, sectionHead, STATUS_DOT, statCell, statusPill, toast } from "../ui.js";

const enc = encodeURIComponent;

function exports(d) {
  return html`
    <a class="btn btn-primary" href="/api/chats/${enc(d.id)}/gap-map.md" download>${icon("ios_share", "text-[18px]")}Export gap map</a>
    <a class="btn btn-secondary" href="/api/chats/${enc(d.id)}/session.json" download>${icon("download", "text-[18px]")}Session .json</a>`;
}

function fallbacks(stats) {
  const rows = [
    ["Clarifying questions", stats.clarifications], ["Off-topic redirects", stats.off_topic],
    ["Character-break attempts", stats.meta], ["Judge unavailable", stats.judge_failures],
    ["Backup student replies", stats.student_fallbacks],
  ];
  return html`
    <article class="card p-5 md:p-6 flex flex-col gap-gutter-md">
      <h3 class="font-title text-title-md text-ink">Fallbacks used</h3>
      <dl class="grid grid-cols-2 sm:grid-cols-5 gap-gutter-md">
        ${rows.map(([k, v]) => html`<div class="flex flex-col gap-0.5"><dt class="font-body text-body-md text-ink-2">${k}</dt><dd class="font-headline text-headline-md text-ink tabular-nums">${v}</dd></div>`)}
      </dl>
    </article>`;
}

function chartCard(d, g, title) {
  return html`
    <article class="card p-5 md:p-6 flex flex-col gap-gutter-md">
      <div>
        <h3 class="font-title text-title-md text-ink">${title}</h3>
        <p class="font-body text-body-md text-ink-2">Dots are the judge's confidence each turn; the line is the ${d.meter_label.toLowerCase()}. Hover a dot for details.</p>
      </div>
      ${timelineChart(g.timeline, d.threshold, d.meter_label)}
    </article>`;
}

function teachReview(d) {
  const g = d.gap_map;
  const ok = g.end_reason === "understood";
  const reason = ok ? "" : ({ max_turns: "Out of turns. ", ended_by_user: "Lesson ended. " }[g.end_reason] || "");
  const judged = g.keyword_confirmations ? ["Keyword check", "bg-tertiary-soft text-ink border border-tertiary/50"]
    : ok ? ["AI Judge approved", "bg-primary-soft text-on-primary-soft"] : ["Not fixed yet", "bg-warning-soft text-ink border border-warning/40"];
  return html`
    <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg">
      <div class="flex flex-wrap items-start justify-between gap-gutter-md">
        <div class="flex flex-col gap-1">
          <h2 class="font-headline text-headline-lg text-ink">${g.concept}</h2>
          <p class="font-body text-body-lg text-ink-2">${personaLabel(d.persona)} · ${g.subject}</p>
        </div>
        <div class="flex flex-wrap gap-gutter-sm">${exports(d)}</div>
      </div>
      <div class="grid grid-cols-3 gap-gutter-md pt-gutter-md border-t border-line">
        ${statCell(`${g.meter}%`, "Understanding", ok)}
        ${statCell(g.teacher_turns, "Teaching turns")}
        ${statCell(`${g.covered}/${g.points.length}`, "Key ideas landed")}
      </div>
    </section>
    ${banner(ok && !g.keyword_confirmations ? "ok" : "warn", reason + g.headline)}
    <section class="grid grid-cols-1 md:grid-cols-2 items-start gap-gutter-lg">
      <article class="bg-surface-2 border border-line rounded-lg p-5 md:p-6 flex flex-col gap-gutter-md">
        <div class="flex items-center justify-between gap-2">
          <h3 class="font-title text-title-md text-ink">Misconception uncovered</h3>
          <span class="pill ${judged[1]}">${judged[0]}</span>
        </div>
        <p class="font-body text-body-md text-ink text-pretty">${d.persona.name} secretly believed: “${g.misconception}”</p>
        ${ok && g.last_student_line ? html`
          <blockquote class="border-l-4 border-primary pl-3 font-body text-body-md text-ink-2 text-pretty">
            <span class="block font-label text-label-sm text-ink">${d.persona.name} says</span>${g.last_student_line}</blockquote>` : ""}
      </article>
      <article class="bg-surface border border-line rounded-lg p-5 md:p-6 flex flex-col gap-gutter-md">
        <h3 class="font-title text-title-md text-ink">Final gap map</h3>
        <ul class="flex flex-col gap-3">
          ${g.points.map((p) => html`
            <li class="flex flex-col gap-1">
              <div class="flex items-start justify-between gap-2">
                <span class="font-body text-body-md text-ink">${p.text}</span>${statusPill(p.status)}
              </div>
              <span class="font-body text-[13px] text-ink-2">${p.status === "covered" ? (p.first_covered_turn ? `Landed on turn ${p.first_covered_turn}` : "Landed")
                : p.status === "missing" ? `Still missing. ${d.persona.name} would ask: “${p.student_question}”` : "Not reached yet"}</span>
            </li>`)}
        </ul>
      </article>
    </section>
    <details class="card p-5 md:p-6 group" open>
      <summary class="cursor-pointer list-none flex items-center justify-between gap-2 font-title text-title-md text-ink">
        The correct idea ${icon("expand_more", "text-[20px] text-ink-2 group-open:rotate-180 transition-transform")}
      </summary>
      ${g.ai_note ? html`<p class="mt-3 font-body text-body-md text-ink-2 italic">${g.ai_note}</p>` : ""}
      <p class="mt-3 font-body text-body-md text-ink text-pretty">${g.correct_idea}</p>
    </details>
    ${chartCard(d, g, "Turn by turn")}
    ${fallbacks(g.stats)}
    <div class="flex flex-wrap gap-gutter-sm">
      <a class="btn btn-secondary" href="#/chat/${d.id}">${icon("forum", "text-[18px]")}Back to the chat</a>
      ${d.origin === "bank" ? html`<button type="button" class="btn btn-primary" data-action="start-lesson" data-subject="${d.subject}">${icon("add", "text-[18px]")}Teach another concept</button>`
        : html`<a class="btn btn-primary" href="#/syllabus">${icon("description", "text-[18px]")}Back to my syllabus</a>`}
    </div>`;
}

function quizReview(d) {
  const g = d.gap_map;
  const ok = g.correct === g.total;
  const LABEL = { correct: "bg-primary", partial: "bg-warning", missed: "bg-danger", skipped: "bg-line", unanswered: "bg-line" };
  return html`
    <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg">
      <div class="flex flex-wrap items-start justify-between gap-gutter-md">
        <div class="flex flex-col gap-1">
          <h2 class="font-headline text-headline-lg text-ink">${g.title}</h2>
          <p class="font-body text-body-lg text-ink-2">Exam-style quiz results · ${g.course}</p>
        </div>
        <div class="flex flex-wrap gap-gutter-sm">${exports(d)}</div>
      </div>
      <div class="grid grid-cols-3 gap-gutter-md pt-gutter-md border-t border-line">
        ${statCell(g.total, "Questions")}
        ${statCell(`${g.correct}/${g.total}`, "Confirmed correct")}
        ${statCell(`${g.meter}%`, "Readiness", true)}
      </div>
    </section>
    ${banner(ok && !g.keyword_graded ? "ok" : "warn", g.headline)}
    <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg">
      <div class="flex flex-wrap items-center justify-between gap-gutter-md">
        <div>
          <h2 class="font-headline text-headline-md text-ink">Expected points covered, by question</h2>
          <p class="font-body text-body-md text-ink-2">${g.context}</p>
        </div>
        <div class="flex flex-wrap items-center gap-gutter-md">
          <span class="flex items-center gap-1.5 font-label text-label-sm text-ink"><span class="w-2.5 h-2.5 rounded-full bg-primary"></span>Correct</span>
          <span class="flex items-center gap-1.5 font-label text-label-sm text-ink"><span class="w-2.5 h-2.5 rounded-full bg-warning"></span>Partly right</span>
          <span class="flex items-center gap-1.5 font-label text-label-sm text-ink"><span class="w-2.5 h-2.5 rounded-full bg-danger"></span>Missed</span>
          <span class="flex items-center gap-1.5 font-label text-label-sm text-ink-2"><span class="w-2.5 h-2.5 rounded-full bg-surface-2 border border-line"></span>Skipped or not reached</span>
        </div>
      </div>
      <div class="flex flex-col gap-gutter-md">
        ${g.items.map((it, i) => {
          const total = it.covered.length + it.missing.length || 1;
          const pct = it.status === "correct" ? 100 : Math.round((100 * it.covered.length) / total);
          return html`
            <div class="grid grid-cols-1 sm:grid-cols-12 items-center gap-2 sm:gap-4">
              <span class="sm:col-span-4 font-label text-label-lg text-ink truncate" title="${it.question}">Q${i + 1} · ${it.topic}</span>
              <div class="sm:col-span-6 h-3 rounded-full bg-surface-2 border border-line overflow-hidden flex" role="img" aria-label="${pct}% of expected points covered">
                <div class="${LABEL[it.status]} h-full" style="width:${it.status === "missed" ? Math.max(pct, 6) : pct}%"></div>
              </div>
              <span class="sm:col-span-2 sm:text-right">${statusPill(it.status)}</span>
            </div>`;
        })}
      </div>
    </section>
    <section class="flex flex-col gap-gutter-md">
      ${sectionHead("Questions and model answers", { count: g.items.length })}
      ${g.ai_note || g.ai_generated ? html`<p class="font-body text-body-md text-ink-2 -mt-2">The questions and model answers are AI-generated, so check anything surprising against your notes.</p>` : ""}
      <div class="bg-surface border border-line rounded-lg divide-y divide-line overflow-hidden">
        ${g.items.map((it, i) => html`
          <details class="p-4 group">
            <summary class="cursor-pointer list-none flex items-start justify-between gap-4">
              <div class="flex items-start gap-3 min-w-0">
                <span class="w-2.5 h-2.5 rounded-full ${STATUS_DOT[it.status]} mt-2 shrink-0" aria-hidden="true"></span>
                <div class="min-w-0 flex flex-col gap-1">
                  <div class="flex flex-wrap items-center gap-2"><h3 class="font-title text-title-md text-ink">Q${i + 1}. ${it.question}</h3>${statusPill(it.status)}</div>
                  <p class="font-body text-body-md text-ink-2">${it.topic}${it.attempts ? ` · ${it.attempts} attempt${it.attempts === 1 ? "" : "s"}` : ""}</p>
                </div>
              </div>
              ${icon("expand_more", "text-[20px] text-ink-2 shrink-0 group-open:rotate-180 transition-transform")}
            </summary>
            <div class="pl-5 pt-3 flex flex-col gap-2 font-body text-body-md">
              ${it.covered.length ? html`<p class="text-ink"><span class="font-label text-label-lg">Covered:</span> ${it.covered.join("; ")}</p>` : ""}
              ${it.missing.length && it.status !== "correct" ? html`<p class="text-ink"><span class="font-label text-label-lg">Missing:</span> ${it.missing.join("; ")}</p>` : ""}
              ${it.model_answer ? html`<p class="text-ink-2"><span class="font-label text-label-lg text-ink">Model answer:</span> ${it.model_answer}</p>`
                : html`<p class="text-ink-2">No model answer for offline questions.</p>`}
            </div>
          </details>`)}
      </div>
    </section>
    ${chartCard(d, g, "Answer by answer")}
    ${fallbacks(g.stats)}
    <div class="flex flex-wrap gap-gutter-sm">
      <a class="btn btn-secondary" href="#/chat/${d.id}">${icon("forum", "text-[18px]")}Back to the chat</a>
      <a class="btn btn-primary" href="#/quiz">${icon("quiz", "text-[18px]")}Take another quiz</a>
    </div>`;
}

export async function render(main, [id], ctx) {
  const d = await api(`/api/chats/${id}`);
  if (!ctx.alive()) return;
  setActiveNav("gaps");
  const title = d.kind === "quiz" ? "Quiz results" : "Lesson review";
  if (!d.gap_map) {
    mount(main, html`${appBar(title)}${page(emptyState("pending", "This chat is still going",
      "The gap map appears once the lesson or quiz ends. Keep going, or end it now to see where things stand.",
      html`<a class="btn btn-secondary" href="#/chat/${d.id}">${icon("forum", "text-[18px]")}Back to the chat</a>
           <button type="button" class="btn btn-primary" data-review-end>${icon("flag", "text-[18px]")}End it now</button>`))}`);
    const btn = main.querySelector("[data-review-end]");
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await api(`/api/chats/${d.id}/end`, { method: "POST" });
        refresh().catch(() => {});
        render(main, [id], ctx);
      } catch (err) {
        btn.disabled = false;
        toast(err.message, "error");
      }
    });
    return;
  }
  mount(main, html`${appBar(title, "", d.context)}${page(d.kind === "quiz" ? quizReview(d) : teachReview(d))}`);
}
