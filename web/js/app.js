// Entry point: loads shared state, routes paths to page renderers.
import { $, $$, api, esc } from "./util.js";
import * as pages from "./pages.js";

const main = $("#main");
let cleanup = null;
let token = 0;

const app = {
  ops: [], attacks: [], strategies: {}, status: { mode: "mock", model: "", price_per_million: { input: 0, output: 0 } }, best: {},
  go(path, { replace = false } = {}) {
    if (path === location.pathname + location.search) return render();
    history[replace ? "replaceState" : "pushState"]({}, "", path);
    render(true);
  },
  async refreshStatus() {
    try { app.status = await api("/api/status"); } catch { /* keep last */ }
    drawMode();
  },
};

function drawMode() {
  const chip = $("#modeChip");
  const live = app.status.mode === "live";
  chip.classList.toggle("live", live);
  $("span", chip).textContent = live ? `Live · ${app.status.model}` : "Offline replay";
  chip.title = live ? "Agnes AI is writing the rewrites. Click to change." : "Proposals come from the offline replay. Click to change.";
}

function route() {
  const p = location.pathname.replace(/\/+$/, "") || "/";
  const q = new URLSearchParams(location.search);
  const m = p.match(/^\/run\/([\w-]+)$/);
  if (m) return { page: "studio", nav: "/studio", args: { runId: m[1] } };
  const table = { "/diagnose":"diagnose", "/": "home", "/studio": "studio", "/verify": "verify", "/benchmarks": "benchmarks", "/runs": "runs", "/method": "method", "/settings": "settings" };
  if (table[p]) return { page: table[p], nav: p, args: { opId: q.get("op") } };
  return { page: null, nav: null };
}

async function render(moved = false) {
  const mine = ++token;
  if (typeof cleanup === "function") { try { cleanup(); } catch { /* ignore */ } }
  cleanup = null;
  const { page, nav, args } = route();
  $$(".nav a, #modeChip").forEach(a => {
    if (a.getAttribute("href") === nav) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.body.dataset.page = page || "missing";
  if (!page) {
    main.innerHTML = `<div class="wrap"><div class="empty big"><b>There is no page at ${esc(location.pathname)}</b>Go back to the <a href="/" data-link>operator rail</a>.</div></div>`;
    return;
  }
  try {
    const out = await pages[page](main, app, args || {});
    if (mine !== token) { if (typeof out === "function") out(); return; }
    cleanup = out;
  } catch (e) {
    if (mine !== token) return;
    main.innerHTML = `<div class="wrap"><div class="empty big"><b>This page could not load</b>${esc(e.message)}. Check that the OpTune server is still running, then reload.</div></div>`;
  }
  const titles = { diagnose:"Diagnose", home: "", studio: "Studio", verify: "Verify", benchmarks: "Benchmarks", runs: "Runs", method: "Method", settings: "Settings" };
  document.title = titles[page] ? `${titles[page]} · OpTune` : "OpTune: faster numerical code, proven before it ships";
  if (moved) { window.scrollTo(0, 0); main.focus({ preventScroll: true }); }
}

document.addEventListener("click", e => {
  const a = e.target.closest("a[data-link]");
  if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const url = new URL(a.href, location.href);
  if (url.origin !== location.origin) return;
  e.preventDefault();
  app.go(url.pathname + url.search);
});
addEventListener("popstate", () => render(true));
addEventListener("scroll", () => $(".top").classList.toggle("scrolled", scrollY > 8), { passive: true });

async function boot() {
  main.innerHTML = `<div class="wrap"><p class="muted waiting">Loading the operators…</p></div>`;
  try {
    const [status, ops, runs] = await Promise.all([api("/api/status"), api("/api/operators"), api("/api/runs").catch(() => ({ runs: [] }))]);
    app.status = status;
    app.ops = ops.operators; app.attacks = ops.attacks; app.strategies = ops.strategies;
    for (const r of runs.runs) if (r.speedup && (!app.best[r.operator.id] || r.speedup > app.best[r.operator.id])) app.best[r.operator.id] = r.speedup;
  } catch (e) {
    main.innerHTML = `<div class="wrap"><div class="empty big"><b>OpTune's server is not answering</b>${esc(e.message)}. Start it with RUN_OPTUNE.bat and reload this page.</div></div>`;
    $("span", $("#modeChip")).textContent = "Server offline";
    return;
  }
  drawMode();
  render();
}
boot();

