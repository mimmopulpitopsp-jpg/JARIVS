// Shared by the paired dashboard, Home and Cloud. Never render task data as HTML.
function mountDevelopment(root, request, cloud = false) {
  const states = {scheduled:"Programmata",queued:"In coda",running:"In corso",approval:"Da autorizzare",
    review:"Da revisionare",applying:"Applicazione",done:"Completata",failed:"Errore",cancelled:"Annullata"};
  let busy = false, previous = "", selected = "", ticket = "", expires = 0, generation = 0;
  let diveMode = "act", diveWindow = "";
  function node(parent, tag, text="", cls="") {
    const n = document.createElement(tag);
    n.className = cls;
    n.textContent = text;
    parent.append(n);
    return n;
  }
  function button(parent, text, click, style="") {
    const el = node(parent,"button",text,(cloud?"btn ":"ju-mini-btn ")+style);
    el.type = "button";
    el.onclick = click;
    return el;
  }
  function row(parent) {
    const el = node(parent,"div","",cloud?"remote-keys":"ju-form-row");
    el.style.marginBlock = "10px";
    return el;
  }
  function block(parent, text) {
    const n = node(parent,"div",text,cloud?"remote-status":"ju-sub");
    n.style.whiteSpace = "pre-wrap";
    n.style.overflowWrap = "anywhere";
    return n;
  }
  const header = row(root);
  node(header,"b","Sviluppo di JARVIS","ju-title");
  button(header,"Aggiorna",()=>refresh(true));
  const form = row(root);
  const goal = node(form,"input","",cloud?"remote-key":"ju-input");
  goal.placeholder = "Descrivi la modifica o il problema";
  goal.setAttribute("aria-label", goal.placeholder);
  goal.maxLength = 4000;
  Object.assign(goal.style,{flex:"1 1 240px",minWidth:"0",textTransform:"none",letterSpacing:"normal"});
  button(form,"Prepara",()=>start("development"),"accent");
  button(form,"Diagnosi",()=>start("audit"));
  const architecture = button(form,"Struttura",()=>run({action:"architecture",task:goal.value.trim()}));
  architecture.hidden = true;
  const daily = button(form,"Diagnosi giornaliera",()=>run({action:"audit_schedule",enabled:daily.dataset.on!=="true"}));
  daily.hidden = true;
  const message = block(root,"");
  message.setAttribute("role","status");
  const sky = node(root,"div");
  const list = node(root,"div");
  async function call(data) {
    const result = await request(data);
    if (!result || result.error) throw Error(result?.error || "Risposta mancante.");
    return result;
  }
  async function run(body, success) {
    if (busy) return;
    const current = generation;
    if (body.connected) {
      if (!ticket || Date.now() >= expires) {
        ticket = ""; previous = "";
        message.textContent = "Premi di nuovo Collegati al PC.";
        return refresh();
      }
      body.ticket = ticket;
    }
    busy = true;
    message.textContent = "Attendi…";
    try {
      const result = await call(body);
      if (current !== generation) return;
      message.textContent = result.message?.includes("[CONFIRMATION_PENDING]")
        ? "Conferma l’avvio sul PC. Per interrompere puoi usare anche Esc due volte." : result.message || "";
      if (success) success(result);
      previous = "";
    } catch (e) { if (current === generation) message.textContent = e.message; }
    finally { if (current === generation) busy = false; }
    if (body.action !== "preview") refresh();
  }
  function start(agent) {
    const task = goal.value.trim() || (agent === "audit" ? "Diagnosi dei componenti di JARVIS" : "");
    if (!task) return goal.focus();
    run({action:"start",task,agent},()=>{goal.value=""});
  }
  function renderSky(s) {
    sky.replaceChildren();
    if (!s) return;
    const card = node(sky,"div","",cloud?"glass remote-card":"ju-card");
    node(card,"b","OpenSkydive · "+s.phase);
    block(card,[s.model,s.task,...s.steps.slice(-3),s.summary,s.verdict,s.failure].filter(Boolean).join("\n"));
    const options = row(card);
    const mode = node(options,"select","",cloud?"remote-key":"ju-input");
    for (const [value,label] of [["act","Esegui"],["dry","Anteprima"],["guide","Guida"]]) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      mode.append(option);
    }
    mode.value = diveMode;
    mode.onchange = () => { diveMode = mode.value; };
    const windowName = node(options,"input","",cloud?"remote-key":"ju-input");
    windowName.placeholder = "Finestra (facoltativo)";
    windowName.setAttribute("aria-label", windowName.placeholder);
    windowName.value = diveWindow;
    windowName.oninput = () => { diveWindow = windowName.value; };
    const buttons = row(card);
    if (!ticket || Date.now() >= expires) {
      block(card,"Per operare sul desktop premi Collegati al PC. La conferma è sul PC.");
      button(buttons,"Collegati al PC",()=>run({action:"sky_connect"}, data=>{
        ticket = data.ticket;
        expires = Date.now()+290000;
        renderSky(s);
      }));
    } else {
      button(buttons,"Avvia procedura grafica",()=>{
        const task=goal.value.trim();
        if (!task) return goal.focus();
        run({action:"sky_start",task,connected:true,engine:"openskydive",mode:diveMode,window:diveWindow.trim()});
      });
      button(buttons,"Modelli e tempi",()=>run({action:"sky_models",connected:true}));
      if (!s.active) button(buttons,"Prova modulo",()=>{
        if (confirm("Aprire una prova sul PC con dati fittizi? Il provider di OpenSkydive può ricevere schermate e addebitare costi."))
          run({action:"sky_benchmark",connected:true});
      });
      if (s.active) block(card, s.phase==="paused" ? "Per riprendere usa l’overlay sul PC." :
        s.phase==="waiting_for_user" ? "Controlla la richiesta nell’overlay sul PC." :
        "Muovi il mouse o usa la tastiera per mettere in pausa sul PC.");
      button(buttons,"Scollegati",()=>{ticket="";renderSky(s)});
    }
    if (s.active || s.phase==="unknown") button(buttons,"Interrompi",()=>run({action:"sky_stop"}),"danger");
  }
  function renderTask(t, service) {
    const card = node(list,"div","",cloud?"glass remote-card":"ju-card");
    card.style.marginBlock = "12px";
    node(card,"b",(states[t.status] || t.status)+" · "+(t.model || t.agent));
    block(card,[t.task, t.id+" · "+new Date(t.created*1000).toLocaleString("it"),
      t.used.rounds+" passaggi · "+Math.round(t.used.seconds)+" s",t.plan,
      t.changed?.length?"File · "+t.changed.join(", "):"", t.tests?.length?"Test · "+t.tests.join(", "):"",
      t.version?"Versione · "+t.version.slice(0,12):"",t.status==="review"?t.summary:"",
      t.test_error?"Tentativo precedente · "+t.test_error:"",t.error,t.result].filter(Boolean).join("\n"));
    if (t.status==="running") block(card,t.progress.join("\n"));
    const actions = row(card);
    const id = t.id;
    if (t.agent==="audit" && t.status==="done") {
      button(actions,"Prepara correzione",()=>{
        goal.value=("Verifica queste osservazioni, prepara una correzione minima con test solo se riproducibile.\n"+t.result).slice(0,4000);
        goal.focus();
      });
    }
    if (t.status==="approval") {
      block(card,"Il provider riceverà la richiesta e il contesto dei sorgenti. Possibili costi.");
      button(actions,"Autorizza "+t.endpoint,()=>{
        if (confirm("Inviare richiesta e sorgenti selezionati a "+t.endpoint+"?"))
          run({action:"authorize",id,approval:t.approval});
      },"accent");
    }
    if (t.status==="review") {
      button(actions,"Confronta",()=>run({action:"preview",id},p=>{
        const details = node(card,"div");
        selected=id;
        actions.querySelector("button").disabled=true;
        block(details,p.reason+"\n"+p.risks);
        const pre = node(details,"pre",p.diff);
        Object.assign(pre.style,{overflow:"auto",maxHeight:"50vh",fontSize:"12px",whiteSpace:"pre"});
        if (service) {
          button(details,"Verifica sul PC",()=>run({action:"transfer",id,reviewed:p.reviewed}));
        } else {
          button(details,"Approva e applica",()=>{
            if (confirm("Hai controllato il confronto e le interfacce? Un redesign richiede richiesta e approvazione esplicite. Applicare la versione "+t.version.slice(0,12)+" sul PC e riavviare in seguito?")) {
              selected="";
              run({action:"install",id,reviewed:p.reviewed});
            }
          },"accent");
        }
        button(details,"Chiudi confronto",()=>{selected="";refresh(true)});
      }));
    }
    if (["queued","running","review","approval","scheduled"].includes(t.status))
      button(actions,["review","approval"].includes(t.status)?"Rifiuta":"Interrompi",
             ()=>{selected="";run({action:"cancel",id})},"danger");
    if (t.status==="done" && t.version && !t.restored && !service)
      button(actions,"Ripristina",()=>{
        if (confirm("Ripristinare i file precedenti a "+t.version.slice(0,12)+"?"))
          run({action:"rollback",id,version:t.version});
      });
  }
  async function refresh(force=false) {
    if (busy || (selected && !force)) return;
    const current = generation;
    if (force) {selected="";previous="";message.textContent="";}
    busy = true;
    try {
      const data = await call({action:"list"});
      if (current !== generation) return;
      architecture.hidden = data.service;
      daily.hidden = !data.schedule;
      if (data.schedule) {
        daily.dataset.on = String(data.schedule.daily);
        daily.textContent = data.schedule.daily ? "Disattiva diagnosi giornaliera" : "Attiva diagnosi giornaliera";
        daily.title = data.schedule.daily ? "Prossima diagnosi · "+new Date(data.schedule.next*1000).toLocaleString("it") : "Solo controlli locali";
      }
      const snapshot = JSON.stringify(data);
      if (snapshot !== previous) {
        previous = snapshot;
        renderSky(data.sky);
        list.replaceChildren();
        if (!data.tasks.length) block(list,"Nessuna attività di sviluppo.");
        data.tasks.forEach(t=>renderTask(t, data.service));
      }
    } catch(e) {if (current === generation) message.textContent=e.message;}
    finally {if (current === generation) busy=false;}
  }
  setInterval(()=>{if (!document.hidden && root.getClientRects().length && (!cloud || root.closest("dialog")?.open)) refresh()},3500);
  function reset(){
    generation++; busy=false; selected="";ticket="";previous="";diveWindow="";diveMode="act";
    list.replaceChildren();sky.replaceChildren();goal.value="";message.textContent="";daily.hidden=architecture.hidden=true;
  }
  if (!cloud) document.querySelectorAll(".tab").forEach(tab=>tab.addEventListener("click",()=>{
    if (tab.dataset.page!=="development-page") reset();
  }));
  return {refresh,reset};
}
