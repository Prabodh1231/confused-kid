// A chat with Milo or Sam (Stitch: teaching). Used for lessons and quizzes.
import { api } from "../api.js";
import { setActiveNav } from "../app.js";
import { html, mount } from "../html.js";
import { refresh, setShowJudge, store } from "../store.js";
import { animateMeters, appBar, avatar, banner, confetti, fmtTime, icon, meter, personaLabel, statusPill, toast,
  youAvatar } from "../ui.js";

let primed = null;

/** Hand over the detail returned when a chat was created, so the chat screen needn't fetch it again. */
export function prime(detail) {
  primed = detail;
}

export async function render(main, [id], ctx) {
  const d = primed?.id === id ? primed : await api(`/api/chats/${id}`);
  primed = null;
  if (!ctx.alive()) return;
  setActiveNav(d.kind === "quiz" ? "quiz" : "teach");
  new ChatView(main, d, ctx).mount();
}

const CHIP_TONE = {
  ok: "bg-primary-soft text-on-primary-soft border-primary/25",
  warn: "bg-warning-soft text-ink border-warning/40",
  err: "bg-danger-soft text-ink border-danger/30",
  neutral: "bg-surface-2 text-ink-2 border-line",
};
const CHIP_ICON_TONE = { ok: "", warn: "text-warning", err: "text-danger", neutral: "" };

function chip(c) {
  return html`
    <div class="flex justify-center enter">
      <p class="inline-flex items-start gap-2 max-w-xl px-3.5 py-2 rounded-lg border font-body text-[13px] leading-5 ${CHIP_TONE[c.kind] || CHIP_TONE.neutral}">
        <span class="${CHIP_ICON_TONE[c.kind] || ""} mt-px">${icon(c.icon, "text-[16px]")}</span><span>${c.text}</span>
      </p>
    </div>`;
}

function verdictChip(v) {
  const missing = v.missing_points.length ? v.missing_points.join(", ") : "none";
  return html`
    <div class="flex justify-center">
      <p class="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-secondary/40 bg-secondary-soft font-mono text-[11.5px] text-ink">
        ${icon("gavel", "text-[14px]")}<span>judge → resolved=${String(v.resolved)} · confidence=${v.confidence.toFixed(2)} · missing_points=[${missing}]</span>
      </p>
    </div>`;
}

function theirs(text, persona, at, typing = false) {
  return html`
    <div class="flex items-end gap-3 max-w-2xl enter">
      ${avatar(persona, "w-8 h-8 text-[16px]")}
      <div class="bg-surface-2 border border-line rounded-lg rounded-bl-sm px-4 py-3 min-w-0">
        ${typing ? html`<span class="typing-dots inline-flex gap-1 py-1" aria-label="${persona.name} is typing"><i></i><i></i><i></i></span>`
          : html`<p class="font-body text-body-md text-ink text-pretty whitespace-pre-wrap break-words">${text}</p>
                 <span class="block mt-1 font-label text-[11px] text-ink-2">${fmtTime(at)}</span>`}
      </div>
    </div>`;
}

function mine(text, at, sent = false) {
  return html`
    <div class="flex items-end justify-end gap-3 max-w-2xl self-end enter">
      <div class="bg-primary-soft border border-primary/20 rounded-lg rounded-br-sm px-4 py-3 min-w-0">
        <p class="font-body text-body-md text-on-primary-soft text-pretty whitespace-pre-wrap break-words">${text}</p>
        <span class="flex justify-end items-center gap-1 mt-1 font-label text-[11px] text-on-primary-soft/70">${fmtTime(at)}
          ${icon(sent ? "check" : "done_all", "text-[14px]")}</span>
      </div>
      ${youAvatar()}
    </div>`;
}

function keyIdeas(points) {
  return html`
    <ul class="flex flex-col divide-y divide-line border border-line rounded-md">
      ${points.map((p) => html`
        <li class="flex items-center justify-between gap-3 px-4 py-2.5">
          <span class="font-body text-body-md text-ink">${p.text}</span>${statusPill(p.status)}
        </li>`)}
    </ul>`;
}

function summaryCard(d) {
  const g = d.gap_map;
  const ok = d.done;
  const keywordOnly = d.kind === "quiz" ? g.keyword_graded : g.keyword_confirmations;
  const reason = d.kind === "teach" && !ok ? ({ max_turns: "Out of turns. ", ended_by_user: "Lesson ended. " }[g.end_reason] || "") : "";
  const again = d.origin === "bank"
    ? html`<button type="button" class="btn btn-secondary" data-action="start-lesson" data-subject="${d.subject}">${icon("add", "text-[18px]")}Teach another concept</button>`
    : html`<a class="btn btn-secondary" href="#/syllabus">${icon("description", "text-[18px]")}Back to my syllabus</a>`;
  let body;
  if (d.kind === "quiz") {
    body = html`
      ${g.weak_topics.length ? html`<div class="flex flex-wrap items-center gap-2"><span class="font-label text-label-sm text-ink-2 w-full">Topics to review</span>
        ${g.weak_topics.map((t) => html`<span class="pill bg-danger-soft text-ink border border-danger/30">${t}</span>`)}</div>` : ""}
      ${g.not_reached.length ? html`<div class="flex flex-wrap items-center gap-2"><span class="font-label text-label-sm text-ink-2 w-full">Not reached</span>
        ${g.not_reached.map((t) => html`<span class="pill bg-surface-2 text-ink-2 border border-line">${t}</span>`)}</div>` : ""}`;
  } else {
    body = keyIdeas(g.points);
  }
  return html`
    <article class="card p-5 md:p-6 flex flex-col gap-gutter-md enter" aria-label="Gap map summary">
      <div class="flex items-center gap-3">
        <span class="w-11 h-11 rounded-full bg-primary-soft text-on-primary-soft flex items-center justify-center shrink-0">${icon(d.kind === "quiz" ? "assignment_turned_in" : "map", "text-[22px]")}</span>
        <div class="min-w-0">
          <h3 class="font-title text-title-md text-ink">${d.kind === "quiz" ? "Quiz gap map" : "Gap map"}</h3>
          <p class="font-body text-body-md text-ink-2 truncate">${d.kind === "quiz" ? `${g.context} · readiness ${g.meter}%` : `${g.subject} · ${g.concept} · meter ${g.meter}%`}</p>
        </div>
      </div>
      ${banner(ok && !keywordOnly ? "ok" : "warn", reason + g.headline)}
      ${d.kind === "teach" ? html`<p class="font-body text-body-md text-ink"><span class="font-label text-label-lg">${d.persona.name}'s hidden misconception:</span> “${g.misconception}”</p>` : ""}
      ${body}
      <div class="flex flex-wrap gap-gutter-sm pt-1">
        <a class="btn btn-primary" href="#/review/${d.id}">${icon("analytics", "text-[18px]")}${d.kind === "quiz" ? "See quiz results" : "Open full gap map"}</a>
        ${again}
      </div>
    </article>`;
}

class ChatView {
  constructor(main, d, ctx) {
    this.main = main;
    this.d = d;
    this.ctx = ctx;
    this.pendingText = null;
  }

  get busy() {
    return this.pendingText !== null || this.d.busy;
  }

  mount() {
    const d = this.d;
    const subtitle = d.kind === "quiz" ? `Quiz · ${d.context}` : d.context;
    mount(this.main, html`
      <div class="flex-1 flex flex-col" data-chat-root>
        <div data-region="appbar">${appBar(d.title, "", subtitle)}</div>
        <div class="flex-1 w-full max-w-4xl flex flex-col px-gutter-md md:px-gutter-xl">
          <div data-region="status" class="sticky top-0 z-10 bg-surface pt-gutter-md md:pt-gutter-lg pb-gutter-sm"></div>
          <div data-region="alert" class="empty:hidden pb-gutter-sm"></div>
          <section data-region="thread" aria-label="Chat with ${d.persona.name}" aria-live="polite" class="flex flex-col gap-gutter-md py-gutter-md"></section>
          <form data-region="composer" class="sticky bottom-0 z-10 mt-auto bg-surface border-t border-line py-gutter-md flex items-center gap-gutter-sm">
            <label for="composer-input" class="sr-only">Message to ${d.persona.name}</label>
            <input id="composer-input" type="text" maxlength="1500" autocomplete="off"
              class="flex-1 min-w-0 rounded-full border border-line bg-surface-2 px-5 py-3 font-body text-body-md text-ink placeholder:text-ink-2 focus:border-primary focus:bg-surface focus:outline-none focus:ring-2 focus:ring-primary/20 transition-colors duration-state-change disabled:opacity-60 disabled:cursor-not-allowed">
            <button type="submit" class="btn btn-primary py-3">${icon("send")}<span class="hidden sm:inline">Send</span></button>
          </form>
        </div>
      </div>`);
    this.root = this.main.querySelector("[data-chat-root]");
    this.region = (name) => this.root.querySelector(`[data-region="${name}"]`);
    this.input = this.root.querySelector("#composer-input");
    this.region("composer").addEventListener("submit", (e) => {
      e.preventDefault();
      const text = this.input.value.trim();
      if (text) this.send(text);
    });
    this.root.addEventListener("click", (e) => this.onClick(e));
    this.renderAll();
    this.scrollToEnd(false);
    if (this.d.is_active) this.input.focus({ preventScroll: true });
    if (this.d.busy) this.poll();
  }

  renderAll(from = null) {
    this.renderActions();
    this.renderStatus(from);
    this.renderAlert();
    this.renderThread();
    this.renderComposer();
  }

  renderActions() {
    const d = this.d;
    const judge = html`<button type="button" class="btn-icon" data-chat="judge" aria-pressed="${String(store.showJudge)}"
      title="Show the judge's verdicts (spoilers)" aria-label="Show judge verdicts">${icon("gavel")}</button>`;
    const main = d.is_active
      ? html`<button type="button" class="btn btn-secondary btn-sm" data-chat="end" ${this.busy ? "disabled" : ""}>${icon("flag", "text-[18px]")}<span class="hidden sm:inline">End ${d.kind === "quiz" ? "quiz" : "lesson"}</span></button>`
      : html`<a class="btn btn-primary btn-sm" href="#/review/${d.id}">${icon("analytics", "text-[18px]")}<span class="hidden sm:inline">Gap map</span></a>`;
    const slot = this.region("appbar").querySelector("header > div:last-child");
    slot.innerHTML = String(html`${judge}${main}`);
  }

  renderStatus(from = null) {
    const d = this.d;
    let line;
    if (this.busy) line = html`<span class="text-on-primary-soft font-label text-label-lg">typing…</span>`;
    else if (!d.is_active) line = d.kind === "quiz" ? "Quiz finished" : "Lesson finished";
    else line = html`<span class="inline-block w-2 h-2 rounded-full bg-primary mr-1.5 align-middle"></span>Online · ${d.subject}`;
    let steps = "";
    if (d.meter_steps) {
      steps = html`<div class="flex justify-end gap-2 font-label text-[11px] text-ink-2">${d.meter_steps.labels.map((l, i) =>
        html`<span class="${i <= d.meter_steps.reached ? "text-ink" : ""}">${i ? "· " : ""}${l}</span>`)}</div>`;
    } else {
      steps = html`<div class="text-right font-label text-[11px] text-ink-2">${d.meter_caption}</div>`;
    }
    const first = d.mission.indexOf(". ");
    const missionHead = first > 0 ? d.mission.slice(0, first + 1) : d.mission;
    const missionRest = first > 0 ? d.mission.slice(first + 2) : "";
    this.region("status").innerHTML = String(html`
      <div class="bg-surface-2 border border-line rounded-lg px-4 md:px-5 py-3 flex flex-wrap items-center justify-between gap-x-gutter-md gap-y-2">
        <div class="flex items-center gap-3 min-w-0">
          ${avatar(d.persona)}
          <div class="min-w-0">
            <p class="font-title text-title-md text-ink truncate">${personaLabel(d.persona)}</p>
            <p class="font-body text-body-md text-ink-2 truncate">${line}</p>
          </div>
        </div>
        <div class="flex flex-col gap-0.5">
          ${meter(d.meter, `${d.meter_label} (AI Judge)`, { from, caption: d.meter_caption })}
          ${steps}
        </div>
      </div>
      <p class="flex gap-2.5 items-start pt-3 px-1 font-body text-body-md text-ink-2">
        <span class="w-1 self-stretch rounded-full bg-primary shrink-0"></span>
        <span><span class="font-label text-label-lg text-ink">${d.kind === "quiz" ? "Quiz" : "Your mission"}:</span> ${missionHead}
          <span class="hidden sm:inline">${missionRest}</span></span>
      </p>`);
    animateMeters(this.region("status"));
  }

  renderAlert() {
    const msgs = [];
    const p = store.state?.provider;
    if (this.d.is_active && p?.error) msgs.push(`${p.error} Paste a key in Settings, or switch to offline mock mode.`);
    else if (this.d.alert) msgs.push(this.d.alert);
    this.region("alert").innerHTML = msgs.length ? String(banner("warn", msgs[0], html`
      <button type="button" class="btn btn-primary btn-sm" data-action="use-mock">Use offline mock mode</button>`)) : "";
  }

  renderThread() {
    const d = this.d;
    const parts = [
      html`<div class="flex justify-center"><span class="pill bg-surface-2 text-ink-2 border border-line uppercase tracking-wide">Today</span></div>`,
      chip({ kind: "neutral", icon: d.kind === "quiz" ? "assignment" : "lock", text: d.intro }),
    ];
    for (const m of d.messages) {
      if (m.role === "teacher") {
        parts.push(mine(m.text, m.at));
        parts.push(...m.chips.map(chip));
        if (store.showJudge && m.verdict) parts.push(verdictChip(m.verdict));
      } else {
        parts.push(theirs(m.text, d.persona, m.at));
      }
    }
    if (this.pendingText !== null) parts.push(mine(this.pendingText, Date.now() / 1000, true));
    if (this.busy) parts.push(theirs("", d.persona, 0, true));
    if (d.end_chip) {
      parts.push(html`<div class="flex justify-center"><p class="pill px-3.5 py-1.5 ${d.end_chip.ok ? "bg-primary-soft text-on-primary-soft" : "bg-surface-2 text-ink border border-line"}">
        ${icon(d.end_chip.ok ? "celebration" : "flag", "text-[16px]")}${d.end_chip.text}</p></div>`);
    }
    if (d.gap_map) parts.push(summaryCard(d));
    this.region("thread").innerHTML = String(html`${parts}`);
  }

  renderComposer() {
    const d = this.d;
    const blocked = !d.is_active || Boolean(store.state?.provider?.error);
    this.input.disabled = blocked || this.busy;
    this.input.placeholder = !d.is_active ? "Finished. Start a new chat."
      : d.kind === "quiz" ? "Type your answer (or “skip”)" : `Explain it to ${d.persona.name}…`;
    this.region("composer").querySelector("button").disabled = blocked || this.busy;
  }

  scrollToEnd(smooth = true) {
    requestAnimationFrame(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: smooth ? "smooth" : "auto" }));
  }

  async send(text) {
    if (this.busy) return;
    this.pendingText = text;
    this.input.value = "";
    this.renderAll();
    this.scrollToEnd();
    const wasActive = this.d.is_active;
    try {
      const d = await api(`/api/chats/${this.d.id}/messages`, { method: "POST", body: { text } });
      this.pendingText = null;
      if (!this.ctx.alive()) return;
      this.d = d;
      this.renderAll(d.meter_before);
      if (wasActive && !d.is_active && d.done) confetti();
      if (d.is_active) this.input.focus({ preventScroll: true });
      refresh().then(() => this.renderAlert()).catch(() => {});
    } catch (e) {
      this.pendingText = null;
      if (!this.ctx.alive()) return;
      this.renderAll();
      this.input.value = text;
      toast(e.message, "error");
    }
    this.scrollToEnd();
  }

  async poll() {
    // Another tab (or an earlier visit to this screen) is still waiting on a reply: check back until it lands.
    while (this.ctx.alive() && this.d.busy) {
      await new Promise((r) => setTimeout(r, 1500));
      try {
        this.d = await api(`/api/chats/${this.d.id}`);
      } catch {
        return;
      }
      if (this.ctx.alive()) this.renderAll();
    }
    this.scrollToEnd();
  }

  async onClick(e) {
    const el = e.target.closest("[data-chat]");
    if (!el) return;
    if (el.dataset.chat === "judge") {
      setShowJudge(!store.showJudge);
      this.renderActions();
      this.renderThread();
    }
    if (el.dataset.chat === "end") {
      el.disabled = true;
      try {
        this.d = await api(`/api/chats/${this.d.id}/end`, { method: "POST" });
        if (!this.ctx.alive()) return;
        this.renderAll();
        this.scrollToEnd();
        refresh().catch(() => {});
      } catch (err) {
        el.disabled = false;
        toast(err.message, "error");
      }
    }
  }
}
