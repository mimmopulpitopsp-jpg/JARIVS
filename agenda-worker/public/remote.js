"use strict";
(()=>{
const feed=$("log");let voice=null;
const tools=[
 ["mouse","Mouse","M6 9a6 6 0 0 1 12 0v6a6 6 0 0 1-12 0zM12 7v3"],
 ["screen","Schermo","M3 4h18v13H3zM12 17v4M8 21h8"],
 ["control","Audio","M4 10h4l5-5v14l-5-5H4zM16 8q4 4 0 8M19 5q6 7 0 14"],
 ["more","Altro","M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"],
 ["smarthome","Casa","M2 11l10-9 10 9M5 9v12h14V9M10 21v-7h4v7"],
 ["plugs","Prese","M8 3v5M16 3v5M5 8h14v4a7 7 0 0 1-14 0zM12 19v3"],
 ["automations","Automazioni","M14 2L5 14h6l-1 8 9-12h-6z"],
 ["plugins","Plugin","M3 5h6a3 3 0 1 1 6 0h5v6a3 3 0 1 0 0 6v4H3z"],
 ["apps","Applicazioni","M3 4h18v16H3zM3 9h18M10 9v11"],
 ["security","Sicurezza","M12 2l8 3v7q0 6-8 10-8-4-8-10V5zM8 12l3 3 5-6"],
 ["diag","Sistema","M2 12h5l3-9 4 18 3-9h5"],
 ["development","Sviluppo","M8 6l-6 6 6 6M16 6l6 6-6 6M14 4l-4 16"],
 ["chat","Chat del PC","M4 4h16v13H9l-5 4zM8 9h8M8 13h5"]
];
function icon(path){return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+path+'"/></svg>'}
for(const [i,[id,label,path]] of tools.entries()){
  const b=document.createElement("button");
  b.innerHTML=icon(path)+label;
  if(id==="more")b.id="more";
  b.onclick=()=>showTool(id);
  if(i<4)$("shortcuts").append(b);
  if(id!=="more"){
    const other=b.cloneNode(true);other.onclick=b.onclick;$("allTools").append(other);
  }
}
$("back").onclick=closeTool;
$("done").onclick=()=>$("drawer").close();
$("home").onclick=()=>{$("message").focus();feed.scrollTop=feed.scrollHeight};
$("drawer").onclick=e=>{if(e.clientY<$("drawer").getBoundingClientRect().top)$("drawer").close()};
const reduced=setupScene(()=>voice,api);
let awake;
$("keep").onclick=async()=>{
 try{
  if(awake){await awake.release();return}
  awake=await navigator.wakeLock.request("screen");
  $("keep").setAttribute("aria-pressed",true);
  awake.onrelease=()=>{awake=null;$("keep").setAttribute("aria-pressed",false)};
 }catch{$("keep").textContent="Blocco schermo non disponibile"}
};


addEventListener("voicechange",event=>{voice=event.detail;$("preview").disabled=!!voice});
$("agenda").onclick=()=>{$("planner").showModal();refresh()};
$("orb").onclick=()=>{if(online)$("listen").click()};
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>b.closest("dialog").close());
const sample=new Audio();
$("preview").onclick=async()=>{
  if(voice)return;
  if(!sample.paused){sample.pause();return}
  sample.src="/english-"+localStorage.jarvisVoice.toLowerCase()+".wav";
  try{await sample.play()}catch{$("voiceHint").textContent="Anteprima non disponibile."}
};
sample.onplaying=()=>$("preview").textContent="Ferma anteprima";
sample.onpause=sample.onended=()=>$("preview").textContent="Ascolta la voce in inglese";
$("drawer").addEventListener("close",()=>sample.pause());
function chooseVoice(name){
  sample.pause();
  $("preview").hidden=!["Charon","Algieba"].includes(name);
  $("voiceHint").textContent="Il timbro cambia alla prossima conversazione.";
  localStorage.jarvisVoice=name;
  document.querySelectorAll("[data-voice]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.voice===name));
}
document.querySelectorAll("[data-voice]").forEach(b=>b.onclick=()=>chooseVoice(b.dataset.voice));
chooseVoice(localStorage.jarvisVoice||"Charon");

// Enrollment is separate from the PC button. No incoming approval prompts.
const setup=$("setupState");
let candidate;
$("drawer").addEventListener("close",()=>{
  candidate=null;
  $("addPhone").textContent="Aggiungi dispositivo";
  setup.textContent="";
});
$("addPhone").onclick=async()=>{
  const button=$("addPhone");
  button.disabled=true;
  try{
    if(candidate){
      const response=await api("pair-answer",{id:candidate,accept:true});
      setup.textContent=response.ok?"Dispositivo aggiunto.":"Richiesta scaduta.";
      candidate=null;
      button.textContent="Aggiungi dispositivo";
      return;
    }
    const item=await api("pair-current");
    if(!$("drawer").open)return;
    if(!item.id){setup.textContent="Sul nuovo telefono apri Altro → Configura dispositivo.";return}
    candidate=item.id;
    setup.textContent="Controlla che il numero coincida. Il nuovo dispositivo sostituirà il telefono precedente e avrà accesso a memoria e PC.";
    button.textContent="Aggiungi "+item.label;
  }catch(e){setup.textContent=e.message}
  finally{button.disabled=false}
};
$("enroll").onclick=async()=>{
  const button=$("enroll");
  button.disabled=true;
  try{
    let result=await api("enroll");
    setup.textContent="Dispositivo "+result.label+" · Apri Remote sul PC e scegli Altro → Aggiungi dispositivo.";
    while(result.pending && $("drawer").open){
      await new Promise(resolve=>setTimeout(resolve,1300));
      if(!$("drawer").open)return;
      result=await api("pair-check");
    }
    if(result.ok){$("drawer").close();await refresh()}
  }catch(e){setup.textContent=e.message}
  finally{button.disabled=false}
};
let pending="local",attempt=0;
$("relink").textContent="Collega PC";
$("relink").onclick=()=>connectPC(pending);
$("connection").onclick=()=>connectPC("local");
function closeTool(){
  attempt++;
  $("relink").disabled=false;
  $("tool").hidden=true;
}
function showTool(id){
  if(id==="more")return $("drawer").showModal();
  pending=id;
  $("drawer").close();
  $("toolName").textContent=tools.find(t=>t[0]===id)?.[1]||"Jarvis PC";
  $("pcMessage").textContent="Questo strumento richiede il PC. Premi Collega PC per continuare.";
  $("tool").hidden=false;
}
async function connectPC(id){
  $("drawer").close();
  const current=++attempt;
  pending=id;
  $("stop").click();
  $("toolName").textContent=tools.find(t=>t[0]===id)?.[1]||"Jarvis PC";
  $("tool").hidden=false;
  $("pcMessage").textContent="Collegamento al PC…";
  $("relink").disabled=true;
  try{
    await resumeHome();
    if(current!==attempt)return;
    const {ticket}=await api("pc-link");
    if(current!==attempt)return;
    const grant=await api("bridge/dashboard-login",{ticket});
    if(current!==attempt)return;
    if(!grant.ok||!grant.token||!grant.key)throw Error("Accesso al PC non confermato.");
    sessionStorage.jarvis_token=grant.token;
    sessionStorage.jarvis_key=grant.key;
    location.assign("/pc/"+(id==="local"?"":"#tool="+id));
  }catch(e){
    if(current===attempt)$("pcMessage").textContent=e.message||"Sblocca il PC e riprova.";
  }finally{if(current===attempt)$("relink").disabled=false}
}
addEventListener("sessionlost",closeTool);
addEventListener("pageshow",e=>{if(e.persisted){closeTool();refresh()}});
addEventListener("click",event=>{
  const target=event.target.closest("button,.boot,summary");
  if(target&&!reduced.matches)target.animate([{scale:".88",filter:"brightness(1.7)"},{scale:"1.035"},{scale:"1",filter:"brightness(1)"}],{duration:320,easing:"ease-out"});
});
})();
