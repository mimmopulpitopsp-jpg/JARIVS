/* I quattro sfondi sono disegnati solo al cambio di scena o di dimensione. */
function paintSky(){
 const cv=$('bg'),g=cv.getContext('2d'),w=innerWidth,h=innerHeight;
 const scale=Math.min(2,devicePixelRatio);
 cv.width=w*scale;cv.height=h*scale;g.scale(scale,scale);
 const [base,dawn,line]=[
  ['#081220','#245778','#76c5e5'],['#051720','#17615f','#74f5d9'],
  ['#191424','#874560','#ffc3a0'],['#071429','#164b86','#84abff']
 ][scene];
 const portrait=h>w, horizon=portrait?.38:.47;
 const glow=g.createRadialGradient(w*.12,h*horizon,0,w*.1,h*horizon,Math.max(w*.75,h*.48));
 glow.addColorStop(0,dawn);glow.addColorStop(1,base);
 g.fillStyle=glow;g.fillRect(0,0,w,h);
 let seed=431;
 const rnd=()=>((seed=seed*16807%2147483647)/2147483647);
 if(scene===0)for(let i=0;i<100;i++){
  g.beginPath();g.arc(w*rnd(),h*rnd()*.55,.2+rnd()*.7,0,Math.PI*2);
  g.fillStyle='rgba(202,235,255,'+(.12+rnd()*.45)+')';g.fill();
 }
 // Each contour follows a different cross-section of the same ridge.
 for(let i=0;i<60;i++){
  const t=i/59;
  g.beginPath();
  for(let x=0;x<=w+3;x+=3){
   const u=x/w;
   const y=h*(horizon+.18*t)+Math.min(w,h)*(
    Math.sin(6*u-1.6*t+scene*1.25)*.073+
    Math.sin(10*u+3*t+scene)*.035-.052*Math.cos(3*u+2*t));
   g.lineTo(x,y);
  }
  g.strokeStyle=line;g.globalAlpha=(1-t)*(.12+.26*Math.pow(1-t,8));
  g.lineWidth=.85;g.stroke();
 }
 g.globalAlpha=1;
 const fade=g.createLinearGradient(0,0,0,h);
 fade.addColorStop(0,base+'55');fade.addColorStop(.32,base+'20');
 fade.addColorStop(.64,base+'ed');fade.addColorStop(1,base);
 g.fillStyle=fade;g.fillRect(0,0,w,h);
}
paintSky();
addEventListener('resize',paintSky);

let turn=0,hiddenTurn=0,completed=0,frame=0,lastDraw=0,envelope=0;
function dismiss(){
 open=false;hiddenTurn=turn;
 $('talk').classList.remove('on');
 cancelAnimationFrame(frame);
 for(const node of document.querySelectorAll('header,main,nav'))node.inert=false;
}
$('dismiss').onclick=dismiss;
addEventListener('keydown',e=>{if(e.key==='Escape'&&open)dismiss()});
function voiceUI(s){
 const now=Date.now(),id=s.wakeAt||s.heardAt||s.answerAt;
 const active=s.listening&&s.phase&&s.phase!=='idle';
 if(!id)return;
 if(turn!==id){
  turn=id;completed=0;envelope=0;
  $('conversation').scrollTop=0;
  if(!active&&now-Math.max(id,s.answerAt||0)>5000){dismiss();return}
 }
 if(hiddenTurn===turn)return;
 if(!active){
  if(!completed)completed=now;
  const wait=s.answerAt>=id?8500:s.heardAt>=id?2200:400;
  if(now-completed>wait||!s.listening){dismiss();return}
 }else completed=0;
 const stage=s.phase==='listening'?'Ti ascolto':s.phase==='thinking'?s.status:
  s.phase==='speaking'?(s.status==='Risposta dal PC'?s.status:'Risposta vocale'):'JARVIS';
 const text={stage,you:s.heardAt>=id?'«'+s.heard+'»':'',reply:s.answerAt>=id?s.answer:''};
 for(const [key,value] of Object.entries(text))if($(key).textContent!==value)$(key).textContent=value;
 if(!open){
  open=true;$('talk').classList.add('on');
  for(const node of document.querySelectorAll('header,main,nav'))node.inert=true;
  $('dismiss').focus({preventScroll:true});
  frame=requestAnimationFrame(drawOrb);
 }
}

/* Project rings of a rippling sphere. The WebView only receives a normalized level. */
function drawOrb(ms){
 if(!open)return;
 frame=requestAnimationFrame(drawOrb);
 if(ms-lastDraw<(still?250:32))return;
 lastDraw=ms;
 const canvas=$('gl'),g=canvas.getContext('2d');
 const size=Math.min(820,Math.round(canvas.clientWidth*devicePixelRatio));
 if(!size)return;
 if(canvas.width!==size)canvas.width=canvas.height=size;
 const processing=latest.phase==='thinking',speaking=latest.phase==='speaking';
 const energy=!still&&J.level&&!processing?J.level():0;
 envelope+=(energy-envelope)*(energy>envelope?.65:.22);
 const time=still?0:ms*.001;
 const pulse=still?0:Math.sin(time*(processing?4:2))*.014;
 const radius=.348+pulse+.054*envelope;
 const colors=processing?['#a8b5ff','#677bff']:speaking?['#b2f6ff','#509bff']:['#acfff2','#22c6bc'];
 g.setTransform(size/2,0,0,size/2,size/2,size/2);
 g.clearRect(-1,-1,2,2);
 const r=radius*2;
 const halo=g.createRadialGradient(0,0,0,0,0,1);
 halo.addColorStop(0,colors[1]+'55');halo.addColorStop(r*.89,colors[1]+'28');halo.addColorStop(1,colors[1]+'00');
 g.fillStyle=halo;g.fillRect(-1,-1,2,2);
 const core=g.createRadialGradient(-r*.34,-r*.44,0,0,0,r);
 core.addColorStop(0,colors[0]+'c9');core.addColorStop(.36,colors[1]+'b0');
 core.addColorStop(.79,'#051c43de');core.addColorStop(.96,colors[1]+'97');core.addColorStop(1,colors[0]+'58');
 g.beginPath();g.arc(0,0,r,0,Math.PI*2);g.fillStyle=core;g.fill();
 g.globalCompositeOperation='lighter';
 const tilt=.32+.27*Math.sin(time*.66),ct=Math.cos(tilt),st=Math.sin(tilt);
 g.rotate(.36*Math.sin(time*.38)-.4);
 for(let i=0;i<=62;i++){
  const lat=(i/62-.5)*Math.PI,height=Math.sin(lat),width=Math.cos(lat);
  const energyBand=Math.exp(-height*height*7);
  const shift=Math.sin(3*lat+time*.91);
  g.beginPath();
  for(let j=0;j<=96;j++){
   const angle=j*Math.PI/48,dx=Math.cos(angle),dz=Math.sin(angle);
   const ripple=(.06+envelope*.2)*Math.sin(3*angle+lat*5-time*2)+.052*Math.sin(2*angle+time*1.4);
   const y=height+ripple*energyBand;
   const x=width*dx,z=width*dz;
   const s=r*(1+envelope*.04*Math.cos(angle*5+time*4));
   g.lineTo(x*s,(y*ct+z*st)*s);
  }
  g.strokeStyle=shift>.2?colors[0]:colors[1];
  g.globalAlpha=.12+.26*energyBand+.16*(shift+1)/2;
  g.lineWidth=(1.2+energyBand*.8)/size;g.stroke();
 }
 g.globalAlpha=1;g.globalCompositeOperation='source-over';
}
