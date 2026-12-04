// Tiny HTML templating. Every interpolated value is escaped unless it was built with html`` or raw().
// All user and model text reaches the page through here.

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);

class Raw {
  constructor(s) { this.s = s; }
  toString() { return this.s; }
}

/** Mark trusted markup (built here, never from user or model text) as safe. */
export const raw = (s) => new Raw(String(s));

function render(value) {
  if (value == null || value === false || value === true) return "";
  if (value instanceof Raw) return value.s;
  if (Array.isArray(value)) return value.map(render).join("");
  return esc(value);
}

export function html(strings, ...values) {
  let out = strings[0];
  values.forEach((v, i) => { out += render(v) + strings[i + 1]; });
  return new Raw(out);
}

/** Put a template into an element. */
export function mount(el, template) {
  el.innerHTML = String(template);
  return el;
}
