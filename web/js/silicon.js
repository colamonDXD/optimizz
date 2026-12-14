// Orthographic projection of a stack of extruded rounded dies.
// The illustration never supplies benchmark or checker data.
import { $, $$ } from "./util.js";
const tau=Math.PI*2;
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const metal=["#534499","#dbc9ff","#fff","#aab2ff","#655ac0","#382877","#9b92fa","#e0faff","#fff","#ffc3ef","#9271d9","#392980"];
const glass=["#7762da","#b298ff","#fefeff","#f2d9ff","#ae7efa","#7671fd","#b2faff","#fff","#ffdaff","#a084fa"];
function gradient(c,x,y,X,Y,colors){
  const g=c.createLinearGradient(x,y,X,Y);
  colors.forEach((k,i)=>g.addColorStop(i/(colors.length-1),k));
  return g;
}
function rect(c,w,r,color,stroke=0){
  c.beginPath();c.roundRect(-w/2,-w/2,w,w,r);
  if(stroke){ c.strokeStyle=color;c.lineWidth=stroke;c.stroke(); }
  else{ c.fillStyle=color;c.fill(); }
}
function dot(c,x,y,r,color){
  c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,tau);c.fill();
}
function glint(c,x,y,r,color){
  const g=c.createRadialGradient(x,y,0,x,y,r);
  g.addColorStop(0,color);g.addColorStop(1,"#ffffff00");
  dot(c,x,y,r,g);
}
function star(c,x,y,r){
  glint(c,x,y,r*1.7,"#fff");
  c.beginPath();c.moveTo(x,y-r);
  for(let j=0;j<4;j++)c.quadraticCurveTo(x,y,x+Math.cos(j*Math.PI/2)*r,y+Math.sin(j*Math.PI/2)*r);
  c.fillStyle="#fff";c.fill();
}
function sphere(c,x,y,r){
  c.save();c.translate(x,y);c.scale(r,r);
  const g=c.createRadialGradient(-.2,-.35,.04,0,0,1);
  ["#ffffff55","#c6c1ff66","#9882ee88","#7149bfa1","#f4a4e6ae","#fff5ff97","#87d8ff"].forEach((v,i)=>g.addColorStop(i/6,v));
  dot(c,0,0,1,g);
  c.rotate(-.39);
  c.beginPath();c.ellipse(0,-.65,.58,.18,0,0,tau);
  c.fillStyle=gradient(c,-.5,0,.5,0,["#fff0","#fff","#fff0"]);c.fill();
  glint(c,-.55,-.53,.36,"white");glint(c,.35,.72,.4,"#fff");
  c.restore();
}
// Rounded sides are swept along the projected vertical axis, including the bevel.
function processor(c,angle,tilt,gap,active,t){
  const cs=Math.cos(angle),sn=Math.sin(angle),rise=Math.sqrt(1-tilt*tilt);
  const px=(x,y)=>x*cs-y*sn, py=(x,y)=>tilt*(x*sn+y*cs);
  function plane(z,fn){
    c.save();c.translate(0,-z*rise);c.transform(cs,tilt*sn,-sn,tilt*cs,0,0);fn();c.restore();
  }
  function slab(z,w,h,r,colors,face){
    const d=(Math.abs(cs)+Math.abs(sn))*w/2-r*.35;
    const g=gradient(c,-d,0,d,0,colors);
    // The convex hull of the two projected rims forms the side wall.
    const rim=[];
    for(let j=0;j<4;j++){
      const a=j*Math.PI/2,b=w/2-r;
      for(let k=0;k<=10;k++){
        const q=a+k*Math.PI/20;
        const x=Math.sign(Math.cos(a+.7))*b+Math.cos(q)*r;
        const y=Math.sign(Math.sin(a+.7))*b+Math.sin(q)*r;
        rim.push([px(x,y),py(x,y)-z*rise]);
      }
    }
    let right=0,left=0;
    rim.forEach(([x],i)=>{if(x>rim[right][0])right=i;if(x<rim[left][0])left=i;});
    c.beginPath();c.moveTo(...rim[right]);
    for(let i=right;i!==(left+1)%rim.length;i=(i+1)%rim.length)c.lineTo(rim[i][0],rim[i][1]+h*rise);
    for(let i=left;i!==right;i=(i+rim.length-1)%rim.length)c.lineTo(...rim[i]);
    c.closePath();c.fillStyle=g;c.fill();c.strokeStyle="#f9ecffbd";c.lineWidth=.9;c.stroke();
    plane(z,()=>{rect(c,w,r,face);rect(c,w-1,r,"#fffc",1.6);});
  }
  function traces(z,w,color){
    plane(z,()=>{
      for(let j=0;j<4;j++){
        c.rotate(Math.PI/2);
        for(let k=-8;k<=8;k++){
          const x=k*16,y=w/2-10;
          c.fillStyle=color;c.fillRect(x-3,y-11,6,13);
          c.beginPath();c.moveTo(x,y-11);c.lineTo(x,y-20-Math.abs(k)*2);
          c.lineTo(x*.67,y-43-Math.abs(k)*2);c.lineTo(x*.67,55);
          c.lineWidth=1.3;c.strokeStyle=color;c.stroke();dot(c,x*.67,55,2,color);
        }
      }
    });
  }
  function pins(z){
    for(let j=0;j<4;j++){
      const q=angle+j*Math.PI/2, u=Math.cos(q),v=Math.sin(q);
      if(u<0)continue;
      for(let k=-10;k<=10;k++){
        const x=k*13.4;
        c.save();c.translate(u*x-v*171,(v*x+u*171)*tilt-z*rise);
        c.transform(u,tilt*v,0,1,0,0);
        c.fillStyle=gradient(c,-4,0,4,0,["#8467c0","#fff","#ffe2bd","#a777bd"]);
        c.fillRect(-4,0,8,16);c.restore();
      }
    }
  }
  const bottom=-gap,top=gap;
  for(const [z,i] of [[bottom,2],[0,1],[top,0]]){
    if(active===i){c.save();c.scale(1,.56);glint(c,0,-z*rise/.56,313,"#fff");c.restore();}
    if(i===2){
      pins(z-28);
      slab(z-21,350,10,38,metal,"#5c54a6");
      slab(z-14,354,9,38,glass,"#e4e8ff");
      slab(z,354,15,38,metal,gradient(c,-200,-140,200,170,["#373374","#8988f7","#8cfaff","#6745cc","#f6adf0"]));
      traces(z,350,"#fff9");
      plane(z,()=>{rect(c,237,24,"#b4d5ff");rect(c,224,20,"#665ade");rect(c,213,17,"#a9fbff");});
    }else if(i===1){
      slab(z-12,342,9,35,glass,"#afd6ff");
      slab(z-7,345,6,35,["#117fff","#cfffff","#fff","#7af5ff","#7373ff"],"#f4ffff");
      slab(z,346,8,35,glass,gradient(c,-155,130,155,-130,["#6f5dff","#efccff","#fff","#70d5ff","#ac67ff"]));
      traces(z,340,"#604ab688");
      plane(z,()=>{
        rect(c,245,30,"#463692");rect(c,237,26,"#b6ffff",3);
        for(let x=-4;x<=4;x++) for(let y=-4;y<=4;y++){
          const f=.55+.38*Math.sin(t*2+x*.7+y*.29);
          c.fillStyle="rgba(155,245,255,"+f+")";c.fillRect(x*23-9,y*23-9,18,18);
        }
      });
    }else{
      pins(z-34);
      slab(z-30,337,8,32,glass,"#f8c1fc");
      slab(z-22,339,10,32,["#292366","#8172d5","#332768","#1b154b","#5b42ab","#120e40"],"#211b5b");
      slab(z-17,341,6,32,["#9566fa","#ffdbfa","#fff","#acecff","#9b7bff"],"#ffc2eb");
      slab(z,348,18,36,metal,gradient(c,-200,90,180,-140,metal));
      plane(z,()=>{
        rect(c,337,31,gradient(c,-155,-80,135,175,["#d5dfff","#fff","#ba99ff","#fee3ff","#fff","#d9f5ff"]));
        rect(c,327,28,"#52499e",1.5);
        for(let j=0;j<4;j++){
          c.rotate(Math.PI/2);
          for(let k=-9;k<=9;k++){c.fillStyle="#69579f";c.fillRect(k*14-1,149,2,9);}
          dot(c,143,143,6,"#5a4f97");dot(c,143,143,4,"#fff");
        }
      });
      slab(z+8,291,9,26,metal,gradient(c,-160,-105,140,175,["#9485ff","#413696","#211957","#19123f","#6850ba"]));
      plane(z+8,()=>{
        rect(c,281,21,"#ccc0ff",1.8);
        rect(c,266,18,"#dfd6ff55",1);
        const shift=65*Math.sin(t*.54+angle*2);
        rect(c,276,19,gradient(c,-160+shift,90,147+shift,-80,["#b48dff00","#b48dff08","#ffcfee36","#ae98ff00","#3326ee00"]));
        c.lineJoin="round";c.lineCap="round";
        for(let k=9;k>=0;k--){
          c.save();c.translate(sn*k/tilt,cs*k/tilt);
          c.beginPath();
          if(active===2){
            c.moveTo(-72,0);c.lineTo(-21,51);c.lineTo(68,-57);
          }else if(active===1){
            for(let j=-1;j<=1;j++){
              c.moveTo(j*58,57);c.lineTo(j*58,-12-j*38);
            }
          }else{
            c.moveTo(-52,-39);c.lineTo(-95,0);c.lineTo(-52,39);
          c.moveTo(52,-39);c.lineTo(95,0);c.lineTo(52,39);
          c.moveTo(21,-65);c.lineTo(-21,65);
          }
          c.lineWidth=23;c.strokeStyle=k?gradient(c,-90,0,93,0,metal):gradient(c,-86,-60,92,74,["#fff","#a3f5ff","#fff","#f4b9ff","#fff"]);c.stroke();c.restore();
        }
      });
    }
  }
  star(c,px(-143,143),py(-143,143)-top*rise,13+4*Math.sin(t*1.4));
  star(c,px(141,144),py(141,144)-bottom*rise,9);
}


export function mount(scene){
  const canvas=$("#silicon",scene), c=canvas.getContext("2d");
  if(!c) throw Error("Canvas unavailable");
  const story=$("#story",scene), intro=story.textContent, sky=$(".sky",scene);
  const steps=[
    "Agnes looks for slow operations and proposes faster Python code. Offline mode uses prewritten candidates so the demo works without Wi-Fi.",
    "OpTune compares each rewrite with the original on ordinary, hidden and extreme inputs. Click a red check in a run to see what went wrong.",
    "Review the measured speed and memory use. Only a rewrite that passes the checks can reach approval. You choose whether to export it."
  ];
  const tabs=$$("[data-layer]",scene), explode=$("#explode",scene), motion=$("#motion",scene);
  let active=-1, paused=matchMedia("(prefers-reduced-motion: reduce)").matches;
  let target=.58,angle=target,tilt=.57,pitch=tilt,gap=101,drag,px=0,py=0;
  let t=0,prev=0,frame=0,visible=true,scroll=0,dirty=true;
  const events=new AbortController();
  function on(el,key,fn){el.addEventListener(key,fn,{signal:events.signal,passive:true});}
  function wake(){dirty=true;if(!frame&&visible)frame=requestAnimationFrame(draw);}
  function select(i){
    active=active===i?-1:i;
    story.textContent=steps[active]||intro;
    tabs.forEach((b,j)=>b.setAttribute("aria-pressed",String(active===j)));
    explode.lastChild.textContent=active<0?"Explore layers":active===2?"Reset view":"Next layer →";
    target=Math.round((target-.58)/tau)*tau+.58+(active===1?-.36:active===2?.27:0);wake();
  }
  tabs.forEach((b,i)=>b.onclick=()=>select(i));
  explode.onclick=()=>select(active===2?-1:active+1);
  function playback(){
    motion.setAttribute("aria-label",paused?"Play animation":"Pause animation");
    motion.innerHTML='<svg viewBox="0 0 20 20" aria-hidden="true"><path d="'+(paused?"M5 2L18 10L5 18Z":"M5 3H8V17H5ZM12 3H15V17H12Z")+'"/></svg>';wake();
  }
  motion.onclick=()=>{paused=!paused;playback();};
  on(scene,"pointermove",e=>{
    if(paused||e.pointerType!=="mouse")return;
    px=e.clientX/innerWidth-.5;py=e.clientY/innerHeight-.5;
  });
  on(scene,"pointerleave",()=>{px=py=0;});
  on(canvas,"pointerdown",e=>{drag={x:e.clientX,y:e.clientY,a:target,p:pitch};canvas.setPointerCapture(e.pointerId);});
  on(canvas,"pointermove",e=>{
    if(!drag)return;
    target=drag.a+(e.clientX-drag.x)*.011;
    pitch=clamp(drag.p+(e.clientY-drag.y)*.002,.32,.74);wake();
  });
  on(canvas,"pointerup",e=>{
    if(drag&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<7){
      const b=canvas.getBoundingClientRect();
      select(clamp(Math.floor(((e.clientY-b.top)/b.height-.19)*5.2),0,2));
    }
    drag=null;
  });
  on(canvas,"lostpointercapture",()=>drag=null);
  canvas.onkeydown=e=>{
    if(e.key==="Enter"||e.key===" "){e.preventDefault();explode.click();return;}
    if(!e.key.startsWith("Arrow"))return;
    e.preventDefault();
    if(e.key==="ArrowRight"||e.key==="ArrowLeft")target+=e.key==="ArrowRight"?.25:-.25;
    else pitch=clamp(pitch+(e.key==="ArrowUp"?.06:-.06),.32,.74);
    wake();
  };
  function resize(){
    const dpr=Math.min(1.75,devicePixelRatio,1250/Math.max(canvas.clientWidth,1));
    canvas.width=Math.round(canvas.clientWidth*dpr);canvas.height=Math.round(canvas.clientHeight*dpr);wake();
  }
  on(window,"resize",resize);
  on(window,"scroll",()=>{scroll=Math.min(1,scrollY/scene.offsetHeight);if(!paused)wake();});
  const observer=new IntersectionObserver(([e])=>{
    visible=e.isIntersecting;if(visible)wake();
  });
  observer.observe(scene);
  function draw(now){
    frame=0;
    if(!visible||!scene.isConnected)return;
    if(!dirty&&now-prev<30){wakeFrame();return;}
    dirty=false;
    if(!paused)t+=Math.min(.05,(now-prev)/1000);
    prev=now;
    const w=canvas.width,h=canvas.height,s=Math.min(w/681,h/(630+Math.max(0,gap-104)*1.45+Math.max(0,tilt-.62)*400));
    const f=paused?1:.13;
    angle+=(target+(paused?0:px*.42+scroll*.78+.077*Math.sin(t*.52))-angle)*f;
    tilt+=(pitch+(paused?0:py*.16+.022*Math.cos(t*.77))-tilt)*f;
    gap+=((active<0?100:142)+(paused?0:scroll*42+Math.sin(t*.95)*4)-gap)*f;
    sky.style.transform=paused?"none":"translate("+(-px*12)+"px,"+(-py*9+scroll*10)+"px)";
    c.setTransform(1,0,0,1,0,0);c.clearRect(0,0,w,h);
    c.translate(w*.5,h*.452);c.scale(s,s);
    c.rotate(-.09+.023*Math.sin(t*.48));c.translate(0,9*Math.sin(t*1.14));
    sphere(c,-247,-142+12*Math.cos(t*.72),28);
    sphere(c,248,-193+8*Math.sin(t*.85),17);
    sphere(c,243,133+12*Math.cos(t*.86),39);
    for(let i=0;i<25;i++){
      const a=i*2.4+t*.042, d=248+50*Math.sin(i*21);
      const x=Math.cos(a)*d,y=Math.sin(a)*d*.83;
      if(i%6===0)star(c,x,y,6+3*Math.sin(t+i));
      else dot(c,x,y,1.3+i%3,"#ffffffe6");
    }
    processor(c,angle,tilt,gap,active,t);
    if(!paused)wakeFrame();
  }
  function wakeFrame(){frame=requestAnimationFrame(draw);}
  resize();playback();
  return ()=>{events.abort();observer.disconnect();cancelAnimationFrame(frame);};
}

