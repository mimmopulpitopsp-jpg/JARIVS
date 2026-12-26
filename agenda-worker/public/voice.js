"use strict";
// Live uses a single-use token. No desktop credentials or persistent audio.
(()=>{
  const state=text=>$("voiceState").textContent=text;
  let live=null, generation=0, busy=false, writes=Promise.resolve();
  let attachment=null;
  function attach(item){
    attachment=item;
    $("attachment").hidden=!item;
    $("attachment").textContent=item?"📎 "+item.name+"   ×":"";
    $("message").required=!item;
    $("message").placeholder=item?"Analizza questo file…":"Chiedi a Jarvis…";
    controls();
  }
  addEventListener("cloudfile",e=>{
    if(!online||live||busy)return;
    attach(e.detail);$("message").focus();
  });
  $("attachment").onclick=()=>attach(null);
  function remember(s){
    const question=s.lines.user?.textContent?.trim(),answer=s.lines.model?.textContent?.trim();
    s.lines={};
    if(question && answer){
      writes=writes.then(()=>api("memory",{question:question.slice(0,800),answer:answer.slice(0,800),epoch:s.epoch}))
        .catch(()=>state("Scambio vocale non salvato. Controlla la rete."));
    }
  }
  addEventListener("sessionready",async()=>{
    const current=generation;
    try{
      const m=await api("memory");
      if(generation!==current || busy || live)return;
      $("profile").value=m.profile;
      $("log").replaceChildren();
      for(const row of m.turns)line(row.role,row.text);
    }catch{state("Memoria non disponibile")}
  });
  let pausedPC=false;
  function showPC(pc={}){
    pausedPC=!!pc.paused;
    $("pcFacts").textContent=pausedPC?"Memoria del PC disattivata":pc.count?pc.count+" ricordi del PC":"In attesa della memoria del PC";
    $("pcSync").textContent=pc.synced?"Sincronizzati "+new Date(pc.synced).toLocaleString("it-IT"):"I ricordi originali restano sul PC.";
    $("pausePC").textContent=pausedPC?"Riattiva copia":"Disattiva ed elimina copia";
    $("pausePC").disabled=false;
  }
  $("pausePC").onclick=async()=>{
    if(!pausedPC&&!confirm("Eliminare la copia cloud dei ricordi del PC e fermare la sincronizzazione?"))return;
    stop();
    $("pausePC").disabled=true;
    try{showPC((await api("memory",{pausePC:!pausedPC})).pc)}
    catch{$("memoryState").textContent="Modifica non confermata."}
    finally{$("pausePC").disabled=false}
  };
  $("memOpen").onclick=$("recall").onclick=async()=>{
    $("drawer").close();
    $("memory").showModal();
    $("memoryState").textContent="";
    $("saveProfile").disabled=true;
    try{
      const m=await api("memory");
      $("profile").value=m.profile;
      showPC(m.pc);
      $("saveProfile").disabled=false;
    }catch{$("memoryState").textContent="Memoria non raggiungibile"}
  };
  $("saveProfile").onclick=async()=>{
    try{
      await api("memory",{profile:$("profile").value});
      $("memoryState").textContent="Salvato. La voce lo userà dalla prossima conversazione.";
    }catch{$("memoryState").textContent="Salvataggio non riuscito"}
  };
  $("forget").onclick=async()=>{
    if(!confirm("Eliminare cronologia e preferenze di memoria su tutti i dispositivi?"))return;
    stop();
    generation++;
    try{
      await writes;
      await api("memory",{clear:true});
      $("profile").value="";
      $("log").replaceChildren();
      $("memoryState").textContent="Memoria cancellata.";
    }catch{$("memoryState").textContent="Cancellazione non confermata"}
  };
  function line(role,text){
    const node=document.createElement("p"),log=$("log");
    node.className=role;
    node.textContent=text;
    log.append(node);
    if(log.children.length>24)log.firstElementChild.remove();
    log.scrollTop=log.scrollHeight;
    return node;
  }
  function controls(){
    $("listen").setAttribute("aria-pressed",!!live);
    $("orb").setAttribute("aria-pressed",!!live);
    $("listen").classList.toggle("live",!!live);
    dispatchEvent(new CustomEvent("voicechange",{detail:live}));
    $("listenLabel").textContent=live?"Termina conversazione":"Parla con Jarvis";
    $("listen").disabled=busy||!!attachment||!online;
    $("clip").disabled=$("attachment").disabled=$("message").disabled=$("send").disabled=busy || !!live || !online;
  }
  $("chat").onsubmit=async e=>{
    e.preventDefault();
    const text=$("message").value.trim()||(attachment?"Analizza questo file e riassumi i punti principali.":"");
    if(!text || busy || live)return;
    busy=true;
    controls();
    $("message").value="";
    line("user",attachment?"📎 "+attachment.name+"\n"+text:text);
    state("Sto pensando…");
    const current=generation;
    try{
      await writes;
      const request=!attachment&&agendaRequest(text);
      const {reply,limited}=request?{reply:await saveCloudAlert(request)}:await api("chat",{text,fileId:attachment?.id});
      if(current!==generation)return;
      if(!limited)attach(null);
      line("model",reply);
      state("Pronto");
    }catch(err){
      state(err.message || "Connessione non disponibile.");
      if(current===generation)$("message").value=text;
    }finally{busy=false;controls()}
  };
  function silence(s){
    for(const src of s.playing)src.stop();
    s.playing.clear();
    s.next=0;
  }
  function stop(message="Microfono spento"){
    const s=live;
    if(!s)return;
    if(online)remember(s);
    live=null;
    clearTimeout(s.timer);
    s.mic?.disconnect();
    s.stream?.getTracks().forEach(track=>track.stop());
    s.ws?.close();
    silence(s);
    s.ctx?.close().catch(()=>{});
    controls();
    state(message);
  }
  function play(s,data){
    const pcm=new Int16Array(Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer);
    if(!pcm.length)return;
    const buf=s.ctx.createBuffer(1,pcm.length,24000),out=buf.getChannelData(0);
    for(let i=0;i<out.length;i++)out[i]=pcm[i]/32768;
    const src=s.ctx.createBufferSource();
    src.buffer=buf;
    src.connect(s.eq);
    const at=s.next>s.ctx.currentTime+.002?s.next:s.ctx.currentTime+.055;
    s.next=at+buf.duration;
    s.playing.add(src);
    src.onended=()=>{
      s.playing.delete(src);
      if(live===s && !s.playing.size)state("In ascolto");
    };
    src.start(at);
    state("Jarvis sta parlando");
  }
  async function handleCalls(s,calls){
    const functionResponses=[];
    for(const {name,id,args} of calls){
      if(s!==live||s.cancelled.has(id))continue;
      if(!s.calls.has(id)){
        s.calls.set(id,(async()=>{
          try{
            if(name!=="save_alert"||!args)throw Error();
            const {kind,text,delaySeconds,localTime}=args;
            if(!!delaySeconds===!!localTime)throw Error();
            const due=localTime?localAgendaTime(localTime):
              Number.isSafeInteger(delaySeconds)&&delaySeconds>0?Date.now()+1000*delaySeconds:NaN;
            const result=await saveCloudAlert({kind,text,due});
            if(s===live)line("sys",result);
            return {result};
          }catch{return {error:"Salvataggio non confermato. Controlla l’agenda prima di riprovare."}}
        })());
      }
      const response=await s.calls.get(id);
      if(!s.cancelled.has(id))functionResponses.push({name,id,response});
    }
    if(s===live&&s.ws.readyState===1&&functionResponses.length)
      s.ws.send(JSON.stringify({toolResponse:{functionResponses}}));
  }
  function receive(s,msg){
    if(msg.error)return stop("Voce non disponibile. Riprova.");
    if(msg.toolCall?.functionCalls)handleCalls(s,msg.toolCall.functionCalls);
    for(const id of msg.toolCallCancellation?.ids||[])s.cancelled.add(id);
    if(msg.setupComplete){
      clearTimeout(s.timer);
      s.timer=setTimeout(()=>stop("Sessione terminata. Tocca per riprendere."),10*60000);
      s.ready=true;
      s.source.connect(s.mic);
      state("In ascolto");
    }
    const c=msg.serverContent;
    if(!c)return;
    if(c.interrupted){
      silence(s);
      s.lines={};
      state("In ascolto");
    }
    if(c.inputTranscription?.text){
      const command=(s.lines.user?.textContent||"")+c.inputTranscription.text;
      s.quiet=/^\s*(?:jarvis[, ]+)?(?:stop(?:[ ,]+stop)?|fermati|basta)[.!?,]*\s*$/i.test(command);
      if(s.quiet){silence(s);state("In ascolto")}
    }
    for(const [role,transcript] of [["user",c.inputTranscription],["model",c.outputTranscription]]){
      if(!transcript?.text)continue;
      const node=s.lines[role]??=line(role,"");
      node.textContent+=transcript.text;
      $("log").scrollTop=$("log").scrollHeight;
    }
    for(const part of c.modelTurn?.parts||[]){
      if(!s.quiet&&part.inlineData?.mimeType?.startsWith("audio/pcm"))play(s,part.inlineData.data);
    }
    if(c.turnComplete){remember(s);s.quiet=false}
  }
  async function start(){
    if(!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode)
      return state("Microfono non disponibile. Apri in Safari o Chrome via HTTPS.");
    const s=live={playing:new Set(),next:0,lines:{},calls:new Map(),cancelled:new Set()};
    controls();
    state("Preparazione microfono…");
    try{
      const ctx=s.ctx=new AudioContext({latencyHint:"interactive"});
      await ctx.resume();
      if(live!==s)return;
      const stream=await navigator.mediaDevices.getUserMedia({audio:{
        channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true
      }});
      if(live!==s){stream.getTracks().forEach(t=>t.stop());return}
      s.stream=stream;
      stream.getAudioTracks()[0].onended=()=>{if(live===s)stop("Microfono scollegato")};
      state("Connessione alla voce…");
      s.timer=setTimeout(()=>stop("Connessione scaduta. Riprova."),18000);
      await writes;
      const [{token,model,epoch}]=await Promise.all([api("live",{voice:localStorage.jarvisVoice,zone:Intl.DateTimeFormat().resolvedOptions().timeZone}),ctx.audioWorklet.addModule("/mic.js")]);
      if(live!==s)return;
      s.epoch=epoch;
      s.level=0;
      s.meter=ctx.createAnalyser();
      s.input=ctx.createAnalyser();
      s.meter.fftSize=s.input.fftSize=256;
      s.buffer=new Float32Array(256);
      s.eq=ctx.createBiquadFilter();
      s.eq.type="peaking";
      s.eq.frequency.value=2850;
      s.eq.gain.value=3.2;
      s.eq.connect(s.meter).connect(ctx.destination);
      for(const [ms,amount] of [[6,-.115],[12,.075]]){
        const delay=ctx.createDelay(),gain=ctx.createGain();
        delay.delayTime.value=ms/1000;
        gain.gain.value=amount;
        s.eq.connect(delay).connect(gain).connect(s.meter);
      }
      s.source=ctx.createMediaStreamSource(stream);
      s.source.connect(s.input);
      s.mic=new AudioWorkletNode(ctx,"jarvis-mic",{numberOfOutputs:0,channelCount:1,channelCountMode:"explicit"});
      const ws=s.ws=new WebSocket("wss://generativelanguage.googleapis.com/ws/"+
        "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained?access_token="+encodeURIComponent(token));
      ws.binaryType="arraybuffer";
      ws.onopen=()=>{if(live===s)ws.send(JSON.stringify({setup:{model}}))};
      ws.onmessage=e=>{
        if(live!==s)return;
        try{receive(s,JSON.parse(typeof e.data==="string"?e.data:new TextDecoder().decode(e.data)))}
        catch{stop("Errore nella risposta audio. Riprova.")}
      };
      ws.onclose=ws.onerror=()=>{if(live===s)stop("Connessione vocale chiusa. Tocca per riprendere.")};
      s.mic.onprocessorerror=()=>{if(live===s)stop("Errore del microfono.")};
      s.mic.port.onmessage=e=>{
        if(live!==s || !s.ready || ws.readyState!==1 || ws.bufferedAmount>24000)return;
        const data=btoa(String.fromCharCode(...new Uint8Array(e.data)));
        ws.send(JSON.stringify({realtimeInput:{audio:{mimeType:"audio/pcm;rate=16000",data}}}));
      };
    }catch(err){
      if(live===s)stop(err.name==="NotAllowedError"?"Consenti il microfono nelle impostazioni del sito.":
        err.name==="NotFoundError"?"Nessun microfono disponibile.":err.message || "Voce non disponibile.");
    }
  }
  $("listen").onclick=()=>live?stop():start();
  $("stop").onclick=()=>stop();
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stop()});
  addEventListener("pagehide",()=>stop());
  addEventListener("offline",()=>stop("Connessione assente"));
  addEventListener("sessionlost",()=>{
    stop();
    attach(null);
    generation++;
    $("profile").value="";
    $("log").replaceChildren();
    $("message").value="";
  });
})();
