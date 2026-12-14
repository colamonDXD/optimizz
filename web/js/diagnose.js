import {api,esc} from './util.js';

export function diagnose(main) {
 main.innerHTML = `<section class="wrap dx">
 <div class="overline">Local diagnostics</div>
 <h2>What’s <em>going wrong?</em></h2>
 <p>Describe the problem. Add measurements if you have them. OpTune uses local rules and cannot access your app or files.</p>
 <div class="dxgrid"><form class="panel">
 <label>What did you notice?<textarea name="problem" maxlength="1800" required placeholder="My video generator takes a long time…"></textarea></label>
 <div class="dxexamples"><button type="button" data-example="My AI video generator is slow.">Slow video</button>
 <button type="button" data-example="My PDF scanner skips pages and takes too long.">Incomplete PDF</button></div>
 <label>Stage times in seconds <small>Optional</small><textarea name="times" maxlength="4000" placeholder="One per line, e.g. render=seconds"></textarea></label>
 <small>Use non-overlapping stages from the same run, like queue, generation and export.</small>
 <div class="dxtwo"><label>PDF page count<input name="total_pages" type="number" min="1" max="10000" placeholder="Optional"></label>
 <label>Pages with text<input name="pages" maxlength="20000" placeholder="Comma-separated IDs"></label></div>
 <small>Enter page numbers or ranges from the extraction log, or “none” if empty.</small>
 <button class="btn ai" type="submit">Diagnose problem →</button>
 </form>
 <section class="panel dxout" aria-live="polite" tabindex="-1"></section></div></section>`;
 const form=main.querySelector('form'), out=main.querySelector('.dxout'), go=form.querySelector('[type=submit]');
 let version=0;
 function clear(){
  version++;
  out.innerHTML=`<div class="overline">Your next step</div><h3>Start with a symptom</h3>
  <p>Describe what you expected and what happened. Leave the optional fields blank for a troubleshooting guide.</p>
  <p>Stage times reveal the longest recorded step. Page numbers reveal gaps in your PDF log. Neither proves the cause.</p>
  <hr><h3>Already have Python code?</h3><p><a data-link href="/verify">Verify a rewrite ↗</a> against your original, or use <a data-link href="/studio">Studio ↗</a> for supported functions.</p>`;
 }
 clear(); form.oninput=clear;
 form.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>{
  form.elements.problem.value=b.dataset.example;clear();form.elements.problem.focus();
 });
 form.onsubmit=async e=>{
  e.preventDefault();
  const current=++version, body=Object.fromEntries(new FormData(form));
  body.total_pages=body.total_pages?Number(body.total_pages):null;
  go.disabled=true;
  try{
   const r=await api('/api/diagnose',{method:'POST',body});
   if(current!==version)return;
   const top=r.ranking.filter(t=>t.seconds===r.ranking[0].seconds);
   const title=top.length>1?'Several stages tie for longest':top.length?esc(top[0].name)+' took the longest':r.missing?.length?'Check the missing pages':'What to check next';
   out.innerHTML=`<div class="overline">${({video:'Video',pdf:'PDF',other:'General'})[r.kind]} · Local analysis</div><h3>${title}</h3>
   ${top.length?`<p>Recorded time: <b>${r.total} s</b> across the stages you entered.</p>`+r.ranking.map(t=>`<div class="dxbar"><b>${esc(t.name)}</b> · ${t.seconds} s · ${t.share}%<progress max="100" value="${t.share}"></progress></div>`).join(''):''}
   ${r.missing!==null?`<p><b>${r.covered} of ${r.total_pages} pages listed.</b> ${r.missing.length?'Missing from your list: '+r.missing.slice(0,40).join(', ')+(r.missing.length>40?' …':'.'):'Every page is listed.'} This checks page IDs only, not the accuracy or completeness of the text.</p>`:''}
   <ol>${r.steps.map(t=>'<li>'+esc(t)+'</li>').join('')}</ol>
   <small>Based on your entries only. No files were scanned or modified.</small>
   <p><a href="/verify" data-link>Test a Python rewrite ↗</a></p>`;
  }catch(err){out.textContent=err.message==='not found'||err.message.includes('405')?'Restart RUN_OPTUNE.bat to load the Diagnose API.':err.message}
  finally{go.disabled=false;if(current===version)out.focus()}
 };
}


