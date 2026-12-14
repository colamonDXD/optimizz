// Page renderers. Each takes the <main> element and the shared app state.
import { $, $$, api, esc, fmtX, fmtMs, ago, toast, highlight } from "./util.js";
import { renderRail, openFocus } from "./rail.js";
import { mountRun } from "./theatre.js";

const STATUS = {
  queued: "Queued", running: "Running", awaiting_review: "Waiting for you", no_winner: "Nothing passed",
  failed: "Stopped", approved: "Approved", rejected: "Rejected", revision_requested: "Revision asked",
};
const badgeFor = s => s === "approved" ? "human" : s === "awaiting_review" ? "pass" : ["no_winner", "failed", "rejected"].includes(s) ? "fail" : "run";

async function startRun(app, opId, extra = {}) {
  try {
    const run = await api("/api/runs", { method: "POST", body: { operator_id: opId, ...extra } });
    app.go(`/run/${run.id}`);
  } catch (e) { toast(e.message); }
}

function railOpts(app) {
  return {
    best: app.best,
    onOpen: op => openFocus(op, {
      best: app.best[op.id],
      onOptimise: o => startRun(app, o.id),
      onStudio: o => app.go(`/studio?op=${o.id}`),
    }),
  };
}

// ------------------------------------------------------------------ home
export async function home(main, app) {
  const live = app.status.mode === "live";
  main.innerHTML = `
  <section class="vista" aria-label="OpTune introduction">
    <div class="sky"></div>
    <div class="pitch">
      <div class="signature"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 1Q11 11 20 12Q11 13 10 23Q9 13 0 12Q9 11 10 1M20 0L21 4L24 5L21 6L20 10L19 6L16 5L19 4Z"/></svg> Powered by Agnes AI</div>
      <h1>Faster code.<br><em>Prove it.</em></h1>
      <p id="story" aria-live="polite">Agnes AI rewrites slow Python functions. OpTune checks the answers and measures the speedup. You decide what ships.</p>
      <div class="launch">
        <button id="demo"><svg viewBox="0 0 18 18" aria-hidden="true"><path d="M4 2L16 9L4 16Z"/></svg>Run Softmax demo</button>
        <a href="/studio" data-link>Open Studio <span>↗</span></a>
      </div>
      <p class="mode-note">${live ? "Live proposals from Agnes AI" : "Offline proposals · Checks and timings run live"}</p>
    </div>
    <div class="assembly">
      <canvas id="silicon" tabindex="0" role="group" aria-label="Interactive processor. Drag or press the arrow keys to rotate. Select a layer with Enter."></canvas>
      <button class="rotate-hint" id="explode"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9c-6 5 1 9 8 9s14-4 8-9M8 14l4 4-4 4M5 7l7-4 7 4-7 4z"/></svg>Explore layers</button>
    </div>
    <div class="scene-foot">
      <button id="browse" aria-label="Explore ${app.ops.length} operators"><span>↓</span> Explore ${app.ops.length} operators</button>
      <div class="phases" role="group" aria-label="Explore how OpTune works">
        <button data-layer="0" aria-pressed="false">Rewrite</button>
        <button data-layer="1" aria-pressed="false">Test</button>
        <button data-layer="2" aria-pressed="false">Approve</button>
      </div>
      <button id="motion" aria-label="Pause animation"></button>
    </div>
  </section>
  <div class="wrap">
    <section class="rail-block" aria-labelledby="railTitle">
      <div class="collection"><span>Operator library</span><h2>Choose a <em>function.</em></h2>
      <p>Turn a tag to explore it. Open one to see the original Python code and start a run.</p></div>
      <div class="rail-head">
        <h3 id="railTitle">${app.ops.length} operators on the rail</h3>
        <div class="seg" role="group" aria-label="Filter operators">
          <button type="button" aria-pressed="true" data-f="all">All</button>
          <button type="button" aria-pressed="false" data-f="ML">Machine learning</button>
          <button type="button" aria-pressed="false" data-f="Science">Science</button>
        </div>
        <span class="rail-hint">Hover to turn a tag. Click to open it. Arrow keys work too.</span>
      </div>
      <div id="rail"></div>
    </section>

    <section class="section" id="found">
      <div class="intro">
        <h2>Results from <em>this machine.</em></h2>
        <p>Results from saved runs on this machine. A rewrite can fail more than one kind of check.</p>
      </div>
      <div id="foundBody"><p class="muted">Loading…</p></div>
    </section>
  </div>`;

  const scene = $(".vista", main);
  const go = $("#demo", scene);
  go.onclick = async () => {
    if (go.disabled) return;
    go.disabled = true;
    const label = go.innerHTML;
    go.textContent = "Starting Softmax…";
    try { await startRun(app, "softmax"); }
    finally { go.disabled = false; go.innerHTML = label; }
  };
  $("#browse", scene).onclick = () => {
    const title = $("#railTitle", main);
    title.tabIndex = -1;
    title.focus({ preventScroll:true });
    $(".collection", main).scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth", block:"start"});
  };
  let dispose;
  import("./silicon.js").then(m => {
    if (scene.isConnected) dispose = m.mount(scene);
  }).catch(() => { scene.classList.add("simple"); });
  const rail = renderRail($("#rail", main), app.ops, railOpts(app));
  $$("[data-f]", main).forEach(b => b.onclick = () => {
    $$("[data-f]", main).forEach(x => x.setAttribute("aria-pressed", String(x === b)));
    rail.filter(b.dataset.f);
  });

  async function loadStats() {
  try {
    const s = await api("/api/stats");
    if (!scene.isConnected) return;
    const body = $("#foundBody", main);
    if (!s.attempts) {
      body.innerHTML = `<div class="empty"><b>Nothing measured yet</b>Open any tag on the rail and run it. This section fills from real runs only.</div>`;
      return;
    }
    const max = Math.max(1, ...s.caught_by.map(c => c[1]));
    body.innerHTML = `
      <div class="stats-row">
        <div><b>${s.runs}</b><span>runs</span></div>
        <div><b>${s.attempts}</b><span>rewrites tested</span></div>
        <div><b>${s.attempts_rejected}</b><span>rewrites rejected</span></div>
        <div><b>${s.median_speedup ? fmtX(s.median_speedup) : "—"}</b><span>median winning speedup</span></div>
        <div><b>${s.control_fair}/${s.control_total}</b><span>timings with a fair control</span></div>
        ${s.live.runs ? `<div><b>$${s.live.cost_usd.toFixed(4)}</b><span>total Agnes cost, ${s.live.calls} calls</span></div>` : ""}
      </div>
      ${s.caught_by.length ? `<div class="panel"><h3>Which check caught the bad rewrites</h3>${s.caught_by.slice(0, 8).map(([k, v]) =>
        `<div class="hbar"><span>${esc(k.replace(/_/g, " "))}</span><div><i data-w="${100 * v / max}"></i></div><span class="num">${v}</span></div>`).join("")}</div>` : ""}`;
    requestAnimationFrame(() => requestAnimationFrame(() => $$(".hbar i", body).forEach(i => i.style.width = i.dataset.w + "%")));
  } catch { $("#found", main)?.setAttribute("hidden",""); }
  }
  loadStats();
  return () => dispose?.();
}

// ------------------------------------------------------------------ studio
export async function studio(main, app, { opId, runId }) {
  let current = opId;
  let runView = null;
  main.innerHTML = `<div class="wrap workbench">
    <div id="head"></div>
    ${runId || opId ? '<details class="choose"><summary>Switch operator</summary><div id="rail"></div></details>' : '<div id="rail"></div>'}
    <div id="stage"></div></div>`;
  const drawRail = () => renderRail($("#rail", main), app.ops, {
    ...railOpts(app), compact: !!(runId || opId), current,
    onOpen: op => app.go(`/studio?op=${op.id}`),
  });

  const head = $("#head", main), stage = $("#stage", main);
  const live = app.status.mode === "live";

  function header(op, run) {
    const btn = live ? "Optimise with Agnes" : "Run the offline replay";
    head.innerHTML = `<div class="studio-head">
      <div>
        <p class="small">${esc(op.domain === "ML" ? "Machine learning" : op.domain === "Science" ? "Science" : "")}${op.signature ? ` · <span class="mono">${esc(op.signature)}</span>` : ""}</p>
        <h2>${esc(op.name)}</h2>
        <p class="sum">${esc(op.summary)}${run ? ` · run <span class="mono">${esc(run.id)}</span>, ${ago(run.created_at)}` : ""}</p>
      </div>
      <div class="actions">
        ${run ? `<span class="badge ${badgeFor(run.status)}">${STATUS[run.status] || run.status}</span>` : ""}
        ${op.id && !op.id.startsWith("custom") && !(run && ["queued", "running"].includes(run.status)) ? `<button class="btn ${live ? "ai" : ""}" id="go">${run ? "Run it again" : btn}</button>` : ""}
      </div></div>`;
    const go = $("#go", head);
    if (go) go.onclick = async () => { go.disabled = true; try { await startRun(app, op.id); } finally { go.disabled = false; } };
  }

  if (runId) {
    runView = mountRun(stage, runId, {
      onChange: run => {
        const op = app.ops.find(o => o.id === run.operator.id) || run.operator;
        if (current !== op.id) { current = op.id; drawRail(); }
        header(op, run);
        if (run.best_speedup && (!app.best[op.id] || run.best_speedup > app.best[op.id])) app.best[op.id] = run.best_speedup;
      },
    });
    drawRail();
    return () => runView.close();
  }

  drawRail();
  const op = app.ops.find(o => o.id === current);
  if (!op) {
    head.innerHTML = `<div class="studio-head picker"><div><div class="overline">Optimisation studio</div>
      <h2>Pick an <em>operator.</em></h2><p class="sum">Select a function to inspect its code, test rewrites and measure the speedup.</p></div>
      <div class="actions"><button class="btn" id="quickRun">Run Softmax demo ↗</button><a class="btn ghost" href="/verify" data-link>Verify code</a></div></div>`;
    const quick = $("#quickRun",head);
    quick.onclick = async () => {
      quick.disabled = true;
      try { await startRun(app,"softmax"); } finally { quick.disabled = false; }
    };
    stage.innerHTML = live ? customHTML(app) : "";
    wireCustom(app, stage);
    return;
  }
  header(op, null);
  stage.innerHTML = `
    <div class="board">
      <div class="panel"><h3>The original <small>correct, slow, the thing to beat</small></h3><pre class="src">${highlight(op.reference)}</pre></div>
      <div>
        <section class="panel"><h3>What will happen</h3>
          <ol class="list">
            <li>The original is profiled on ${op.visible.map(s => s.join("×")).join(" and ")} and the timing size ${op.timing.join("×")}.</li>
            <li>${live ? "Agnes writes" : "The offline replay supplies"} up to three rewrites: vectorise, fuse, then a library kernel.</li>
            <li>Each rewrite faces ${op.attack_count + 6} checks: 2 visible shapes, 3 hidden shapes, ${op.attack_count} attacks and the timed data.</li>
            <li>${live ? "A rewrite that fails sends its failing checks back to Agnes for repair." : "Failing checks are recorded exactly as they would be sent to Agnes."}</li>
            <li>The fastest rewrite that passed everything wins. You approve it or not.</li>
          </ol></section>
        <section class="panel"><h3>Recent runs of ${esc(op.name)}</h3><div id="recent"><p class="small">Loading…</p></div></section>
      </div>
    </div>`;
  try {
    const { runs } = await api("/api/runs");
    const mine = runs.filter(r => r.operator.id === op.id).slice(0, 6);
    $("#recent", stage).innerHTML = mine.length ? `<table><tbody>${mine.map(r => `<tr class="click" data-run="${r.id}"><td>${ago(r.created_at)}</td><td>${r.mode}</td><td><span class="badge ${badgeFor(r.status)}">${STATUS[r.status]}</span></td><td class="num">${fmtX(r.speedup)}</td></tr>`).join("")}</tbody></table>` : `<p class="small">No runs yet.</p>`;
    $$("[data-run]", stage).forEach(tr => tr.onclick = () => app.go(`/run/${tr.dataset.run}`));
  } catch { /* optional */ }
}

function customHTML(app) {
  return `<section class="panel"><h3>Or optimise your own function <small>live Agnes</small></h3>
    <p class="small">Paste a NumPy function named <span class="mono">op</span>. Pick the built-in whose inputs match yours; OpTune builds the visible, hidden and hostile inputs from it.</p>
    <div class="form-grid">
      <label class="field"><span>Your function</span><textarea class="code-in" id="cCode" spellcheck="false">import numpy as np
def op(x):
    out = np.empty_like(x)
    for i in range(x.shape[0]):
        out[i] = x[i] * x[i].sum()
    return out
</textarea></label>
      <div class="field"><label class="field"><span>Name</span><input type="text" id="cName" maxlength="80" value="My row-scaled kernel"></label>
      <label class="field"><span>Inputs shaped like</span><select id="cTpl">${app.ops.map(o => `<option value="${o.id}">${esc(o.name)} · ${esc(o.signature)}</option>`).join("")}</select></label>
      <button class="btn ai" id="cGo">Optimise my function</button></div>
    </div></section>`;
}
function wireCustom(app, stage) {
  const go = $("#cGo", stage);
  if (!go) return;
  go.onclick = async () => {
    go.disabled = true;
    try {
      const run = await api("/api/runs", { method: "POST", body: { custom_code: $("#cCode", stage).value, name: $("#cName", stage).value, template: $("#cTpl", stage).value } });
      app.go(`/run/${run.id}`);
    } catch (e) { toast(e.message); go.disabled = false; }
  };
}

// ------------------------------------------------------------------ verify
const VERIFY_SAMPLE = {
  original: `import numpy as np, math
def op(x):
    x = np.asarray(x, dtype=np.float64)
    out = np.empty(x.shape)
    for i in range(x.shape[0]):
        m = max(x[i])
        s = sum(math.exp(v - m) for v in x[i])
        for j in range(x.shape[1]):
            out[i, j] = math.exp(x[i, j] - m) / s
    return out
`,
  rewrites: [
    { name: "Found on a forum", code: `import numpy as np
def op(x):
    e = np.exp(x)
    return e / e.sum(axis=1, keepdims=True)
` },
    { name: "Colleague's version", code: `import numpy as np
def op(x):
    x = np.asarray(x, dtype=np.float64)
    e = np.exp(x - x.max(axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)
` },
  ],
};

export async function verify(main, app) {
  const state = { rewrites: VERIFY_SAMPLE.rewrites.map(r => ({ ...r })), active: 0 };
  main.innerHTML = `<div class="wrap">
    <section class="studio-head"><div>
      <h2>Verify a <em>rewrite.</em></h2>
      <p class="sum">Compare your original with up to three rewrites. Run the Softmax sample below or paste your own Python code. All checks work offline.</p>
    </div></section>
    <div class="form-grid section-tight">
      <label class="field"><span>The original</span><small>Correct but slow. It defines the right answer.</small><textarea class="code-in" id="vOrig" spellcheck="false"></textarea></label>
      <div class="field"><span>Rewrites to check</span><small>Each one is checked on its own against the original.</small>
        <div class="tabs" role="tablist" id="vTabs"></div>
        <input type="text" id="vName" maxlength="80" aria-label="Rewrite name">
        <textarea class="code-in" id="vCode" spellcheck="false" aria-label="Rewrite code"></textarea>
      </div>
    </div>
    <div class="row-end">
      <label class="field inline"><span>Inputs shaped like</span><select id="vTpl">${app.ops.map(o => `<option value="${o.id}" ${o.id === "softmax" ? "selected" : ""}>${esc(o.name)} · ${esc(o.signature)}</option>`).join("")}</select></label>
      <button class="btn" id="vGo">Check these rewrites</button>
    </div></div>`;
  $("#vOrig", main).value = VERIFY_SAMPLE.original;
  const tabs = $("#vTabs", main), nameEl = $("#vName", main), codeEl = $("#vCode", main);
  const save = () => { const r = state.rewrites[state.active]; if (r) { r.name = nameEl.value; r.code = codeEl.value; } };
  function draw() {
    tabs.innerHTML = state.rewrites.map((r, i) => `<button type="button" role="tab" aria-selected="${i === state.active}" data-t="${i}">${esc(r.name || "Rewrite " + (i + 1))}</button>`).join("")
      + (state.rewrites.length < 3 ? `<button type="button" data-add>+ Add</button>` : "")
      + (state.rewrites.length > 1 ? `<button type="button" data-del>Remove</button>` : "");
    const r = state.rewrites[state.active];
    nameEl.value = r.name; codeEl.value = r.code;
    $$("[data-t]", tabs).forEach(b => b.onclick = () => { save(); state.active = +b.dataset.t; draw(); });
    const add = $("[data-add]", tabs);
    if (add) add.onclick = () => { save(); state.rewrites.push({ name: `Rewrite ${state.rewrites.length + 1}`, code: "import numpy as np\ndef op(x):\n    ...\n" }); state.active = state.rewrites.length - 1; draw(); };
    const del = $("[data-del]", tabs);
    if (del) del.onclick = () => { state.rewrites.splice(state.active, 1); state.active = 0; draw(); };
  }
  draw();
  $("#vGo", main).onclick = async () => {
    save();
    const btn = $("#vGo", main); btn.disabled = true;
    try {
      const run = await api("/api/verify", { method: "POST", body: { original: $("#vOrig", main).value, rewrites: state.rewrites, template: $("#vTpl", main).value, name: "Verify: your original" } });
      app.go(`/run/${run.id}`);
    } catch (e) { toast(e.message); btn.disabled = false; }
  };
}

// ------------------------------------------------------------------ benchmarks
export async function benchmarks(main, app) {
  let timer = null;
  main.innerHTML = `<div class="wrap">
    <section class="studio-head"><div>
      <h2>Operator <em>benchmarks.</em></h2>
      <p class="sum">Only correct rewrites count. Fast1 measures how often they beat the original. Fast2 measures how often they run at least twice as fast. These are local CPU benchmarks.</p>
    </div><div class="actions"><button class="btn ${app.status.mode === "live" ? "ai" : ""}" id="bGo">Run all ${app.ops.length} operators</button></div></section>
    <div id="bBody" class="section-tight"><p class="muted">Loading…</p></div></div>`;
  const body = $("#bBody", main);

  async function draw(id) {
    const s = id ? await api(`/api/suite/${id}`) : ((await api("/api/suites")).suites[0]);
    if (!s) { body.innerHTML = `<div class="empty"><b>No suite run yet</b>Press the button. In offline mode it takes about three minutes; with live Agnes about five to eight.</div>`; return; }
    const m = s.summary;
    body.innerHTML = `
      <p class="small">Suite <span class="mono">${esc(s.id)}</span>, ${ago(s.created_at)}, ${s.mode === "live" ? "live Agnes" : "offline replay"}. ${m.finished}/${m.total} finished.</p>
      <div class="stats-row">
        <div><b>${m.correct}/${m.total}</b><span>passed every check</span></div>
        <div><b>${m.fast_1}%</b><span>fast₁: correct and faster</span></div>
        <div><b>${m.fast_2}%</b><span>fast₂: correct, at least 2×</span></div>
        <div><b>${m.fast_10}%</b><span>correct, at least 10×</span></div>
        <div><b>${m.median_speedup ? fmtX(m.median_speedup) : "—"}</b><span>median speedup</span></div>
        <div><b>${m.control_fair}/${m.correct || 0}</b><span>fair control runs</span></div>
        ${s.mode === "live" ? `<div><b>${m.first_try_pass}/${m.finished}</b><span>passed on Agnes's first try</span></div><div><b>$${m.cost_usd.toFixed(4)}</b><span>Agnes cost, ${m.tokens.toLocaleString()} tokens</span></div>` : ""}
      </div>
      <div class="tiles">${s.rows.map(r => {
        const cls = r.status === "running" ? "running" : r.status === "queued" ? "" : r.speedup ? "ok" : "no";
        return `<a class="tile ${cls}" href="/run/${r.id}" data-link><b>${esc(r.operator.name)}</b><span class="num">${r.speedup ? fmtX(r.speedup) : STATUS[r.status]}</span></a>`;
      }).join("")}</div>`;
    clearTimeout(timer);
    const go = $("#bGo", main);
    if (go) { go.disabled = m.finished < m.total; go.textContent = go.disabled ? "Suite running…" : `Run all ${app.ops.length} operators`; }
    if (m.finished < m.total && document.body.contains(body)) timer = setTimeout(() => draw(s.id), 2000);
  }
  $("#bGo", main).onclick = async () => {
    $("#bGo", main).disabled = true;
    try { const s = await api("/api/suite", { method: "POST" }); draw(s.id); }
    catch (e) { toast(e.message); $("#bGo", main).disabled = false; }
  };
  try { await draw(); } catch (e) { body.innerHTML = `<div class="empty"><b>Could not load</b>${esc(e.message)}</div>`; }
  return () => clearTimeout(timer);
}

// ------------------------------------------------------------------ runs
export async function runs(main, app) {
  main.innerHTML = `<div class="wrap">
    <section class="studio-head"><div><h2>Run <em>history.</em></h2><p class="sum">Open any run to replay its checks, read its evidence and download its report.</p></div></section>
    <div class="filters section-tight">
      <input type="search" id="rq" placeholder="Search operator" aria-label="Search runs">
      <select id="rs" aria-label="Status"><option value="">Any status</option>${Object.entries(STATUS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select>
      <select id="rm" aria-label="Source"><option value="">Any source</option><option value="live">Live Agnes</option><option value="mock">Offline replay</option><option value="user">Your rewrites</option></select>
    </div>
    <div class="table-wrap"><table><thead><tr><th>When</th><th>Operator</th><th>Source</th><th>Status</th><th class="num">Passed</th><th class="num">Control</th><th class="num">Speedup</th><th class="num">Agnes cost</th></tr></thead><tbody id="rb"></tbody></table></div></div>`;
  let all = [];
  try { all = (await api("/api/runs")).runs; } catch (e) { toast(e.message); }
  const src = { live: "Live Agnes", mock: "Offline replay", user: "Your rewrites" };
  function draw() {
    const q = $("#rq", main).value.toLowerCase(), st = $("#rs", main).value, md = $("#rm", main).value;
    const rows = all.filter(r => (!q || r.operator.name.toLowerCase().includes(q)) && (!st || r.status === st) && (!md || r.mode === md));
    $("#rb", main).innerHTML = rows.map(r => `<tr class="click" data-run="${r.id}" tabindex="0">
      <td>${ago(r.created_at)}</td><td>${esc(r.operator.name)}</td><td>${src[r.mode] || r.mode}</td>
      <td><span class="badge ${badgeFor(r.status)}">${STATUS[r.status] || r.status}</span></td>
      <td class="num">${r.passed}/${r.attempts}</td><td class="num">${r.control ?? "—"}</td><td class="num">${fmtX(r.speedup)}</td>
      <td class="num">${r.mode === "live" ? "$" + r.cost_usd.toFixed(5) : "—"}</td></tr>`).join("")
      || `<tr><td colspan="8"><div class="empty"><b>No runs match</b>Run an operator from the Studio and it appears here.</div></td></tr>`;
    $$("[data-run]", main).forEach(tr => {
      tr.onclick = () => app.go(`/run/${tr.dataset.run}`);
      tr.onkeydown = e => { if (e.key === "Enter") app.go(`/run/${tr.dataset.run}`); };
    });
  }
  ["rq", "rs", "rm"].forEach(id => $("#" + id, main).addEventListener("input", draw));
  draw();
}

// ------------------------------------------------------------------ method
export async function method(main, app) {
  const atks = app.attacks;
  main.innerHTML = `<div class="wrap">
    <section class="studio-head"><div><h2>How OpTune <em>decides.</em></h2>
      <p class="sum">Everything here is enforced by code in this repository. The model proposes; it never supplies test data, never sees the hidden shapes, and never grades its own work.</p></div></section>
    <div class="cols-2 section-tight">
      <section class="panel"><h3>Correctness</h3><ul class="list">
        <li>Each rewrite is compared with the original on every input: the same NaN and infinity positions, and at most 1e-5 relative error on the rest.</li>
        <li>2 visible shapes are shown to the model. 3 hidden shapes are drawn from a pool per run, from a fresh random seed, and never leave the server.</li>
        <li>The inputs are rebuilt fresh for every call, in the memory layout the attack asks for. A rewrite that changes its input array fails.</li>
        <li>After timing, the answers are checked again on the exact data that was timed, so a cached answer cannot win the race.</li>
      </ul></section>
      <section class="panel"><h3>Fair timing</h3><ul class="list">
        <li>Original and rewrite run in the same sandbox process, in alternating order, on 3 rotating inputs; the median of 9 samples counts.</li>
        <li>The control run times the original against a second copy of itself. It should read about 1.0. Outside 0.9 to 1.1, OpTune re-measures with 15 samples and says so.</li>
        <li>BLAS and OpenMP are pinned to one thread so neither side gets hidden parallelism.</li>
        <li>Peak memory is measured with tracemalloc for both sides.</li>
      </ul></section>
      <section class="panel"><h3>Safety screen and sandbox</h3><ul class="list">
        <li>Before anything runs: only numpy, math and parts of SciPy may be imported; no file access, reflection, dunder names, globals, decorators, classes or attribute assignment.</li>
        <li>Code runs in a separate Python process in isolated mode, with a stripped environment (the API key never enters it), restricted builtins, an import allow-list and a hard timeout.</li>
        <li>Honest limit: this is process isolation, not a security boundary for deliberately hostile code. A production version would add a container or seccomp jail.</li>
      </ul></section>
      <section class="panel"><h3>Agnes in the loop</h3><ul class="list">
        <li>Model <span class="mono">${esc(app.status.model)}</span> through the OpenAI-compatible Chat Completions API. The key stays on the server.</li>
        <li>Up to three attempts: vectorise, then fuse, then a library kernel. A failed attempt is repaired: its code and its failing checks are sent back.</li>
        <li>After a winner is chosen, Agnes writes a short plain-language summary from the measured facts. It is labelled as AI-written and never used as evidence.</li>
        <li>Every call is logged: retries, tokens, model time and cost at list price ($${app.status.price_per_million.input} in, $${app.status.price_per_million.output} out per million tokens).</li>
      </ul></section>
    </div>
    <section class="section"><div class="intro"><h2>The attacks</h2><p>Built by code from a seed. Shape attacks are skipped where the operator's width is fixed, such as 3-D particle positions.</p></div>
      <div class="attacks">${atks.map(a => `<div><b>${esc(a.id)}</b><p>${esc(a.why)}</p></div>`).join("")}</div></section>
    <section class="section"><div class="intro"><h2>Strategies</h2><p>Every proposal is made under a named strategy, so a reviewer can see what kind of change it is.</p></div>
      <div class="attacks">${Object.entries(app.strategies).map(([k, v]) => `<div><b>${esc(k)}</b><p>${esc(v)}</p></div>`).join("")}</div></section>
  </div>`;
}

// ------------------------------------------------------------------ settings
export async function settings(main, app) {
  const s = app.status;
  main.innerHTML = `<div class="wrap">
    <section class="studio-head"><div><h2>Run <em>settings.</em></h2><p class="sum">Choose who writes the code. Both modes run the same checks and timings.</p></div></section>
    <div class="cols-2 section-tight">
      <section class="panel"><h3>Proposer</h3>
        <div class="seg" role="group" aria-label="Proposer">
          <button type="button" data-m="live" aria-pressed="${s.mode === "live"}">Live Agnes</button>
          <button type="button" data-m="mock" aria-pressed="${s.mode === "mock"}">Offline replay</button>
        </div>
        <p class="small gap-s">${s.key_configured ? "An API key is configured on the server. Its value is never sent to the browser." : "No API key is configured. Add AGNES_API_KEY to the .env file next to the server and restart it."}</p>
        <p class="small gap-s">Offline replay uses pre-written expert rewrites so a demo survives without Wi-Fi. Checks and timings are still measured live; only the proposals are replayed.</p>
      </section>
      <section class="panel"><h3>Connection</h3><dl class="kv">
        <dt>Model</dt><dd>${esc(s.model)}</dd><dt>Endpoint</dt><dd>${esc(s.base_url)}</dd>
        <dt>Price per 1M tokens</dt><dd>$${s.price_per_million.input} in / $${s.price_per_million.output} out</dd>
        <dt>Runs waiting</dt><dd>${s.queue}</dd></dl></section>
    </div></div>`;
  $$("[data-m]", main).forEach(b => b.onclick = async () => {
    try {
      const r = await api("/api/mode", { method: "POST", body: { mode: b.dataset.m } });
      if (r.warning) toast(r.warning); else toast(r.mode === "live" ? "Live Agnes is on." : "Offline replay is on.");
      await app.refreshStatus();
      settings(main, app);
    } catch (e) { toast(e.message); }
  });
}

export { diagnose } from './diagnose.js';
