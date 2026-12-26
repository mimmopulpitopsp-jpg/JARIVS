"use strict";
(()=>{
  const boot=document.querySelector(".boot"),details=$("wakeSetup");
  const key=$("relayToken"),hint=$("relayState");
  let waiting=false,check=0;
  const clear=()=>{key.hidden=true;key.value=""};
  $("drawer").addEventListener("close",clear);
  addEventListener("sessionlost",()=>{clear();check++;waiting=false;boot.disabled=false});
  details.ontoggle=async()=>{
    if(!details.open)return clear();
    try{
      const {relay,configured}=await api("wake-status");
      hint.textContent=relay?"Dispositivo di casa online.":configured?"Dispositivo di casa offline.":"Accensione da fuori casa da configurare.";
    }catch(e){hint.textContent=e.message}
  };
  async function configure(enable){
    if(!confirm(enable?"Generare un codice di abbinamento? Al completamento sostituirà il dispositivo precedente.":"Revocare l’accensione da fuori casa?"))return;
    clear();
    $("newRelay").disabled=$("forgetRelay").disabled=true;
    try{
      const result=await api("wake-config",{enable});
      if(!$("drawer").open||!details.open)return;
      if(enable){key.hidden=false;key.value=result.code;key.select()}
      hint.textContent=enable?"Codice monouso valido 5 minuti. Inseriscilo in Termux, poi indica MAC e broadcast.":"Accensione revocata.";
    }catch(e){hint.textContent=e.message}
    finally{$("newRelay").disabled=$("forgetRelay").disabled=false}
  }
  $("newRelay").onclick=()=>configure(true);
  $("forgetRelay").onclick=()=>configure(false);
  boot.onclick=async e=>{
    e.preventDefault();
    if(waiting)return;
    const version=++check;
    waiting=boot.disabled=true;
    const report=text=>$("status").textContent=text;
    report("Verifico la disponibilità del PC…");
    try{
      const until=Date.now()+120000;
      let result=await api("wake-pc");
      while(version===check){
        if(result.connected){
          $("connection").classList.add("active");
          $("connection").title="Collega PC";
          return report("Jarvis è online. Premi Collega PC per entrare.");
        }
        if(result.state==="failed")return report("Segnale non inviato. Controlla la rete del dispositivo di casa.");
        if(result.state==="expired")return report("Nessuna conferma dal dispositivo di casa. Riprova.");
        if(Date.now()>until)return report("Jarvis non è ancora online. Verifica accensione, accesso Windows e avvio di Jarvis.");
        report(result.state==="sent"?"Segnale inviato. Attendo Jarvis…":"Richiesta inviata al dispositivo di casa…");
        await new Promise(resolve=>setTimeout(resolve,result.state==="sent"?3000:1000));
        if(version===check)result=await api("wake-status");
      }
    }catch(e){
      report(e.message);
      if(online && /casa|configura/i.test(e.message)){
        $("drawer").showModal();details.open=true;details.scrollIntoView();
      }
    }finally{if(version===check){waiting=boot.disabled=false}}
  };
})();
