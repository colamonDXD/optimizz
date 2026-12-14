import { $, esc, fmtMs, fmtX } from "./util.js";

const lines = text => text.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n");

// Runs served by an already open, pre-update Python process lack comparison spans.
// Limit the alignment matrix so large pasted functions cannot exhaust the browser.
function localSpans(a,b) {
  const n=a.length, m=b.length;
  if(a.join("\n")===b.join("\n"))return [["equal",0,n,0,m]];
  if(n*m>1500000)return null;
  const len=Array.from({length:n+1},()=>new Uint16Array(m+1));
  for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--)
    len[i][j]=a[i]===b[j]?1+len[i+1][j+1]:Math.max(len[i+1][j],len[i][j+1]);
  const spans=[];
  let i=0,j=0;
  while(i<n||j<m){
    const x=i,y=j;
    while(i<n&&j<m&&a[i]===b[j]){i++;j++;}
    if(i>x){spans.push(["equal",x,i,y,j]);continue;}
    while((i<n||j<m)&&(i===n||j===m||a[i]!==b[j])){
      if(j===m||(i<n&&len[i+1][j]>=len[i][j+1]))i++;else j++;
    }
    spans.push(["replace",x,i,y,j]);
  }
  return spans;
}

export function mountComparison(host,run){
  const w=run.winner==null?null:run.attempts[run.winner];
  if(!w?.passed || !w.code || !run.reference || !w.timing){host.replaceChildren();return;}
  const timing=w.timing;
  const passed=w.checks.filter(x=>x.status==="pass").length;
  host.innerHTML=`<div class="summary-strip">
    <div><small>Winning rewrite</small><b>Attempt ${esc(w.n)}</b></div>
    <div><small>Checks passed</small><b>${passed} / ${w.checks.length}</b></div>
    <div><small>Median time</small><b>${fmtMs(timing.original_ms)} → ${fmtMs(timing.candidate_ms)}</b></div>
    <button type="button" class="btn" aria-haspopup="dialog">Compare code ↗</button></div>`;
  $("button",host).onclick=()=>{
    const left=lines(run.reference), right=lines(w.code);
    const spans=run.comparison?.spans || localSpans(left,right);
    const modal=document.createElement("dialog");
    modal.className="comparison";
    modal.setAttribute("aria-labelledby","compare-title");
    let removed=0,added=0;
    const cell=(side,text,index,changed)=>{
      if(text===undefined)return '<div class="pad"></div>';
      return `<div class="source-line ${changed?side:""}"><span>${index+1}</span><i>${changed?(side==="minus"?"−":"+"):""}</i><code>${esc(text)}</code></div>`;
    };
    const body=(spans||[]).map(([kind,a,b,c,d])=>{
      const changed=kind!=="equal";
      if(changed){removed+=b-a;added+=d-c;}
      let html="";
      for(let k=0;k<Math.max(b-a,d-c);k++){
        html+=`<div class="pair${changed?" changed":""}">${cell("minus",a+k<b?left[a+k]:undefined,a+k,changed)}${cell("plus",c+k<d?right[c+k]:undefined,c+k,changed)}</div>`;
      }
      return html;
    }).join("");
    modal.innerHTML=`<header><div><div class="overline">${esc(run.operator.name)} · Attempt ${esc(w.n)}</div>
      <h2 id="compare-title">Code <em>comparison.</em></h2></div>
      <button class="exit" aria-label="Close comparison" autofocus>×</button></header>
      <div class="compare-tools">
        <span>${esc(fmtX(timing.speedup))} speedup · ${passed} checks passed</span>
        ${added+removed?'<label><input type="checkbox"> Changes only</label>':""}
      </div>
      ${spans?`<div class="diff-scroll" tabindex="0" aria-label="Side-by-side source code">
        <div class="diff-grid"><div class="pair titles"><div>Original <b>−${removed} lines</b></div><div>Winning rewrite <b>+${added} lines</b></div></div>
        ${body}</div></div>
        <p>${added+removed?"Pink marks removed lines. Mint marks additions. A replacement appears on both sides.":"The two functions have identical lines."}</p>`:
        "<p>This comparison needs the updated server. Restart OpTune and reopen this run.</p>"}`;
    // Keep the dialog open if final run events refresh the summary.
    host.parentElement.append(modal);
    $(".exit",modal).onclick=()=>modal.close();
    modal.onclose=()=>modal.remove();
    const toggle=$("input",modal);
    if(toggle)toggle.onchange=()=>{
      $(".diff-grid",modal).classList.toggle("only",toggle.checked);
      $(".diff-scroll",modal).scrollTop=0;
    };
    modal.showModal();
  };
}

