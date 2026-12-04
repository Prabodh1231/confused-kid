// Boot, hash router, sidebar and actions shared by several screens.
import { api } from "./api.js";
import { html, mount } from "./html.js";
import { refresh, store } from "./store.js";
import { appBar, banner, icon, page, toast } from "./ui.js";
import * as chat from "./views/chat.js";
import * as dashboard from "./views/dashboard.js";
import * as gaps from "./views/gaps.js";
import * as quiz from "./views/quiz.js";
import * as review from "./views/review.js";
import * as settings from "./views/settings.js";
import * as syllabus from "./views/syllabus.js";
import * as teaching from "./views/teaching.js";

const main = document.getElementById("main");
const sidebar = document.getElementById("sidebar");
const overlay = document.getElementById("nav-overlay");

const ROUTES = [
  [/^$/, dashboard, "dashboard"],
  [/^teach$/, teaching, "teach"],
  [/^chat\/([\w-]+)$/, chat, "teach"],
  [/^quiz$/, quiz, "quiz"],
  [/^gaps$/, gaps, "gaps"],
  [/^review\/([\w-]+)$/, review, "gaps"],
  [/^syllabus$/, syllabus, "syllabus"],
  [/^settings$/, settings, "settings"],
];

let routeToken = 0;

export function setActiveNav(key) {
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === key) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

export function navigate(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

async function route() {
  closeNav();
  const path = location.hash.replace(/^#\/?/, "").replace(/\/$/, "");
  const token = ++routeToken;
  const match = ROUTES.map(([re, view, nav]) => [path.match(re), view, nav]).find(([m]) => m);
  const ctx = { alive: () => token === routeToken };
  if (!match) {
    setActiveNav("");
    mount(main, html`${appBar("Not found")}${page(html`<p class="font-body text-body-lg text-ink-2">There's nothing at this address. <a class="text-on-primary-soft underline" href="#/">Go to the dashboard</a>.</p>`)}`);
    return;
  }
  const [m, view, nav] = match;
  setActiveNav(nav);
  window.scrollTo(0, 0);
  try {
    await view.render(main, m.slice(1), ctx);
  } catch (e) {
    if (!ctx.alive()) return;
    mount(main, html`${appBar("Something went wrong")}${page(banner("error", e.message || String(e),
      html`<a class="btn btn-secondary btn-sm" href="#/">Dashboard</a>`))}`);
  }
}

// ---------------------------------------------------------------- sidebar
function renderModelStatus() {
  const p = store.state?.provider;
  const el = document.getElementById("model-status");
  if (!p || !el) return;
  const label = p.options.find((o) => o.id === p.current)?.label || p.current;
  el.innerHTML = String(p.error
    ? html`<span class="text-danger">${icon("error", "text-[14px]")} Needs a key</span>`
    : html`<span class="inline-block w-2 h-2 rounded-full bg-primary mr-1 align-middle"></span>${label}`);
}

function openNav() {
  sidebar.classList.add("translate-x-0");
  sidebar.classList.remove("-translate-x-full");
  overlay.hidden = false;
}

function closeNav() {
  sidebar.classList.remove("translate-x-0");
  sidebar.classList.add("-translate-x-full");
  overlay.hidden = true;
}

// ---------------------------------------------------------------- shared actions
export async function startLesson(subject, lessonId) {
  const body = lessonId ? { lesson_id: lessonId } : { subject };
  const d = await api("/api/chats", { method: "POST", body });
  if (d.notice) toast(d.notice, "info");
  chat.prime(d);
  await refresh();
  navigate(`#/chat/${d.id}`);
}

document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-action]");
  if (!el) return;
  const action = el.dataset.action;
  if (action === "open-nav") openNav();
  if (action === "start-lesson") {
    e.preventDefault();
    if (el.disabled) return;
    el.disabled = true;
    try {
      await startLesson(el.dataset.subject);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      el.disabled = false;
    }
  }
  if (action === "use-mock") {
    e.preventDefault();
    try {
      await api("/api/settings", { method: "POST", body: { provider: "mock" } });
      await refresh();
      toast("Switched to offline mock mode.", "ok");
      route();
    } catch (err) {
      toast(err.message, "error");
    }
  }
});

overlay.addEventListener("click", closeNav);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeNav(); });
document.addEventListener("ck:state", renderModelStatus);
window.addEventListener("hashchange", route);

async function boot() {
  try {
    await refresh();
  } catch (e) {
    mount(main, html`${appBar("Confused Kid")}${page(banner("error", e.message))}`);
    return;
  }
  // Deep link for demos: ?lesson=<misconception id> starts that lesson directly.
  const lesson = new URLSearchParams(location.search).get("lesson");
  if (lesson) {
    history.replaceState(null, "", location.pathname + location.hash);
    try {
      await startLesson(null, lesson);
      return;
    } catch (e) {
      toast(e.message, "error");
    }
  }
  route();
}

boot();
