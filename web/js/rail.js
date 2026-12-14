// The operator rail: tags hang edge-on from a steel tube. Hover (or keyboard
// focus) turns one to face you and the neighbours make room; click opens it.
import { $, $$, esc, fmtX, GLYPH, highlight } from "./util.js";

export function renderRail(host, ops, { compact = false, current = null, best = {}, onOpen, filter = "all" } = {}) {
  host.innerHTML = `
    <div class="rail ${compact ? "compact" : ""}">
      <div class="rail-tube" aria-hidden="true"></div>
      <div class="hangers" role="list" aria-label="Operators">
        ${ops.map(op => `
          <div class="slot ${op.id === current ? "current open" : ""}" role="listitem" data-id="${op.id}" data-domain="${op.domain}">
            <span class="hook" aria-hidden="true"></span>
            <button class="tag" type="button" aria-label="${esc(op.name)}: ${esc(op.summary)}">
              <span class="spine"><span>${esc(op.name)}</span><i class="d-${op.domain.toLowerCase()}"></i></span>
              <span class="face">
                <span class="dom"><span>${esc(op.domain === "ML" ? "Machine learning" : "Science")}</span><span class="mono">${esc(op.signature)}</span></span>
                <span class="glyph">${esc(GLYPH[op.id] || "f(x)")}</span>
                <span class="name">${esc(op.name)}</span>
                <span class="sum">${esc(op.summary)}</span>
                <span class="meta"><span>${op.attack_count + 6} checks</span>${best[op.id] ? `<span>best <b>${fmtX(best[op.id])}</b></span>` : `<span>not run yet</span>`}</span>
              </span>
            </button>
          </div>`).join("")}
      </div>
    </div>
    ${compact ? "" : `<div class="rail-caption" aria-live="polite"><b>Hover a tag to turn it</b><span>Click it to see the original code and optimise it.</span></div>`}`;

  const slots = $$(".slot", host);
  const caption = $(".rail-caption", host);
  let openSlot = slots.find(s => s.classList.contains("open")) || null;

  function open(slot) {
    if (openSlot === slot) return;
    slots.forEach(s => s.classList.toggle("open", s === slot || (compact && s.dataset.id === current && !slot)));
    if (slot) {
      const tag = $(".tag", slot);
      tag.classList.remove("swing"); void tag.offsetWidth; tag.classList.add("swing");
      const op = ops.find(o => o.id === slot.dataset.id);
      if (caption) caption.innerHTML = `<b>${esc(op.name)}</b><span>${esc(op.used_in)}</span>`;
    }
    openSlot = slot;
  }

  slots.forEach((slot, i) => {
    const tag = $(".tag", slot);
    slot.addEventListener("pointerenter", () => open(slot));
    tag.addEventListener("focus", () => open(slot));
    tag.addEventListener("click", () => onOpen && onOpen(ops.find(o => o.id === slot.dataset.id)));
    tag.addEventListener("keydown", e => {
      const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (!step) return;
      e.preventDefault();
      const visible = slots.filter(s => !s.classList.contains("gone"));
      const k = visible.indexOf(slot);
      const next = visible[(k + step + visible.length) % visible.length];
      $(".tag", next).focus();
    });
  });
  $(".hangers", host).addEventListener("pointerleave", () => {
    if (compact) { open(null); slots.forEach(s => s.classList.toggle("open", s.dataset.id === current)); openSlot = null; }
  });

  const api = {
    filter(domain) {
      slots.forEach(s => {
        const hidden = domain !== "all" && s.dataset.domain !== domain;
        s.classList.toggle("gone",hidden);
        s.inert = hidden;
      });
      if (openSlot?.inert) open(slots.find(s=>!s.inert));
    },
    open(id) { open(slots.find(s => s.dataset.id === id) || null); },
  };
  api.filter(filter);
  // open the middle tag on first paint so the rail never looks empty
  if (!compact && !openSlot) open(slots[Math.floor(slots.length / 2)]);
  return api;
}

// The focus view: the chosen tag comes forward, everything else blurs.
// Front: what it is. Back: the original code.
export function openFocus(op, { best, onOptimise, onStudio }) {
  const root = $("#focus");
  const stage = $(".focus-stage", root);
  const lastFocus = document.activeElement;
  stage.innerHTML = `
    <div class="big-tag" id="bigTag">
      <div class="side front">
        <span class="dom small">${esc(op.domain === "ML" ? "Machine learning" : "Science")} · <span class="mono">${esc(op.signature)}</span></span>
        <span class="glyph">${esc(GLYPH[op.id] || "f(x)")}</span>
        <h2 id="focusTitle">${esc(op.name)}</h2>
        <p>${esc(op.summary)}</p>
        <dl>
          <dt>Used in</dt><dd>${esc(op.used_in)}</dd>
          <dt>Checks</dt><dd>2 visible · 3 hidden · ${op.attack_count} attacks · 1 timed</dd>
          <dt>Timed at</dt><dd>${op.timing.join(" × ")}</dd>
          <dt>Best so far</dt><dd>${best ? fmtX(best) + " (passed every check)" : "not run yet"}</dd>
        </dl>
      </div>
      <div class="side back"><pre>${highlight(op.reference)}</pre></div>
    </div>
    <div class="focus-copy">
      <div class="seg" role="group" aria-label="Tag side">
        <button type="button" aria-pressed="true" data-side="front">What it is</button>
        <button type="button" aria-pressed="false" data-side="back">Original code</button>
      </div>
      <h3>Make it faster, and prove it is still right.</h3>
      <p>The original is correct but slow: it walks the data one number at a time in Python. Agnes will try three rewrites. Each one must survive ${op.attack_count + 6} checks before its speed even counts.</p>
      <ol>
        <li>Agnes writes a rewrite under a named strategy.</li>
        <li>Code attacks it: hidden shapes, NaN rows, huge values, odd memory layouts.</li>
        <li>Failures go back to Agnes as repair notes.</li>
        <li>You approve the fastest one that passed everything.</li>
      </ol>
      <div class="row">
        <button class="btn ai" type="button" data-act="opt">Optimise with Agnes</button>
        <button class="btn ghost" type="button" data-act="studio">Open in Studio</button>
      </div>
    </div>
    <button class="btn ghost small close" type="button" data-close aria-label="Close">Close ✕</button>`;
  root.hidden = false;
  document.body.style.overflow = "hidden";
  const big = $("#bigTag", stage);
  $$("[data-side]", stage).forEach(b => b.addEventListener("click", () => {
    big.classList.toggle("flipped", b.dataset.side === "back");
    $$("[data-side]", stage).forEach(x => x.setAttribute("aria-pressed", String(x === b)));
  }));
  const close = () => {
    root.hidden = true;
    document.body.style.overflow = "";
    document.removeEventListener("keydown", onKey);
    lastFocus && lastFocus.focus && lastFocus.focus();
  };
  const onKey = e => {
    if (e.key === "Escape") close();
    if (e.key === "Tab") { // keep focus inside the dialog
      const f = $$("button", stage);
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  };
  document.addEventListener("keydown", onKey);
  $$("[data-close]", root).forEach(b => b.onclick = close);
  $("[data-act=opt]", stage).onclick = () => { close(); onOptimise(op); };
  $("[data-act=studio]", stage).onclick = () => { close(); onStudio(op); };
  $("[data-act=opt]", stage).focus();
}
