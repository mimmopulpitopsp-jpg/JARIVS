"use strict";
function showDue(title,message){
  let banner=document.getElementById("dueNotice");
  if(!banner){
    banner=document.createElement("dialog");
    banner.id="dueNotice";
    banner.setAttribute("aria-label","Avviso agenda");
    banner.setAttribute("aria-live","assertive");
    const dismiss=document.createElement("button");
    dismiss.textContent="Ho letto";dismiss.onclick=()=>banner.close();
    banner.append(dismiss);
    const reset=()=>banner.close();
    banner.onclose=()=>{removeEventListener("sessionlost",reset);banner.remove()};
    addEventListener("sessionlost",reset);
    document.body.append(banner);
  }
  const name=document.createElement("strong"),body=document.createElement("p");
  name.textContent=title;body.textContent=message;
  banner.prepend(name,body);
  if(!banner.open)banner.showModal();
}
function setupScene(getVoice,cloud){
  const node=id=>document.getElementById(id);
  const sceneButtons=document.querySelectorAll("[data-scene]");
  const panel=document.createElement("section");
  panel.innerHTML='<div class="choices"><button data-motion="full">Fluido</button><button data-motion="calm">Lento</button><button data-motion="off">Fermo</button></div>'+
    '<label class="choices glowRow">Bagliore <input id="sceneGlow" type="range" min="0" max="100"><output for="sceneGlow" id="glowValue"></output></label>'+
    '<div class="choices"><button id="sharedLook">Sincronizza aspetto con il PC</button></div><small role="status" id="lookHint"></small>';
  sceneButtons[0].parentNode.after(panel);
  const sync=node("sharedLook"),hint=node("lookHint"),black=node("black");
  const glow=node("sceneGlow");
  glow.value=localStorage.jarvisGlow??"70";
  function showGlow(){
    node("glowValue").textContent=glow.value+"%";
    localStorage.jarvisGlow=glow.value;
    node("core").style.filter="drop-shadow(0 0 "+(.4*glow.value)+"px rgba(9,134,253,"+(.004*glow.value)+"))";
  }
  glow.oninput=showGlow;
  glow.onchange=()=>{showGlow();if(enabled)save()};
  showGlow();
  const reduced=matchMedia("(prefers-reduced-motion: reduce)");
  const canvas=node("core"),pen=canvas.getContext("2d"),art=new Image();
  art.src="/icon.png";
  let style=localStorage.jarvisStyle||"plasma", motion=localStorage.jarvisMotion||"full";
  let enabled=false,ready=false,writing=false,changed=0,last=0;
  sync.hidden=!cloud;sync.disabled=true;
  function paintControls(){
    document.body.classList.toggle("black",localStorage.jarvisBackdrop==="black");
    black.setAttribute("aria-pressed",document.body.classList.contains("black"));
    sync.setAttribute("aria-pressed",enabled);
    sync.textContent=enabled?"✓ Aspetto sincronizzato":"Sincronizza aspetto con il PC";
    sceneButtons.forEach(b=>b.setAttribute("aria-pressed",b.dataset.scene===style));
    panel.querySelectorAll("[data-motion]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.motion===motion));
  }
  function apply(scene,speed){
    if(style!==scene)changed=performance.now();
    localStorage.jarvisStyle=style=scene;
    localStorage.jarvisMotion=motion=speed;
    paintControls();
  }
  function receive(value){
    if(!value||writing)return;
    ready=true;sync.disabled=false;
    enabled=!!value.enabled;
    if(enabled){
      if(Number.isInteger(value.glow)&&document.activeElement!==glow){
        glow.value=value.glow;showGlow();
      }
      apply(value.scene,value.motion);
    }
    else paintControls();
  }
  async function save(next=enabled){
    if(!ready||!cloud||writing)return;
    writing=true;sync.disabled=true;
    const sent={scene:style,motion,glow:glow.valueAsNumber,enabled:next};
    let success=false;
    try{
      const data=await cloud("appearance",sent);
      enabled=data.enabled;success=true;
      hint.textContent=enabled?"Scena, movimento e bagliore condivisi. Aggiornamento entro circa 30 secondi.":"Scelte locali su questo dispositivo.";
    }catch{hint.textContent="Sincronizzazione non riuscita. Riprova."}
    finally{writing=false;sync.disabled=false;paintControls()}
    if(success && enabled && (sent.scene!==style||sent.motion!==motion||sent.glow!==glow.valueAsNumber))save();
  }
  sync.onclick=()=>save(!enabled);
  black.onclick=()=>{
    localStorage.jarvisBackdrop=document.body.classList.contains("black")?"blue":"black";
    paintControls();
  };
  sceneButtons.forEach(b=>b.onclick=()=>{apply(b.dataset.scene,motion);if(enabled)save()});
  panel.querySelectorAll("[data-motion]").forEach(b=>b.onclick=()=>{apply(style,b.dataset.motion);if(enabled)save()});
  addEventListener("appearance",e=>receive(e.detail));
  if(cloud && location.pathname.startsWith("/pc/")){
    const refresh=async()=>{if(!document.hidden)try{receive((await cloud("list")).appearance)}catch{}};
    refresh();setInterval(refresh,20000);
    document.addEventListener("visibilitychange",refresh);
  }
  paintControls();
  function draw(now){
    requestAnimationFrame(draw);
    const still=reduced.matches||motion==="off";
    if(document.hidden||document.querySelector("dialog[open]")||!node("tool").hidden||
       now-last<(still?300:motion==="calm"?49:32))return;
    last=now;
    const t=still?0:now*(motion==="calm"?.0004:.001),v=getVoice();
    let e=.12;
    if(v?.input&&!still){
      (v.playing.size?v.meter:v.input).getFloatTimeDomainData(v.buffer);
      let level=0;
      for(const sample of v.buffer)level+=sample*sample;
      v.level=Math.max((v.level||0)*.83,Math.min(1,Math.sqrt(level/v.buffer.length)*7));
      e=.2+v.level*.8;
    }
    pen.setTransform(2.25,0,0,2.25,360,360);
    pen.clearRect(-160,-160,320,320);
    if(!still&&now-changed<620){
      const k=(now-changed)/620,z=1-Math.exp(-6*k)*Math.cos(7*k)*.4;
      pen.scale(z,z);
    }
    const halo=pen.createRadialGradient(0,0,3,0,0,155);
    halo.addColorStop(0,"#61eaff");halo.addColorStop(.24,"#1686cf99");halo.addColorStop(1,"#1089ff00");
    pen.save();pen.globalAlpha=Math.min(1,glow.valueAsNumber/70);
    pen.fillStyle=halo;pen.fillRect(-160,-160,320,320);pen.restore();
    if(style==="plasma"&&art.naturalWidth){
      pen.save();pen.rotate(t*.115);pen.beginPath();pen.arc(0,0,111+4*e,0,Math.PI*2);pen.clip();
      pen.drawImage(art,-151,-151,302,302);
      pen.rotate(-t*.29);pen.globalCompositeOperation="screen";
      pen.globalAlpha=.16+.18*e;pen.drawImage(art,-174,-174,348,348);pen.restore();
    }
    pen.save();pen.globalCompositeOperation="lighter";
    if(style==="vortice"){
      pen.rotate(-.366+.105*Math.sin(t*.43));
      for(const front of [false,true]){
        for(let j=0;j<40;j++){
          const f=j/40;
          pen.beginPath();
          for(let i=0;i<=64;i++){
            const a=Math.PI*(i/64+(front?0:1)),phase=a*3+f*16-t*(2.2-f);
            const d=132*(.23+.82*f+.025*Math.sin(phase));
            pen.lineTo(d*Math.cos(a),d*Math.sin(a)*.38+(.025+.08*e)*Math.sin(phase)*132);
          }
          pen.lineWidth=j%6===0?1.8:1;
          pen.strokeStyle=j%6===0?"#88ebffa0":"#268fff65";pen.stroke();
        }
        if(!front){
          pen.save();pen.globalCompositeOperation="source-over";
          pen.fillStyle="#030819";pen.beginPath();pen.arc(0,0,30+e*5,0,Math.PI*2);pen.fill();pen.restore();
        }
      }
    }else{
      const sphere=style==="sfera";
      for(let j=0;j<(sphere?28:5);j++){
        pen.beginPath();
        const lat=j/13.5-1,twist=.85*Math.sin(t*.45+lat*2.8)+.16*Math.sin(.31*t);
        for(let i=0;i<=96;i++){
          const a=Math.PI*2*i/96+j*.25+t*.5;
          if(sphere){
            const r=(111+5*e)*(1+(.052+.05*e)*Math.sin(3*a+4*lat+t)+.045*Math.cos(5*a-t*.6+lat*3)-.21*lat*lat);
            const x=r*Math.cos(a),y=r*Math.sin(a)*Math.cos(lat*1.12+.2*Math.sin(t*.57));
            pen.lineTo(x*Math.cos(twist)-y*Math.sin(twist),x*Math.sin(twist)+y*Math.cos(twist));
          }else{
            const r=(119+j*4)*(1+.025*Math.cos(4*a+2*t+j)+.05*e*Math.sin(6*a-3*t));
            pen.lineTo(r*Math.cos(a),r*Math.sin(a));
          }
        }
        pen.lineWidth=1.4;pen.strokeStyle=j%4?"#33abff66":"#93efffa6";pen.stroke();
      }
    }
    pen.restore();
    for(let j=0;j<126;j++){
      const a=j*(Math.PI*2/126)+t*.045,major=j%7===0,d=145+Math.cos(j*2.7+t)*1.6;
      pen.beginPath();pen.moveTo(Math.cos(a)*d,Math.sin(a)*d);
      pen.lineTo(Math.cos(a)*(d+(major?5:1.6)),Math.sin(a)*(d+(major?5:1.6)));
      pen.lineWidth=major?1.4:.9;pen.strokeStyle=major?"#a8eeffbb":"#77cfff55";pen.stroke();
    }
  }
  requestAnimationFrame(draw);
  return reduced;
}
