import {esc} from "./util.js";

// Project measured values into a rotatable field. Height encodes magnitude.
function plot(canvas, input, readout) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const vals = input.values;
  const cols = Math.min(input.shape.at(-1) || 1, vals.length || 1);
  const width = input.shape.length === 1 || cols > 64 ? Math.ceil(Math.sqrt(vals.length)) : cols;
  const depth = Math.ceil(vals.length / width);
  const max = Math.max(...vals.filter(Number.isFinite).map(Math.abs)) || 1;
  let angle = -.55, drag, points = [];
  function draw() {
    ctx.clearRect(0,0,1200,600);
    const s = Math.sin(angle), c = Math.cos(angle);
    const unit = Math.min(70, 930 / Math.hypot(width,depth));
    points = vals.map((v,i)=>{
      const x = i%width - (width-1)/2, z = Math.floor(i/width) - (depth-1)/2;
      const d = x*s + z*c;
      const h = Number.isFinite(v) ? Math.abs(v)/max * 202 : 0;
      return {x:600+(x*c-z*s)*unit,y:392+d*unit*.38,h,d,i,v};
    }).sort((a,b)=>a.d-b.d);
    for (const {x,y,h,v} of points) {
      const r = Math.min(13,unit*.27);
      const color = !Number.isFinite(v) ? "#ff795e" : v<0 ? "#ffa8da" : "#83ecff";
      const g = ctx.createLinearGradient(x,y-h-r,x,y+r);
      g.addColorStop(0,color); g.addColorStop(1,"#897bee36");
      ctx.fillStyle=g;
      ctx.beginPath(); ctx.roundRect(x-r,y-h-r,2*r,h+2*r,r);ctx.fill();
      ctx.fillStyle=color;
      ctx.beginPath();ctx.ellipse(x,y-h,r,r*.76,0,0,Math.PI*2);ctx.fill();
      ctx.fillStyle="#ffffffcc";ctx.beginPath();ctx.arc(x-r*.24,y-h-r*.26,r*.33,0,Math.PI*2);ctx.fill();
    }
  }
  canvas.onpointerdown=e=>{drag=e.clientX;canvas.setPointerCapture(e.pointerId);};
  canvas.onlostpointercapture=()=>drag=null;
  canvas.onpointermove=e=>{
    if (drag!=null) {angle+=(e.clientX-drag)*.012;drag=e.clientX;draw();}
    const b=canvas.getBoundingClientRect();
    const x=(e.clientX-b.left)*1200/b.width, y=(e.clientY-b.top)*600/b.height;
    const p=points.findLast(p=>Math.hypot(x-p.x,y-p.y+p.h)<18);
    if(p) readout.textContent="Input ["+p.i+"]  "+p.v;
  };
  canvas.onkeydown=e=>{
    if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();angle+=e.key==="ArrowLeft"?-.2:.2;draw();}
  };
  draw();
}

export function inspect(host, check, attempt, name) {
  const dialog=document.createElement("dialog");
  dialog.className="inspector";
  dialog.setAttribute("aria-labelledby","failure-title");
  const e=check.evidence;
  const privateCheck=check.group==="hidden";
  const reason=e?.reason || (privateCheck ? "This check failed on a private input. Its values and dimensions stay on the server." : "Run this operator again to capture the failing values.");
  const position=e?.position;
  const location=position ? (position.length ? "Output ["+position.join(", ")+"]" : "Scalar output") :
    e?.reason.includes("dimensions") ? "Output dimensions" : "First output value";
  dialog.innerHTML=`
    <header><span class="badge fail">Failed check</span><span>${esc(name)} &nbsp; / &nbsp; Attempt ${attempt}</span>
      <button type="button" aria-label="Close inspector" autofocus>×</button></header>
    <h2 id="failure-title">${esc(check.label)}${check.group==="attack"?" input":""}</h2>
    <p class="reason">${esc(reason)}</p>
    ${e ? `<div class="evidence">
      <div class="field">
        <div class="field-label">Input · ${e.inputs[0].shape.join(" × ")} <span>Drag to rotate</span></div>
        <canvas width="1200" height="600" tabindex="0" aria-label="First input magnitudes. Rotate with left and right arrows. Values are listed below."></canvas>
        <div class="field-label"><span><b>●</b> Positive &nbsp; <i>●</i> Negative</span><output>Hover a point</output></div>
      </div>
      <section><h3>${esc(location)}</h3>
      ${e.at_input!==undefined?`<small>Input at this index</small><strong>${esc(e.at_input)}</strong>`:""}
      <small>Expected · original</small><strong>${esc(e.expected)}</strong>
      <small>Rewrite returned</small><strong class="wrong">${esc(e.actual)}</strong></section>
    </div>`:""}
    <p class="finding">${esc(privateCheck?"Private check":check.detail)}</p>
    ${e ? `<details><summary>View input values</summary>${e.inputs.map((a,i)=>{
      const n=a.shape.reduce((x,y)=>x*y,1);
      return `<p>Argument ${i+1} · ${a.shape.join(" × ")} · ${a.values.length} of ${n} values</p><pre>${esc(a.values.join(", "))}</pre>`;
    }).join("")}</details>`:""}`;
  host.append(dialog);
  dialog.querySelector("button").onclick=()=>dialog.close();
  dialog.onclose=()=>dialog.remove();
  dialog.showModal();
  if(e) plot(dialog.querySelector("canvas"),e.inputs[0],dialog.querySelector("output"));
}
