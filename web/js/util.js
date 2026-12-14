// Small shared helpers. No framework: the page is server-rendered data + DOM.
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;

export function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

export async function api(path, opts = {}) {
  const init = { headers: {}, ...opts };
  if (opts.body && typeof opts.body !== "string") {
    init.body = JSON.stringify(opts.body);
    init.headers["Content-Type"] = "application/json";
  }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch { /* empty body */ }
  if (!r.ok) {
    const d = data && data.detail;
    const msg = Array.isArray(d) ? d.map(x => x.msg).join("; ") : (d || `request failed (${r.status})`);
    throw new Error(msg);
  }
  return data;
}

export function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 3600);
}

// Python highlighting, enough for reading a kernel. Escapes first.
export function highlight(code) {
  const KW = /\b(import|from|def|return|for|in|if|else|elif|as|while|not|and|or|None|True|False|range|lambda|continue|break)\b/g;
  return esc(code).split("\n").map(line => {
    const i = line.indexOf("#");
    const body = i >= 0 ? line.slice(0, i) : line;
    const cm = i >= 0 ? `<span class="c">${line.slice(i)}</span>` : "";
    return body
      .replace(/(&quot;.*?&quot;|&#39;.*?&#39;)/g, '<span class="s">$1</span>')
      .replace(KW, '<span class="k">$1</span>')
      .replace(/\b(\d+\.?\d*(e-?\d+)?)\b/g, '<span class="n">$1</span>') + cm;
  }).join("\n");
}

export const fmtX = v => v == null ? "—" : (v >= 100 ? Math.round(v) : v >= 10 ? v.toFixed(1) : v.toFixed(2)) + "×";
export const fmtMs = v => v == null ? "—" : v >= 100 ? `${Math.round(v)} ms` : v >= 1 ? `${v.toFixed(1)} ms` : `${(v * 1000).toFixed(0)} µs`;
export const ago = iso => {
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
};

// one floating tooltip shared by every check cell
let tipEl;
export function tip(target, html) {
  if (!tipEl) { tipEl = document.createElement("div"); tipEl.className = "tip"; tipEl.hidden = true; document.body.append(tipEl); }
  const show = () => {
    tipEl.innerHTML = typeof html === "function" ? html() : html;
    tipEl.hidden = false;
    const r = target.getBoundingClientRect();
    const w = tipEl.offsetWidth, h = tipEl.offsetHeight;
    let x = Math.min(innerWidth - w - 10, Math.max(10, r.left + r.width / 2 - w / 2));
    let y = r.top - h - 10;
    if (y < 10) y = r.bottom + 10;
    tipEl.style.left = x + "px";
    tipEl.style.top = y + "px";
  };
  const hide = () => { tipEl.hidden = true; };
  target.addEventListener("pointerenter", show);
  target.addEventListener("focus", show);
  target.addEventListener("pointerleave", hide);
  target.addEventListener("blur", hide);
}

// Operator glyphs: the formula a scientist would write on the tag.
export const GLYPH = {
  softmax: "eˣ/Σeˣ", log_softmax: "x − lse", layer_norm: "(x−μ)/σ", rms_norm: "x/rms", gelu: "x·Φ(x)",
  cross_entropy: "−log p", attention: "QKᵀ·V", nbody_forces: "Σ m/r²", coulomb_energy: "qq′/r",
  pairwise_distance: "‖a−b‖", heat_diffusion: "∇²u", fir_filter: "h ⋆ x", trapezoid_integral: "∫ y dt",
};
