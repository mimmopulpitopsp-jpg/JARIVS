const {JSDOM}=require("jsdom"),fs=require("fs");const BASE="http://127.0.0.1:8799";
const sleep=ms=>new Promise(r=>setTimeout(r,ms));let fails=0;
const ok=(c,m)=>{console.log((c?"OK   ":"FAIL ")+m);if(!c)fails++};
const calls=()=>JSON.parse(fs.readFileSync("/tmp/ha_calls.json"));
(async()=>{
 const dom=await JSDOM.fromURL(BASE+"/",{runScripts:"dangerously",resources:"usable",pretendToBeVisual:true,beforeParse(w){
  w.prompt=()=>"tok";w.alert=()=>{};w.confirm=()=>true;w.fetch=(u,o)=>fetch(new URL(u,BASE).href,o);w.speechSynthesis={cancel(){}}}});
 const w=dom.window,d=w.document,$=s=>d.querySelector(s),$$=s=>[...d.querySelectorAll(s)];
 const errs=[];w.addEventListener("error",e=>errs.push(e.message));
 await sleep(1200);
 $$("nav button").find(b=>b.dataset.t=="casa").click();await sleep(1500);
 ok($$("#homebody .dev").length>=9,"pannello Casa mostra i dispositivi ("+$$("#homebody .dev").length+")");
 ok($$("#homebody .room").some(r=>r.textContent=="Senza stanza")&&$$("#homebody .room").some(r=>r.textContent=="Sensori"),"gruppi: Senza stanza e Sensori");
 ok(!!$("[data-hc][data-e='light.camera'][data-a='on']"),"pulsante Accendi per la luce camera");
 // 1) click diretto
 $("[data-hc][data-e='light.camera'][data-a='on']").click();await sleep(800);
 ok(calls().some(c=>c[0]=="/api/services/light/turn_on"&&c[1].entity_id=="light.camera"),"click Accendi -> Home Assistant riceve light.turn_on");
 // 2) slider luminosita'
 const sl=$("[data-hr][data-e='light.salotto']");sl.value="35";sl.dispatchEvent(new w.Event("change",{bubbles:true}));await sleep(800);
 ok(calls().some(c=>c[1].entity_id=="light.salotto"&&c[1].brightness_pct==35),"slider luminosita' -> brightness_pct 35");
 // 3) termostato +
 $("[data-hc][data-e='climate.casa'][data-a='temperature'][data-v='21.5']").click();await sleep(800);
 ok(calls().some(c=>c[0]=="/api/services/climate/set_temperature"&&c[1].temperature==21.5),"termostato + -> 21.5");
 // 4) serratura: solo conferma
 const before=calls().length;$("[data-hc][data-e='lock.porta'][data-a='unlock']").click();await sleep(1000);
 ok(calls().length==before,"Sblocca NON invia nulla senza conferma");
 ok($$("#hpend [data-ap]").length==1,"compare la conferma in attesa nel pannello");
 $("#hpend [data-ap]").click();await sleep(1200);
 ok(calls().some(c=>c[0]=="/api/services/lock/unlock"),"dopo Approva -> lock.unlock inviato");
 // 5) configura dispositivo
 $("[data-ed][data-e='light.camera']").click();await sleep(200);
 const card=$("[data-card='light.camera']");ok(!!card,"si apre il modulo di configurazione");
 card.querySelector("[data-f=name]").value="Lampada letto";card.querySelector("[data-f=room]").value="Camera";card.querySelector("[data-f=confirm]").checked=true;
 card.querySelector("[data-sv]").click();await sleep(1500);
 ok($$("#homebody .room").some(r=>r.textContent=="Camera"),"stanza 'Camera' creata");ok(d.body.textContent.includes("Lampada letto"),"nome personalizzato mostrato");
 ok(d.body.textContent.includes("conferma AI"),"etichetta 'conferma AI' mostrata");
 // 6) blocca per JARVIS
 $("[data-ed][data-e='switch.presa']").click();await sleep(200);
 const c2=$("[data-card='switch.presa']");c2.querySelector("[data-f=enabled]").checked=false;c2.querySelector("[data-sv]").click();await sleep(1500);
 ok($("[data-hc][data-e='switch.presa']").disabled,"dispositivo disabilitato: pulsante bloccato");
 // 7) scenario
 $("#hpick").click();await sleep(200);
 ok($$("[data-pk]").length>=3&&!$("[data-pk][data-e='lock.porta']"),"selezione scenario: caselle presenti, serratura esclusa");
 $("[data-pk][data-e='light.salotto']").click();$("[data-pk][data-e='light.camera']").click();
 ok($("#hscsave").textContent.includes("(2)"),"contatore scenario = 2");
 $("#hscname").value="Cinema";$("#hscsave").click();await sleep(1800);
 ok($$("#hscenes .card").some(c=>c.textContent.includes("Cinema")),"scenario 'Cinema' creato");
 const n0=calls().length;$("[data-run]").click();await sleep(1800);
 ok(calls().length==n0+2,"Esegui scenario -> esattamente 2 comandi, nessun doppione ("+(calls().length-n0)+")");
 ok($("#casa").classList.contains("on"),"dopo Esegui resta nella scheda Casa");
 // 8) energia e ricerca
 ok(d.body.textContent.includes("Lavatrice")&&!!$("#henergy .bar"),"energia: barra consumi mostrata");
 const q=$("#hq");q.value="tapparella";q.dispatchEvent(new w.Event("input"));await sleep(200);
 ok($$("#homebody .dev").length==1,"ricerca 'tapparella' -> 1 risultato");
 // 9) XSS
 ok(!d.body.innerHTML.includes("<script>alert"),"nessuna iniezione di script");
 ok(errs.length==0,"nessun errore JavaScript"+(errs.length?": "+errs[0]:""));
 console.log(fails?`\n${fails} CONTROLLI FALLITI`:"\nTUTTI I CONTROLLI UI SUPERATI");process.exit(fails?1:0)})().catch(e=>{console.log("ERRORE",e);process.exit(2)});
