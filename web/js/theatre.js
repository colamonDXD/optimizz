import { mountComparison } from "./compare.js";
import { inspect } from "./inspector.js";
// The run view. Live runs stream over Server-Sent Events: every check result
// arrives the moment the sandbox produces it, so the cells you watch flip are
// real verdicts, not an animation of a finished result.
import { $, $$, api, esc, fmtMs, fmtX, highlight, tip, toast, reduced } from "./util.js";

const STEPS = [
  ["profile", "Profile the original"], ["propose", "Agnes proposes"], ["screen", "Safety screen"],
  ["gate", "Attack & check"], ["time", "Fair timing"], ["decide", "You decide"],
];
const GROUPS = [["visible", "Visible"], ["hidden", "Hidden"], ["attack", "Attacks"], ["timing", "Timed"]];

export function mountRun(host, runId, { onChange } = {}) {
  let run = null, es = null, waitTimer = null;
  host.innerHTML = `
    <div class="steps" id="steps">${STEPS.map(([k, l]) => `<div data-step="${k}" class="${k === "decide" ? "human" : ""}">${l}</div>`).join("")}</div>
    <div id="compareSlot"></div><div class="board">
      <div id="lanes"><div class="empty"><b>Starting the run…</b>Preparing test inputs in the sandbox.</div></div>
      <div id="side"></div>
    </div>`;
  const lanes = $("#lanes", host), side = $("#side", host);

  function step(active, doneUpTo) {
    const order = STEPS.map(s => s[0]);
    const ai = order.indexOf(active), di = order.indexOf(doneUpTo);
    const p = $('[data-step="propose"]', host);
    if (run && p) p.textContent = run.mode === "user" ? "Your rewrites" : run.mode === "mock" ? "Replay proposes" : "Agnes proposes";
    $$("#steps div", host).forEach((el, i) => {
      el.classList.toggle("on", i === ai);
      el.classList.toggle("done", i <= di && i !== ai);
    });
  }

  // ------------------------------------------------------------ lanes
  function cellLabel(c, idx) {
    if (c.group === "timing") return "T";
    return { visible: "V", hidden: "H", attack: "A" }[c.group] + idx;
  }
  function laneHTML(a) {
    const who = a.source === "agnes" ? "Agnes wrote this" : a.source === "user" ? "You wrote this" : "Offline replay";
    const stats = a.agnes ? `${(a.agnes.latency_ms / 1000).toFixed(1)} s · ${a.agnes.tokens_in}+${a.agnes.tokens_out} tokens` : "";
    const counters = {};
    const strip = GROUPS.map(([g, label]) => {
      const cs = run.checks.filter(c => c.group === g);
      if (!cs.length) return "";
      return `<div class="grp"><span>${label}</span><div class="cells">${cs.map(c => {
        counters[g] = (counters[g] || 0) + 1;
        return `<button type="button" class="cell ${g === "hidden" ? "hid" : ""}" data-i="${c.i}" aria-label="${esc(c.label)}: waiting"><i>${cellLabel(c, counters[g])}</i><em>${cellLabel(c, counters[g])}</em></button>`;
      }).join("")}</div></div>`;
    }).join("");
    return `
      <div class="lane-top">
        <h3>Attempt ${a.n}: ${esc(a.name || "")}</h3>
        <span class="who">${who}</span>
        <span class="stats">${esc(stats)}</span>
      </div>
      <p class="approach">${esc(a.strategy_label || "")}${a.approach ? ". " + esc(a.approach) : ""}</p>
      ${a.feedback_received && a.source === "agnes" ? `<p class="repair-in">Repair attempt: Agnes was given the failing checks from attempt ${a.n - 1}.</p>` : ""}
      <div class="strip">${strip}</div>
      <div class="verdict"><span class="badge run">Checking…</span></div>
      <details class="code"><summary>Show the code</summary><pre class="src">${highlight(a.code || "")}</pre></details>`;
  }
  function ensureLane(a) {
    let el = $(`.lane[data-n="${a.n}"]`, lanes);
    if (!el) {
      if ($(".empty", lanes)) lanes.innerHTML = "";
      el = document.createElement("article");
      el.className = "lane" + (a.source === "user" ? " user" : "");
      el.dataset.n = a.n;
      el.innerHTML = laneHTML(a);
      lanes.append(el);
      $$(".cell", el).forEach(cell => tip(cell, () => cellTip(a.n, +cell.dataset.i)));
      if (a.feedback_received && a.source === "agnes") {
        const prev = $(`.lane[data-n="${a.n - 1}"]`, lanes);
        if (prev && !$(".connector", prev)) prev.insertAdjacentHTML("beforeend", `<div class="connector"><span>failing checks sent back as repair notes</span></div>`);
      }
    }
    return el;
  }
  function cellTip(n, i) {
    const c = run.checks[i];
    const a = run.attempts.find(x => x.n === n);
    const r = a && (a.checks || []).find(x => x.i === i);
    const st = r ? `<span class="st-${r.status}">${r.status === "pass" ? "Passed" : r.status === "fail" ? "Failed" : "Skipped"}</span>: ${esc(r.detail)}` : "Waiting…";
    const shape = c.shape ? ` (${c.shape.join("×")})` : c.group === "hidden" ? " (shape kept secret)" : "";
    return `<b>${esc(c.label)}${shape}</b>${st}${c.why ? `<br><span>${esc(c.why)}</span>` : ""}`;
  }
  function setCell(n, check) {
    const lane = $(`.lane[data-n="${n}"]`, lanes);
    const cell = lane && $(`.cell[data-i="${check.i}"]`, lane);
    if (!cell) return;
    cell.classList.add(check.status);
    if (check.status === "fail") {
      cell.setAttribute("aria-haspopup","dialog");
      cell.onclick = () => inspect(host, check, n, run.operator.name);
    }
    cell.setAttribute("aria-label", `${check.label}: ${check.status}`);
  }
  function verdict(a) {
    const lane = ensureLane(a);
    const v = $(".verdict", lane);
    const t = a.timing;
    if (a.passed) {
      v.innerHTML = `<span class="badge pass">Passed every check</span>
        <span class="speed"><span class="small">${fmtMs(t.original_ms)} → ${fmtMs(t.candidate_ms)}</span><span class="x">${fmtX(t.speedup)}</span></span>`;
    } else {
      const first = a.screen && a.screen.length ? `Static screen: ${a.screen[0]}`
        : a.error && !(a.checks || []).some(c => c.status === "fail") ? a.error
        : (a.checks || []).filter(c => c.status === "fail").map(c => c.label).slice(0, 3).join(", ");
      v.innerHTML = `<span class="badge fail">Rejected</span><span class="why-fail">Caught by ${esc(first || "the gate")}</span>`;
      const failed = $(".cell.fail", lane);
      if (failed) {
        const open = document.createElement("button");
        open.className = "inspect-link";
        open.textContent = "Inspect failure →";
        open.onclick = () => failed.click();
        v.append(open);
      }
      if (a.feedback_out && run.kind !== "verify" && !$(".feedback-out", lane)) {
        $("details.code", lane).insertAdjacentHTML("beforebegin",
          `<div class="feedback-out"><b>What the gate reported</b>${run.mode === "live" ? " (sent to Agnes for the next attempt)" : run.mode === "mock" ? " (in live mode this is sent to Agnes)" : ""}<pre>${esc(a.feedback_out)}</pre></div>`);
      }
    }
  }
  function markWinner() {
    $$(".lane", lanes).forEach(l => l.classList.toggle("win", run.winner != null && +l.dataset.n === run.attempts[run.winner].n));
  }

  // ------------------------------------------------------------ evidence column
  function gauge(cr) {
    const lo = 0.8, hi = 1.2, x = v => 20 + (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * 260;
    return `<svg viewBox="0 0 300 64" role="img" aria-label="Control reading ${cr}">
      <rect class="band" x="${x(0.9)}" y="14" width="${x(1.1) - x(0.9)}" height="22" rx="4"/>
      <line class="axis" x1="20" y1="36" x2="280" y2="36"/>
      <line class="needle" x1="${x(cr)}" y1="8" x2="${x(cr)}" y2="42"/>
      <text x="${x(0.9)}" y="58" text-anchor="middle">0.9</text><text x="${x(1)}" y="58" text-anchor="middle">1.0</text><text x="${x(1.1)}" y="58" text-anchor="middle">1.1</text>
    </svg>`;
  }
  function renderSide() {
    const parts = [];
    const p = run.profile;
    const w = run.winner != null ? run.attempts[run.winner] : null;
    if (w) {
      const t = w.timing;
      const pct = Math.max(1.2, 100 * t.candidate_ms / t.original_ms);
      parts.push(`<section class="panel">
        <h3>Measured speed <small>median, alternating runs</small></h3>
        <div class="hero-num">${fmtX(t.speedup)}<small>faster</small></div>
        <div class="ev-speed">
          <label>Original</label><div class="bar-row"><div class="bar" data-w="100"></div><span class="num">${fmtMs(t.original_ms)}</span></div>
          <label>Winner</label><div class="bar-row"><div class="bar cand" data-w="${pct}"></div><span class="num">${fmtMs(t.candidate_ms)}</span></div>
        </div>
        <h3 class="gap">Control run <small>the original timed against itself</small></h3>
        <div class="gauge">${gauge(t.control_ratio)}</div>
        <p class="small">${t.control_ratio >= 0.9 && t.control_ratio <= 1.1 ? `Reads ${t.control_ratio}: the timing was fair.` : `Reads ${t.control_ratio}: the machine was noisy, treat the speed with caution.`}${t.remeasured ? " It drifted once, so everything was re-measured with more samples." : ""}</p>
        <dl class="kv"><dt>Peak memory, original</dt><dd>${t.memory_original_kb} KB</dd><dt>Peak memory, winner</dt><dd>${t.memory_candidate_kb} KB</dd></dl>
      </section>`);
    }
    if (run.explanation) {
      parts.push(`<section class="panel"><h3>Verdict <small>written by code</small></h3><p class="prose">${esc(run.explanation)}</p>
        ${run.ai_summary ? `<div class="ai-note"><b>In plain words, written by Agnes from the measured facts</b>${esc(run.ai_summary)}</div>` : ""}</section>`);
    }
    if (run.winner != null || ["approved", "rejected", "revision_requested"].includes(run.status)) parts.push(decideHTML());
    if (p) {
      parts.push(`<section class="panel"><h3>Profile of the original <small>before any rewrite</small></h3>
        <p class="prose">${esc(p.hotspot)}</p>
        <dl class="kv">${p.per_shape.map(s => `<dt>Input ${s.shape.join("×")}</dt><dd>${fmtMs(s.ms)}</dd>`).join("")}</dl></section>`);
    }
    if (run.mode === "live") {
      const L = run.ledger;
      parts.push(`<section class="panel"><h3>Agnes usage <small>${esc(L.model)}</small></h3>
        <dl class="kv"><dt>API calls</dt><dd>${L.calls}${L.retries ? ` (${L.retries} retries)` : ""}</dd>
        <dt>Tokens in / out</dt><dd>${L.tokens_in.toLocaleString()} / ${L.tokens_out.toLocaleString()}</dd>
        <dt>Model time</dt><dd>${(L.latency_ms / 1000).toFixed(1)} s</dd>
        <dt>Cost at list price</dt><dd>$${L.cost_usd.toFixed(5)}</dd></dl></section>`);
    } else if (run.mode === "mock") {
      parts.push(`<section class="panel"><h3>Offline replay</h3><p class="small">These candidates are pre-written expert rewrites, replayed so the product works without a network. Every check and every timing is still measured live on this machine. Switch to live Agnes in Settings.</p></section>`);
    }
    mountComparison($("#compareSlot",host),run);
    side.innerHTML = parts.join("");
    requestAnimationFrame(() => requestAnimationFrame(() => $$(".bar[data-w]", side).forEach(b => b.style.width = b.dataset.w + "%")));
    wireDecide();
  }

  function decideHTML() {
    const r = run.review;
    const dl = `<div class="downloads">
        <a class="btn ghost small" href="/api/runs/${run.id}/report.md">Evidence report (.md)</a>
        <a class="btn ghost small" href="/api/runs/${run.id}/report.json">Raw data (.json)</a>
        ${run.status === "approved" ? `<a class="btn small" href="/api/runs/${run.id}/winner.py">Ship the winner (.py)</a>` : ""}
      </div>`;
    if (r) {
      const words = { approve: "Approved", reject: "Rejected", revise: "Sent back for revision" }[r.decision];
      return `<section class="decide"><h3>Your decision</h3><p class="decided">${words}${r.note ? `: “${esc(r.note)}”` : ""}</p>
        ${run.status === "approved" ? `<p class="small">The winner file carries its provenance and re-checks itself against the original when you run it.</p>` : ""}${dl}
        <details class="code"><summary>Change the decision</summary>${buttons()}</details></section>`;
    }
    return `<section class="decide"><h3>Your decision</h3>
      <p class="small">Nothing ships until a person signs it off. Read the checks and the code, then decide.</p>
      <textarea id="note" maxlength="500" placeholder="Optional note for the record"></textarea>${buttons()}${dl}</section>`;
  }
  function buttons() {
    return `<div class="row">
      <button class="btn approve" data-d="approve" ${run.winner == null ? "disabled" : ""}>Approve the winner</button>
      <button class="btn ghost" data-d="revise">Ask for a revision</button>
      <button class="btn ghost" data-d="reject">Reject</button></div>`;
  }
  function wireDecide() {
    $$("[data-d]", side).forEach(b => b.onclick = async () => {
      try {
        run = await api(`/api/runs/${run.id}/review`, { method: "POST", body: { decision: b.dataset.d, note: ($("#note", side) || {}).value || "" } });
        step(null, "decide");
        renderSide();
        toast({ approve: "Approved. The winner is ready to ship.", reject: "Rejected. The original stays.", revise: "Marked for revision." }[b.dataset.d]);
        onChange && onChange(run);
      } catch (e) { toast(e.message); }
    });
  }

  // ------------------------------------------------------------ full render (finished runs)
  function renderAll() {
    lanes.innerHTML = "";
    if (!run.attempts.length) lanes.innerHTML = `<div class="empty"><b>${run.status === "failed" ? "The run stopped" : "No attempts yet"}</b>${esc(run.failure || "")}</div>`;
    run.attempts.forEach(a => {
      ensureLane(a);
      (a.checks || []).forEach(c => setCell(a.n, c));
      if (a.passed !== undefined && (a.checks?.length || a.error || a.screen?.length)) verdict(a);
    });
    markWinner();
    renderSide();
    const decided = ["approved", "rejected", "revision_requested"].includes(run.status);
    step(run.status === "awaiting_review" ? "decide" : null, decided || run.status === "no_winner" ? "decide" : run.status === "awaiting_review" ? "time" : "gate");
  }

  // ------------------------------------------------------------ live stream
  function onEvent(e) {
    switch (e.type) {
      case "queued": if (e.position) lanes.innerHTML = `<div class="empty"><b>Queued</b>Another run is using the machine; runs go one at a time so timings stay fair.</div>`; break;
      case "stage":
        if (e.stage === "profile") step("profile", null);
        if (e.stage === "propose") { step("propose", "profile"); waiting(e.attempt); }
        if (e.stage === "screen") step("screen", "propose");
        if (e.stage === "gate") step("gate", "screen");
        break;
      case "checks": run.checks = e.checks; break;
      case "profile": run.profile = e.profile; renderSide(); break;
      case "retry": toast(`Agnes busy (${e.why}); retrying…`); break;
      case "proposal": {
        stopWaiting();
        const a = { ...e.attempt, checks: [], passed: undefined };
        run.attempts.push(a);
        ensureLane(a);
        break;
      }
      case "check": {
        const a = run.attempts.find(x => x.n === e.attempt);
        if (a) { a.checks.push(e.check); setCell(e.attempt, e.check); }
        break;
      }
      case "timing": step("time", "gate"); break;
      case "attempt_end": {
        const a = run.attempts.find(x => x.n === e.attempt.n) || (run.attempts.push({ ...e.attempt, checks: [] }), run.attempts[run.attempts.length - 1]);
        Object.assign(a, e.attempt);
        verdict(a);
        break;
      }
      case "verdict": run.winner = e.winner; run.explanation = e.explanation; run.status = e.status; markWinner(); step(e.winner != null ? "decide" : null, "time"); refresh(); break;
      case "ai_summary": run.ai_summary = e.text; renderSide(); break;
      case "error": toast(e.detail); break;
      case "done": stopWaiting(); es && es.close(); refresh(true); break;
    }
  }
  function waiting(n) {
    stopWaiting();
    const t0 = Date.now();
    const el = document.createElement("div");
    el.className = "empty waiting";
    lanes.append(el);
    const label = run.mode === "live" ? `Agnes is writing attempt ${n}` : run.mode === "user" ? `Loading rewrite ${n}` : `Replaying candidate ${n}`;
    const tick = () => { el.innerHTML = `<b>${label}…</b>${run.mode === "live" ? `${((Date.now() - t0) / 1000).toFixed(1)} s` : ""}`; };
    tick();
    waitTimer = setInterval(tick, 100);
  }
  function stopWaiting() { clearInterval(waitTimer); $$(".waiting", lanes).forEach(x => x.remove()); }
  async function refresh(final) {
    try {
      const fresh = await api(`/api/runs/${runId}`);
      run = fresh;
      if (final) renderAll(); else renderSide();
      onChange && onChange(run);
    } catch (e) { /* keep what we have */ }
  }

  (async () => {
    try { run = await api(`/api/runs/${runId}`); }
    catch (e) { lanes.innerHTML = `<div class="empty"><b>Run not found</b>${esc(e.message)}</div>`; return; }
    onChange && onChange(run);
    const finished = ["awaiting_review", "no_winner", "failed", "approved", "rejected", "revision_requested"].includes(run.status);
    if (finished) { renderAll(); return; }
    run.attempts = []; run.checks = run.checks || [];
    lanes.innerHTML = `<div class="empty"><b>Preparing test inputs…</b>Building visible, hidden and adversarial inputs from a fresh seed.</div>`;
    es = new EventSource(`/api/runs/${runId}/events`);
    es.onmessage = m => onEvent(JSON.parse(m.data));
    es.onerror = () => { /* the browser reconnects; the final refresh covers gaps */ };
  })();

  return { close() { es && es.close(); stopWaiting(); } };
}


