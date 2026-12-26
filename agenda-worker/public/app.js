"use strict";
const $=id=>document.getElementById(id);
const installed=matchMedia("(display-mode: standalone)").matches || navigator.standalone;
const ios=/iPhone|iPad|iPod/.test(navigator.userAgent);
let key,kind="reminder",items=[],online=false,hasPush=false;
const announced=new Set();
const say=msg=>($("planner").open?$("agendaStatus"):$("status")).textContent=msg;
$("today").textContent=new Date().toLocaleDateString("it-IT",{weekday:"short",day:"numeric",month:"long"});
$("notes").value=localStorage.notes||"";
$("notes").oninput=()=>{try{localStorage.notes=$("notes").value}catch{say("Impossibile salvare la nota.")}};
const worker=navigator.serviceWorker?.register("/sw.js").catch(()=>null);
let launch=location.hash.match(/^#start=([a-f0-9-]{36})$/)?.[1];
let openAgenda=location.hash==="#agenda";
navigator.serviceWorker?.addEventListener("message",e=>{
  if(e.data==="agenda"&&online&&!$("planner").open)$("agenda").click();
});
if(location.hash)history.replaceState(null,"","/");
let restoring=null;
async function restore(){
  if(launch){
    const grant=launch;
    launch=null;
    await api("desktop-start",{grant});
    return;
  }
  const reg=await worker;
  const sub=await reg?.pushManager?.getSubscription().catch(()=>null);
  if(!sub)return;
  // Only present an existing subscription if the session cookie is absent.
  const info=await api("list",{endpoint:sub.endpoint});
  if(info.guest)await api("restore-phone",{sub:sub.toJSON()});
}
function resumeHome(){
  return restoring??=restore().catch(()=>{});
}
function guest(){
  const wasOnline=online;
  online=false;
  $("agenda").hidden=true;
  $("connection").classList.remove("active");
  $("connection").title="Collega PC";
  items=[];draw();
  document.querySelectorAll("dialog[open]").forEach(d=>d.close());
  if(wasOnline)dispatchEvent(new Event("sessionlost"));
  $("voiceState").textContent="Apri la Home abituale o configura il dispositivo in Altro.";
  $("enroll").hidden=false;
  $("addPhone").hidden=true;
  for(const name of ["message","send","listen","stop","recall","memOpen"])$(name).disabled=true;
}
async function api(op,data={}){
  const res=await fetch("/api/"+op,{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify(data),signal:AbortSignal.timeout(op==="chat"?35000:15000)});
  if(op.startsWith("bridge/") && !res.ok){
    if(res.status===423)throw Error("Sblocca Jarvis sul PC e riprova.");
    throw Error("Connessione al PC non riuscita. Verifica che Jarvis sia aperto e riprova.");
  }
  if(res.status===401){
    guest();
    throw Error("Configura il dispositivo in Altro.");
  }
  const value=await res.json();
  if(!res.ok)throw Object.assign(Error(value.error||"Operazione non riuscita."),{expired:value.expired===true});
  return value;
}
function error(e){say(e instanceof TypeError || e.name==="TimeoutError"?"Connessione assente. Verifica le scadenze prima di riprovare.":e.message)}
const reducedMotion=matchMedia("(prefers-reduced-motion: reduce)");
const actions={timer:"Avvia timer",alarm:"Imposta sveglia",reminder:"Aggiungi promemoria"};
const two=n=>String(n).padStart(2,"0");
let listVersion=0, saving=false;
function feedback(message,mode){
  const node=$("agendaStatus");
  node.textContent=message;
  node.className=mode;
  if(!reducedMotion.matches)node.animate([{opacity:.3,translate:"0 -6px"},{opacity:1,translate:"0 0"}],{duration:240});
  node.scrollIntoView({block:"nearest"});
}
function select(k){
  if(saving)return;
  kind=k;
  for(const b of document.querySelectorAll("[data-kind]"))b.setAttribute("aria-pressed",b.dataset.kind===kind);
  $("text").required=k==="reminder";
  $("text").placeholder=k==="reminder"?"Cosa vuoi ricordare?":"Nome facoltativo";
  $("duration").hidden=$("presets").hidden=k!=="timer";
  $("schedule").hidden=k==="timer";
  $("add").textContent=actions[k];
  $("agendaStatus").textContent="";
  if(!reducedMotion.matches)$("new").animate([{opacity:.25,translate:"0 9px"},{opacity:1,translate:"0 0"}],{duration:260});
}
for(const b of document.querySelectorAll("[data-kind]"))b.onclick=()=>select(b.dataset.kind);
for(const b of document.querySelectorAll("[data-min]"))b.onclick=()=>{
  $("minutes").value=b.dataset.min;
  $("seconds").value=0;
};
select(kind);
function nextHour(){
  const later=new Date(Date.now()+3600000);
  $("day").value=[later.getFullYear(),two(later.getMonth()+1),two(later.getDate())].join("-");
  $("when").value=two(later.getHours())+":"+two(later.getMinutes());
}
nextHour();
function dueTime(){
  if(!$("day").value||!$("when").value)return NaN;
  const [year,month,day]=$("day").value.split("-").map(Number);
  const [hour,minute]=$("when").value.split(":").map(Number);
  const date=new Date(year,month-1,day,hour,minute);
  return date.getHours()===hour?date.getTime():NaN;
}
$("new").onsubmit=async e=>{
  e.preventDefault();
  if(saving)return;
  const m=Number($("minutes").value),s=Number($("seconds").value);
  if(kind==="timer"&&(!Number.isInteger(m)||!Number.isInteger(s)||m<0||m>1440||s<0||s>59||m+s===0))
    return feedback("Scegli una durata positiva con secondi da 0 a 59.","invalid");
  const due=kind==="timer"?Date.now()+1000*(m*60+s):dueTime();
  if(!Number.isFinite(due)||due<=Date.now())return feedback("Scegli una data e un’ora future. Per domattina cambia anche il giorno.","invalid");
  const text=$("text").value.trim()||{timer:"Timer",alarm:"Sveglia"}[kind];
  if(!text)return feedback("Scrivi il testo del promemoria.","invalid");
  saving=$("add").disabled=true;
  $("add").textContent="Salvataggio…";
  feedback("Invio in corso…","pending");
  try{
    const result=await api("save",{kind,due,text});
    if(!result.ok)throw Error("Salvataggio non confermato.");
    $("text").value="";
    if(result.item){
      listVersion++;
      items=[result.item,...items.filter(x=>x.id!==result.item.id)].sort((a,b)=>a.due-b.due);
      draw(result.item.id);
    }else await refresh();
    const label=kind==="timer"?"Timer avviato · "+formatTime(m*60+s):
      (kind==="alarm"?"Sveglia impostata":"Promemoria salvato")+" · "+new Date(due).toLocaleString("it-IT",{dateStyle:"short",timeStyle:"short"});
    feedback("✓ "+label+pushWarning(result),"saved");
    if(kind==="timer")$("items").querySelector(".newItem")?.scrollIntoView({block:"nearest",behavior:reducedMotion.matches?"auto":"smooth"});
  }catch(err){
    feedback(err.name==="TimeoutError"||err instanceof TypeError?"Salvataggio non confermato. Aggiorna l’elenco prima di riprovare.":err.message,"invalid");
  }finally{
    saving=$("add").disabled=false;
    $("add").textContent=actions[kind];
  }
};
function formatTime(seconds){
  return (seconds>=3600?Math.floor(seconds/3600)+":":"")+two(Math.floor(seconds/60)%60)+":"+two(seconds%60);
}
function tick(){
  if(document.hidden)return;
  const now=Date.now();
  if(online&&!hasPush){
    for(const item of items){
      if(item.due>now||now-item.due>3600000||announced.has(item.id))continue;
      announced.add(item.id);
      showDue(({timer:"Timer terminato",alarm:"Sveglia",reminder:"Promemoria"})[item.kind],item.text);
    }
  }
  for(const t of document.querySelectorAll("#items [data-due]")){
    const ms=Math.max(0,Number(t.dataset.due)-now);
    const seconds=Math.ceil(ms/1000);
    const label=seconds?formatTime(seconds):"Terminato";
    if(t.textContent!==label)t.textContent=label;
    const ring=t.closest(".row").querySelector(".arc");
    ring.style.strokeDashoffset=String(100*(1-Math.min(1,ms/Number(t.dataset.span))));
    ring.classList.toggle("ending",seconds<=10);
  }
  const timer=items.find(i=>i.kind==="timer"&&i.due>now);
  $("activeTimer").hidden=!timer;
  if(timer){
    const label="◷  "+formatTime(Math.ceil((timer.due-now)/1000))+"  ·  "+timer.text;
    if($("activeTimer").textContent!==label)$("activeTimer").textContent=label;
  }
}
$("activeTimer").onclick=()=>{$("agenda").click();$("items").scrollIntoView({block:"nearest"})};
function draw(added){
  $("items").replaceChildren();
  if(!items.length)$("items").textContent="Nessun avviso attivo.";
  for(const item of items){
    const row=document.createElement("div"),name=document.createElement("div"),
      title=document.createElement("b"),time=document.createElement("small"),remove=document.createElement("button");
    row.className="row"+(item.id===added?" newItem":"");
    title.textContent=item.text;
    if(item.kind==="timer"){
      time.dataset.due=item.due;
      time.dataset.span=Math.max(1,item.due-(item.started||Date.now()));
      row.insertAdjacentHTML("afterbegin",'<svg class="dial" aria-hidden="true" viewBox="0 0 48 48"><circle cx="24" cy="24" r="20"/><circle class="arc" cx="24" cy="24" r="20" pathLength="100" stroke-dasharray="100"/></svg>');
    }else time.textContent=new Date(item.due).toLocaleString("it-IT",{dateStyle:"short",timeStyle:"short"});
    name.append(title,time," · "+item.source);
    remove.textContent=item.source==="PC"?"Silenzia":"Annulla";
    remove.onclick=async()=>{
      remove.disabled=true;
      try{
        await api("delete",{id:item.id});
        listVersion++;
        items=items.filter(x=>x.id!==item.id);
        draw();
        feedback(item.source==="PC"?"Avviso disattivato su iPhone. Resta attivo sul PC.":"Avviso annullato.","saved");
      }catch(e){remove.disabled=false;error(e)}
    };
    row.append(name,remove);
    $("items").append(row);
  }
  tick();
}
function pushWarning(result){
  if(!$("push").hidden&&!hasPush)return " · Attiva le notifiche su questo dispositivo.";
  return result.subscribed?"":" · Attiva le notifiche sul telefono.";
}
function pushStatus(delivery){
  if(!delivery)return "";
  const message={accepted:"Accettato dal servizio push, ricezione da confermare.",
    shown:"Il telefono ha confermato la visualizzazione.",retry:"Invio fallito, nuovo tentativo in corso.",
    expired:"Iscrizione scaduta. Riattiva le notifiche.",sending:"Invio in corso."}[delivery.state];
  return message?" Ultimo avviso · "+new Date(delivery.at).toLocaleString("it-IT",{dateStyle:"short",timeStyle:"short"})+" · "+message:"";
}
async function refresh(){
  const version=++listVersion;
  try{
    await resumeHome();
    const reg=await worker;
    const sub=await reg?.pushManager?.getSubscription().catch(()=>null);
    const info=await api("list",{endpoint:sub?.endpoint});
    if(version!==listVersion)return;
    if(info.guest){
      if(online || !$("listen").disabled)guest();
      return;
    }
    const first=!online;
    online=true;
    $("enroll").hidden=true;
    $("addPhone").hidden=!info.desktop;
    $("wakeAdmin").hidden=!info.desktop;
    $("wakeHelp").hidden=!!info.desktop;
    items=info.items;key=info.key;
    hasPush=!!(sub && info.current && (!sub.expirationTime||sub.expirationTime>Date.now())
      && window.Notification?.permission==="granted");
    dispatchEvent(new CustomEvent("appearance",{detail:info.appearance}));
    if(first){
      $("voiceState").textContent="Pronto";
      for(const name of ["message","send","listen","stop","recall","memOpen","clip"])$(name).disabled=false;
    }
    draw();
    $("connection").hidden=false;
    $("connection").title=info.connected?"Collega PC":"PC offline";
    $("agenda").hidden=false;
    if(openAgenda){openAgenda=false;$("planner").showModal()}

    if(first)dispatchEvent(new Event("sessionready"));
    $("connection").classList.toggle("active",info.connected);
    $("push").hidden=!!info.desktop;
    $("renewPush").hidden=!!info.desktop||!sub||window.Notification?.permission!=="granted";
    if(info.desktop){
      $("hint").textContent=(info.subscribed?"Telefono registrato.":"Attiva le notifiche dalla Home del telefono.")+pushStatus(info.delivery);
      return;
    }
    const active=hasPush;
    $("push").textContent=active?"Notifiche attive · Invia prova":"Attiva notifiche";
    $("hint").textContent=(ios&&!installed?"Apri dalla Home per ricevere le notifiche.":active?
      "Avvisi attivi anche a PC spento. Serve Internet.":"Attiva gli avvisi su questo dispositivo.")+pushStatus(info.delivery);
  }catch(e){$("connection").classList.remove("active");error(e)}
}
$("push").onclick=()=>activatePush(false);
$("renewPush").onclick=()=>{
  if(confirm("Vuoi sostituire l’iscrizione di questo telefono e ricevere una nuova prova?"))activatePush(true);
};
async function activatePush(renew){
  if(ios&&!installed){say("In Safari scegli Condividi → Aggiungi alla schermata Home.");return}
  if(!worker||!("Notification" in window)||!("PushManager" in window)){say("Push non disponibile. Apri dalla Home su iOS 16.4 o successivo.");return}
  $("renewPush").disabled=$("push").disabled=true;
  try{
    if(await Notification.requestPermission()!=="granted")throw Error("Abilita le notifiche di Jarvis nelle impostazioni.");
    if(!await worker)throw Error("Registrazione non disponibile. Riapri dalla Home.");
    const reg=await navigator.serviceWorker.ready;
    const bytes=Uint8Array.from(atob(key.replace(/-/g,"+").replace(/_/g,"/")+"=".repeat((4-key.length%4)%4)),c=>c.charCodeAt(0));
    let sub=await reg.pushManager.getSubscription();
    if((renew&&sub)||(sub?.expirationTime&&sub.expirationTime<=Date.now())||
       (sub?.options?.applicationServerKey && String(new Uint8Array(sub.options.applicationServerKey))!==String(bytes))){
      await sub.unsubscribe();sub=null;
    }
    const subscribe=()=>reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes});
    sub=sub||await subscribe();
    try{await api("subscribe",{sub})}
    catch(e){
      if(!e.expired)throw e;
      await sub.unsubscribe();
      await api("subscribe",{sub:await subscribe()});
    }
    say("Prova accettata dal servizio push. Controlla il telefono.");
    await refresh();
  }catch(e){error(e);if(renew)await refresh()}finally{$("renewPush").disabled=$("push").disabled=false}
};
$("refresh").onclick=()=>refresh();
setInterval(tick,250);
setInterval(()=>{if(online&&!document.hidden)refresh()},20000);
addEventListener("online",refresh);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh()});
refresh();
