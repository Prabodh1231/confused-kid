// Shared pieces built from the Stitch "Breeze" markup: app bar, cards, avatars, meters, chips, toasts.
import { html, raw } from "./html.js";

export const icon = (name, cls = "text-[20px]") =>
  html`<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;

const SUBJECTS = {
  Physics: { icon: "science", cls: "bg-primary-soft text-on-primary-soft" },
  Biology: { icon: "eco", cls: "bg-secondary-soft text-ink" },
  Math: { icon: "calculate", cls: "bg-tertiary-soft text-ink" },
  Surprise: { icon: "casino", cls: "bg-surface-2 text-ink border border-line" },
};
const COURSE = { icon: "menu_book", cls: "bg-surface-2 text-ink border border-line" };

export function subjectStyle(subject, origin = "bank") {
  return origin === "bank" && SUBJECTS[subject] ? SUBJECTS[subject] : SUBJECTS[subject] || COURSE;
}

export function subjectIcon(subject, origin, size = "w-11 h-11", iconSize = "text-[22px]") {
  const s = subjectStyle(subject, origin);
  return html`<span class="${size} rounded-full ${s.cls} flex items-center justify-center shrink-0">${icon(s.icon, iconSize)}</span>`;
}

const PERSONA_STYLE = { kid: "bg-primary-soft", classmate: "bg-secondary-soft" };

export function avatar(persona, size = "w-10 h-10 text-[20px]") {
  return html`<span class="${size} ${PERSONA_STYLE[persona.key] || "bg-surface-2"} rounded-full flex items-center justify-center shrink-0 select-none" role="img" aria-label="${persona.name}">${persona.avatar}</span>`;
}

export function youAvatar(size = "w-8 h-8") {
  return html`<span class="${size} rounded-full bg-inverse text-on-inverse flex items-center justify-center shrink-0 font-label text-label-sm" aria-hidden="true">You</span>`;
}

export function personaLabel(persona) {
  return persona.role ? `${persona.name} (${persona.role})` : persona.name;
}

/** The App Bar at the top of every screen (Stitch: header with h1 and icon buttons). */
export function appBar(title, actions = "", subtitle = "") {
  return html`
    <header class="px-gutter-md md:px-gutter-xl py-gutter-md md:py-gutter-lg border-b border-line bg-surface flex items-center justify-between gap-gutter-md">
      <div class="flex items-center gap-gutter-sm min-w-0">
        <button type="button" class="btn-icon md:hidden shrink-0" data-action="open-nav" aria-label="Open navigation">${icon("menu")}</button>
        <div class="min-w-0">
          <h1 class="font-headline text-headline-md md:text-headline-lg text-ink truncate">${title}</h1>
          ${subtitle ? html`<p class="font-body text-body-md text-ink-2 truncate">${subtitle}</p>` : ""}
        </div>
      </div>
      <div class="flex items-center gap-gutter-sm shrink-0">${actions}</div>
    </header>`;
}

export function page(content, width = "max-w-5xl") {
  return html`<main class="p-gutter-md md:p-gutter-xl ${width} w-full flex flex-col gap-gutter-xl enter">${content}</main>`;
}

export function countBadge(n) {
  return html`<span role="status" class="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full bg-surface-2 text-ink font-label text-label-sm tabular-nums">${n}</span>`;
}

export function sectionHead(title, { count, link, linkLabel = "View all" } = {}) {
  return html`
    <div class="flex items-center justify-between gap-gutter-md">
      <div class="flex items-center gap-gutter-sm">
        <h2 class="font-headline text-headline-md text-ink">${title}</h2>
        ${count != null ? countBadge(count) : ""}
      </div>
      ${link ? html`<a href="${link}" class="inline-flex items-center gap-1 font-label text-label-lg text-on-primary-soft hover:underline">${linkLabel}${icon("chevron_right", "text-[18px]")}</a>` : ""}
    </div>`;
}

const BANNERS = {
  ok: { cls: "bg-primary-soft border-primary/30 text-on-primary-soft", icon: "check_circle" },
  info: { cls: "bg-surface-2 border-line text-ink", icon: "info" },
  warn: { cls: "bg-warning-soft border-warning/40 text-ink", icon: "warning" },
  error: { cls: "bg-danger-soft border-danger/30 text-ink", icon: "error" },
};

export function banner(kind, text, actions = "") {
  const b = BANNERS[kind] || BANNERS.info;
  const tint = { warn: "text-warning", error: "text-danger" }[kind] || "";
  return html`
    <div class="border rounded-lg px-4 py-3 flex flex-wrap items-center gap-3 ${b.cls}" role="${kind === "error" || kind === "warn" ? "alert" : "status"}">
      <span class="${tint}">${icon(b.icon)}</span>
      <p class="flex-1 min-w-[12rem] font-body text-body-md">${text}</p>
      ${actions}
    </div>`;
}

export function emptyState(iconName, title, body, actions = "") {
  return html`
    <div class="card px-6 py-10 flex flex-col items-center text-center gap-3">
      <span class="w-12 h-12 rounded-full bg-surface-2 border border-line flex items-center justify-center">${icon(iconName, "text-[24px] text-ink-2")}</span>
      <h3 class="font-title text-title-md text-ink">${title}</h3>
      <p class="font-body text-body-md text-ink-2 max-w-md text-pretty">${body}</p>
      ${actions ? html`<div class="flex flex-wrap justify-center gap-gutter-sm pt-1">${actions}</div>` : ""}
    </div>`;
}

/** Meter: label, bar and percentage. ``from`` animates the bar from an earlier value. */
export function meter(value, label, { from = null, caption = "", width = "w-32" } = {}) {
  const start = from == null ? value : from;
  return html`
    <div class="flex flex-col items-end gap-1" title="${caption ? caption + ". " : ""}Rises only when the judge confirms.">
      <span class="font-label text-label-sm text-ink-2">${label}</span>
      <div class="flex items-center gap-2">
        <div class="${width} h-2 rounded-full bg-surface border border-line overflow-hidden" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${value}" aria-label="${label}">
          <div class="h-full bg-primary rounded-full meter-fill" style="width:${start}%" data-to="${value}"></div>
        </div>
        <span class="font-label text-label-lg text-on-primary-soft tabular-nums w-10 text-right">${value}%</span>
      </div>
    </div>`;
}

/** Start meter animations rendered with a ``from`` value. */
export function animateMeters(root) {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    root.querySelectorAll(".meter-fill[data-to]").forEach((el) => { el.style.width = `${el.dataset.to}%`; });
  }));
}

export function statCell(value, label, accent = false) {
  return html`
    <div class="flex flex-col gap-0.5">
      <span class="font-headline text-headline-md ${accent ? "text-on-primary-soft" : "text-ink"} tabular-nums">${value}</span>
      <span class="font-body text-body-md text-ink-2">${label}</span>
    </div>`;
}

export function statTile(label, value, note) {
  return html`
    <article class="card p-5 flex flex-col gap-1">
      <span class="font-label text-label-sm text-ink-2">${label}</span>
      <p class="font-headline text-headline-lg text-ink tabular-nums">${value}</p>
      <p class="font-body text-body-md text-ink-2">${note}</p>
    </article>`;
}

const STATUS = {
  covered: ["Landed", "bg-primary-soft text-on-primary-soft"],
  missing: ["Missing", "bg-warning text-on-warning"],
  unassessed: ["Not reached", "bg-surface-2 text-ink-2 border border-line"],
  correct: ["Correct", "bg-primary-soft text-on-primary-soft"],
  partial: ["Partly right", "bg-warning-soft text-ink border border-warning/40"],
  missed: ["Missed", "bg-danger text-on-danger"],
  skipped: ["Skipped", "bg-surface-2 text-ink border border-line"],
  unanswered: ["Not reached", "bg-surface-2 text-ink-2 border border-line"],
};

export function statusPill(status) {
  const [label, cls] = STATUS[status] || [status, "bg-surface-2 text-ink"];
  return html`<span class="pill ${cls}">${label}</span>`;
}

export const STATUS_DOT = {
  missed: "bg-danger", missing: "bg-danger", skipped: "bg-warning", partial: "bg-warning",
  unassessed: "bg-line", unanswered: "bg-line", correct: "bg-primary", covered: "bg-primary",
};

/** One chat as a Stitch card-interactive row. */
export function chatRow(c) {
  let state;
  if (c.is_active) {
    state = c.badge ? html`<span class="pill bg-primary-soft text-on-primary-soft tabular-nums">${c.badge}</span>`
      : html`<span class="pill bg-surface-2 text-ink-2 border border-line">In progress</span>`;
  } else if (c.done) {
    state = html`<span class="pill bg-primary-soft text-on-primary-soft">${icon("done_all", "text-[14px]")}${c.kind === "quiz" ? "All correct" : "Fixed"}</span>`;
  } else {
    state = html`<span class="pill bg-surface-2 text-ink border border-line">${icon("map", "text-[14px]")}Gap map ready</span>`;
  }
  const href = c.is_active ? `#/chat/${c.id}` : `#/review/${c.id}`;
  return html`
    <a href="${href}" class="card-interactive p-4 md:p-5 flex items-center justify-between gap-gutter-md">
      <div class="flex items-center gap-gutter-md min-w-0">
        ${subjectIcon(c.subject, c.origin)}
        <div class="min-w-0 flex flex-col gap-0.5">
          <h3 class="font-title text-title-md text-ink truncate">${c.kind === "quiz" ? "Quiz: " : ""}${c.title}</h3>
          <p class="font-body text-body-md text-ink-2 truncate">${c.preview}</p>
        </div>
      </div>
      <div class="flex items-center gap-gutter-sm md:gap-gutter-md shrink-0">
        ${state}
        <span class="hidden sm:flex items-center gap-2 px-3 py-1 rounded-full bg-surface-2 border border-line">
          ${avatar(c.persona, "w-5 h-5 text-[12px]")}<span class="font-label text-label-sm text-ink">${c.persona.name}</span>
        </span>
        ${icon("chevron_right", "text-[20px] text-ink-2")}
      </div>
    </a>`;
}

export function subjectCards(subjects, { disabled = false } = {}) {
  const items = [...subjects.map((s) => ({ name: s.name, note: `${s.count} hidden misconceptions` })),
    { name: "Surprise", note: "Any subject" }];
  return html`
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-sm">
      ${items.map((s) => html`
        <button type="button" data-action="start-lesson" data-subject="${s.name}" ${raw(disabled ? "disabled" : "")}
          class="card-interactive p-4 flex items-center gap-gutter-md text-left disabled:opacity-50 disabled:cursor-not-allowed">
          ${subjectIcon(s.name, "bank")}
          <span class="min-w-0 flex flex-col">
            <span class="font-title text-title-md text-ink">${s.name}</span>
            <span class="font-body text-body-md text-ink-2">${s.note}</span>
          </span>
        </button>`)}
    </div>`;
}

export function fmtTime(ts) {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

// ---------------------------------------------------------------- toasts and confetti
export function toast(text, kind = "info") {
  const host = document.getElementById("toasts");
  const el = document.createElement("div");
  const tone = { error: "border-danger/40", ok: "border-primary/40", info: "border-line", warn: "border-warning/50" }[kind] || "border-line";
  const ic = { error: "error", ok: "check_circle", warn: "warning", info: "info" }[kind] || "info";
  const tint = { error: "text-danger", ok: "text-primary", warn: "text-warning" }[kind] || "text-ink-2";
  el.className = `pointer-events-auto enter max-w-sm card ${tone} shadow-lift px-4 py-3 flex items-start gap-3`;
  el.setAttribute("role", kind === "error" ? "alert" : "status");
  el.innerHTML = String(html`<span class="${tint} mt-0.5">${icon(ic)}</span><p class="flex-1 font-body text-body-md text-ink">${text}</p>
    <button type="button" class="text-ink-2 hover:text-ink" aria-label="Dismiss">${icon("close", "text-[18px]")}</button>`);
  const remove = () => el.remove();
  el.querySelector("button").addEventListener("click", remove);
  host.appendChild(el);
  setTimeout(remove, kind === "error" ? 9000 : 5000);
}

export function confetti() {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const colors = ["#00A24E", "#7A72D1", "#EBA650", "#DBFCE1", "#FFD35C"];
  for (let i = 0; i < 70; i++) {
    const p = document.createElement("span");
    p.className = "confetti";
    p.style.left = `${Math.random() * 100}vw`;
    p.style.background = colors[i % colors.length];
    p.style.setProperty("--dx", `${(Math.random() - 0.5) * 30}vw`);
    p.style.setProperty("--t", `${1.8 + Math.random() * 1.6}s`);
    p.style.animationDelay = `${Math.random() * 0.4}s`;
    document.body.appendChild(p);
    setTimeout(() => p.remove(), 4200);
  }
}

export function setBusy(button, busy, label) {
  if (!button) return;
  if (busy) {
    button.dataset.label = button.innerHTML;
    button.disabled = true;
    button.innerHTML = String(html`<span class="spinner" aria-hidden="true"></span><span>${label || "Working…"}</span>`);
  } else {
    button.disabled = false;
    if (button.dataset.label) button.innerHTML = button.dataset.label;
  }
}
