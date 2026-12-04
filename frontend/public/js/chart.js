// Turn-by-turn chart: judge confidence (dots, coloured by outcome) and the meter (step line).
import { esc, html, raw } from "./html.js";

const OUTCOMES = {
  Resolved: "#00A24E", Correct: "#00A24E", "Not resolved": "#D32F34", "Not yet": "#D32F34",
  "Unsure (clarify)": "#C97D00", "Judge unavailable": "#66686D", "Off-topic": "#A9AEB4", Skipped: "#A9AEB4",
};

export function timelineChart(timeline, threshold, meterLabel = "Meter") {
  if (!timeline.length) {
    return html`<p class="font-body text-body-md text-ink-2">No turns yet, so there's nothing to chart.</p>`;
  }
  const W = 640, H = 230, L = 36, R = 14, T = 12, B = 28;
  const iw = W - L - R, ih = H - T - B, n = timeline.length, step = iw / n;
  const x = (i) => L + step * (i + 0.5);
  const y = (v) => T + ih * (1 - Math.max(0, Math.min(100, v)) / 100);
  const parts = [];

  for (const v of [0, 25, 50, 75, 100]) {
    parts.push(`<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#E2E4E7" ${v ? 'stroke-dasharray="2 4"' : ""}/>`);
    parts.push(`<text x="${L - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="#66686D">${v}</text>`);
  }
  const ty = y(threshold * 100);
  parts.push(`<line x1="${L}" x2="${W - R}" y1="${ty}" y2="${ty}" stroke="#7A72D1" stroke-width="1.5" stroke-dasharray="6 5" opacity=".8"/>`);

  let d = `M ${L} ${y(0)} H ${x(0)}`;
  timeline.forEach((t, i) => { d += ` V ${y(t.meter)}${i < n - 1 ? ` H ${x(i + 1)}` : ` H ${W - R}`}`; });
  parts.push(`<path d="${d}" fill="none" stroke="#00A24E" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>`);

  const every = n > 24 ? Math.ceil(n / 12) : 1;
  timeline.forEach((t, i) => {
    const color = OUTCOMES[t.outcome] || "#66686D";
    const hasConf = t.confidence != null;
    const conf = hasConf ? Math.round(t.confidence * 100) : 0;
    const said = t.teacher ? ` · “${t.teacher.length > 80 ? t.teacher.slice(0, 80) + "…" : t.teacher}”` : "";
    const tip = `Turn ${t.turn} · ${t.outcome} · judge confidence ${hasConf ? conf + "%" : "none"} · ${meterLabel.toLowerCase()} ${t.meter}%${said}`;
    parts.push(`<circle cx="${x(i)}" cy="${y(conf)}" r="6.5" fill="${hasConf ? color : "#FFFFFF"}" stroke="${color}" stroke-width="2"><title>${esc(tip)}</title></circle>`);
    if (i % every === 0) {
      parts.push(`<text x="${x(i)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#66686D">${t.turn}</text>`);
    }
  });

  const present = [...new Set(timeline.map((t) => t.outcome))];
  return html`
    <figure class="flex flex-col gap-3">
      <svg viewBox="0 0 ${W} ${H}" class="w-full h-auto" role="img"
        aria-label="${`${meterLabel} and judge confidence for each of ${n} turns`}">${raw(parts.join(""))}</svg>
      <figcaption class="flex flex-wrap items-center gap-x-4 gap-y-2 font-label text-label-sm text-ink">
        <span class="flex items-center gap-1.5"><span class="w-4 h-[3px] rounded bg-primary"></span>${meterLabel}</span>
        <span class="flex items-center gap-1.5"><span class="w-4 border-t-2 border-dashed border-secondary"></span>Judge threshold (${Math.round(threshold * 100)}%)</span>
        ${present.map((o) => html`<span class="flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-full" style="background:${OUTCOMES[o] || "#66686D"}"></span>${o}</span>`)}
      </figcaption>
    </figure>`;
}
