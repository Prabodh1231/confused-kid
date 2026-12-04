// Settings: model provider, API key, models, and lesson tuning.
import { api } from "../api.js";
import { html, mount } from "../html.js";
import { refresh, store } from "../store.js";
import { appBar, banner, icon, page, setBusy, toast } from "../ui.js";

const ABOUT = {
  mock: "No key needed. A scripted student and an offline keyword judge: good for trying the flow, not for grading.",
  openrouter: "Free models from openrouter.ai. Needs an OpenRouter key.",
  anthropic: "Claude models. Needs an Anthropic key.",
};

export async function render(main, _params, ctx) {
  const s = await refresh();
  if (!ctx.alive()) return;
  let chosen = s.provider.current;
  const keys = {};          // typed but not yet saved

  const draw = () => {
    const p = store.state.provider;
    const opt = p.options.find((o) => o.id === chosen);
    const l = store.state.lesson;
    const status = p.current === chosen && p.error
      ? banner("warn", `${p.error} Paste a key below, or choose offline mock.`)
      : p.current === chosen ? banner("ok", `Ready: ${p.label}`) : "";
    mount(main, html`
      ${appBar("Settings")}
      ${page(html`
        <form class="flex flex-col gap-gutter-xl" data-settings>
          <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg">
            <div class="flex flex-col gap-1">
              <h2 class="font-headline text-headline-md text-ink">Model provider</h2>
              <p class="font-body text-body-md text-ink-2">Each message goes to two separate model calls: the judge, then the student.</p>
            </div>
            <fieldset class="grid grid-cols-1 md:grid-cols-3 gap-gutter-sm">
              <legend class="sr-only">Provider</legend>
              ${p.options.map((o) => html`
                <label class="card-interactive p-4 flex gap-3 cursor-pointer has-[:checked]:border-primary has-[:checked]:bg-primary-soft/40">
                  <input type="radio" name="provider" value="${o.id}" class="mt-1 text-primary focus:ring-primary/30" ${o.id === chosen ? "checked" : ""}>
                  <span class="flex flex-col gap-1">
                    <span class="font-title text-title-md text-ink">${o.label}</span>
                    <span class="font-body text-body-md text-ink-2">${ABOUT[o.id] || ""}</span>
                  </span>
                </label>`)}
            </fieldset>
            ${opt.key_var ? html`
              <div class="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
                <label class="flex flex-col gap-1.5 md:col-span-2">
                  <span class="field-label">${opt.label} API key</span>
                  ${opt.key_from_env ? html`<p class="field-help">${icon("check_circle", "text-[16px] text-primary")} Using <code class="font-mono text-[13px]">${opt.key_var}</code> from the environment.</p>`
                    : html`<div class="flex flex-wrap gap-gutter-sm">
                        <input type="password" name="api_key" autocomplete="off" class="field flex-1 min-w-[16rem]" value="${keys[chosen] || ""}"
                          placeholder="${opt.has_key ? "A key is saved for this session. Type to replace it." : "Paste your key"}">
                        ${opt.has_key ? html`<button type="button" class="btn btn-secondary" data-forget>Forget key</button>` : ""}
                      </div>
                      <span class="field-help">Kept in this server's memory for your browser session only, never in the page. Or set ${opt.key_var} before launching.</span>`}
                </label>
                <label class="flex flex-col gap-1.5">
                  <span class="field-label">Student model</span>
                  <input type="text" name="student_model" class="field font-mono text-[13px]" value="${opt.student_model}" placeholder="${opt.default_student_model}">
                </label>
                <label class="flex flex-col gap-1.5">
                  <span class="field-label">Judge and generator model</span>
                  <input type="text" name="judge_model" class="field font-mono text-[13px]" value="${opt.judge_model}" placeholder="${opt.default_judge_model}">
                  <span class="field-help">Also writes syllabus lessons and quizzes, so pick one that follows JSON instructions well.${chosen === "openrouter" ? " Free models end in “:free”." : ""}</span>
                </label>
              </div>` : ""}
            ${status}
          </section>

          <section class="card p-5 md:p-6 flex flex-col gap-gutter-lg">
            <div class="flex flex-col gap-1">
              <h2 class="font-headline text-headline-md text-ink">Lesson settings</h2>
              <p class="font-body text-body-md text-ink-2">Changes apply to open chats too, except confirmations, which apply to the next lesson.</p>
            </div>
            <div class="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg">
              <label class="flex flex-col gap-1.5">
                <span class="field-label">Judge confidence threshold: <span class="tabular-nums" data-out="threshold">${l.threshold.toFixed(2)}</span></span>
                <input type="range" class="range" name="threshold" min="0.3" max="0.9" step="0.05" value="${l.threshold}">
                <span class="field-help">Below this, the student asks a clarifying question instead of trusting the verdict.</span>
              </label>
              <label class="flex flex-col gap-1.5">
                <span class="field-label">Max teaching turns: <span class="tabular-nums" data-out="max_turns">${l.max_turns}</span></span>
                <input type="range" class="range" name="max_turns" min="4" max="20" step="1" value="${l.max_turns}">
                <span class="field-help">The lesson ends after this many messages from you.</span>
              </label>
              <label class="flex flex-col gap-1.5">
                <span class="field-label">Judge confirmations to finish: <span class="tabular-nums" data-out="confirmations">${l.confirmations}</span></span>
                <input type="range" class="range" name="confirmations" min="1" max="3" step="1" value="${l.confirmations}">
                <span class="field-help">With 2, the student tests its new understanding with a tricky follow-up after the first confirmation.</span>
              </label>
            </div>
          </section>

          <div class="flex justify-end"><button type="submit" class="btn btn-primary">${icon("save", "text-[18px]")}Save settings</button></div>
        </form>

        <section class="card p-5 md:p-6 flex flex-col gap-gutter-md">
          <h2 class="font-headline text-headline-md text-ink">How it works</h2>
          <ul class="flex flex-col gap-2 font-body text-body-md text-ink list-disc pl-5">
            <li>The <b>judge</b> decides whether the hidden misconception is fixed (or your quiz answer is right) and returns <code class="font-mono text-[13px]">{resolved, confidence, missing_points}</code>. Then the <b>student</b> replies in character.</li>
            <li>The <b>meter only rises when the judge confirms it</b>, with confidence at or above ${l.threshold.toFixed(2)}.</li>
            <li>Low confidence makes the student ask you to clarify. Off-topic messages skip the judge. If an API call fails, the student uses a backup reply and the meter pauses.</li>
            <li><b>Syllabus</b>: upload your syllabus, pick a unit, then teach Sam (an AI-generated misconception) or let Sam quiz you.</li>
          </ul>
        </section>
      `, "max-w-4xl")}`);
    bind();
  };

  const bind = () => {
    const form = main.querySelector("[data-settings]");
    form.querySelectorAll("[name=provider]").forEach((r) => r.addEventListener("change", () => {
      const key = form.querySelector("[name=api_key]");
      if (key) keys[chosen] = key.value;
      chosen = r.value;
      draw();
    }));
    form.querySelectorAll("input[type=range]").forEach((r) => r.addEventListener("input", () => {
      const out = form.querySelector(`[data-out="${r.name}"]`);
      out.textContent = r.name === "threshold" ? Number(r.value).toFixed(2) : r.value;
    }));
    form.querySelector("[data-forget]")?.addEventListener("click", async () => {
      try {
        await api("/api/settings", { method: "POST", body: { provider: chosen, api_key: "" } });
        await refresh();
        toast("Forgot the key for this session.", "ok");
        draw();
      } catch (err) {
        toast(err.message, "error");
      }
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button[type=submit]");
      const val = (n) => form.querySelector(`[name=${n}]`)?.value;
      const body = {
        provider: chosen, threshold: Number(val("threshold")), max_turns: Number(val("max_turns")),
        confirmations: Number(val("confirmations")),
      };
      if (val("api_key")) body.api_key = val("api_key");
      if (val("student_model") != null) {
        body.student_model = val("student_model");
        body.judge_model = val("judge_model");
      }
      setBusy(btn, true, "Saving…");
      try {
        await api("/api/settings", { method: "POST", body });
        delete keys[chosen];
        await refresh();
        const p = store.state.provider;
        toast(p.error ? p.error : `Saved. Using ${p.label}.`, p.error ? "warn" : "ok");
        draw();
      } catch (err) {
        setBusy(btn, false);
        toast(err.message, "error");
      }
    });
  };

  draw();
}
