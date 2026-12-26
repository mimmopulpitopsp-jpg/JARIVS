"use strict";
// This script is shared by Home and the explicitly connected PC dashboard.
(()=>{
  const pc=typeof homePC!=="undefined", both=pc&&homePC;
  const panel=document.createElement("dialog");
  panel.id="shelf";
  panel.innerHTML='<header><h2>File cloud</h2><button id="shelfClose">Chiudi</button></header>'+
    '<nav id="shelfTabs"><button id="localFiles">Notch</button><button id="cloudFiles">Cloud</button></nav>'+
    '<p id="shelfHint"></p><input id="shelfPicker" type="file" multiple hidden>'+
    '<div class="shelfActions"><button class="primary" id="shelfPick">Carica file</button><button id="shelfRefresh">Aggiorna</button></div>'+
    '<details><summary>Incolla testo</summary><textarea maxlength="32000" aria-label="Testo da conservare" rows="3"></textarea><button id="saveText">Salva testo</button></details>'+
    '<p id="shelfStatus" role="status"></p><section id="shelfPreview"></section><div id="shelfItems"></div>';
  document.body.append(panel);
  const el=id=>panel.querySelector("#"+id),list=el("shelfItems"),preview=el("shelfPreview"),picker=el("shelfPicker");
  const hint=text=>el("shelfStatus").textContent=text;
  let local=pc,busy=false,objectURL;
  el("shelfTabs").hidden=!both;
  const size=n=>n<1024?n+" B":n<1048576?Math.ceil(n/1024)+" KB":(n/1048576).toFixed(1)+" MB";
  function clear(){
    if(objectURL)URL.revokeObjectURL(objectURL);
    objectURL=null;
    preview.replaceChildren();
  }
  async function request(op,data={},onPC=local){
    const headers={}, multipart=op==="put";
    if(onPC){
      if(!pc||!token)throw Error("Sessione PC scaduta.");
      headers.Authorization="Bearer "+token;
    }
    let body;
    if(multipart){
      if(data.size>8388608)throw Error("Limite di 8 MB per file.");
      body=new FormData();
      body.append("file",data);
    }else{
      headers["Content-Type"]="application/json";
      body=JSON.stringify(data);
    }
    const response=await fetch((onPC?bridge:"")+"/api/shelf/"+op,{
      method:"POST",headers,body,signal:AbortSignal.timeout(30000)});
    if(!response.ok){
      const error=(await response.json().catch(()=>({}))).error;
      throw Error(error||({401:"Configura il dispositivo in Altro.",403:"Accesso non disponibile.",413:"Limite di 8 MB per file.",423:"PC bloccato."})[response.status]||"Operazione non riuscita.");
    }
    return op==="read"?response.blob():response.json();
  }
  async function run(action){
    if(busy)return;
    busy=true;
    el("shelfPick").disabled=picker.disabled=true;
    panel.setAttribute("aria-busy","true");
    hint("Attendi…");
    try{await action()}catch(e){hint(e instanceof TypeError?"Controlla la connessione e riprova.":e.message)}
    finally{busy=false;el("shelfPick").disabled=picker.disabled=false;panel.removeAttribute("aria-busy");picker.value=""}
  }
  function button(parent,text,action){
    const b=document.createElement("button");
    b.textContent=text;
    b.onclick=()=>run(action);
    parent.append(b);
  }
  async function show(item){
    clear();
    const blob=await request("read",{id:item.id});
    if(!panel.open)return;
    const type=({png:"png",jpg:"jpeg",jpeg:"jpeg",gif:"gif",webp:"webp"})[item.name.split(".").pop().toLowerCase()];
    const title=document.createElement("b");
    title.textContent=item.name;
    preview.append(title);
    if(type && typeof type==="string"){
      const img=document.createElement("img");
      img.alt=item.name;img.src=objectURL=URL.createObjectURL(blob.slice(0,blob.size,"image/"+type));
      preview.append(img);
    }else if(/\.(txt|csv|json|md|log|html|xml)$/i.test(item.name)){
      const text=document.createElement("pre");
      text.textContent=await blob.slice(0,64000).text();
      if(blob.size>64000)text.append("\n… anteprima parziale");
      preview.append(text);
      button(preview,"Copia testo",async()=>{
        await navigator.clipboard.writeText(await blob.text());hint("Copiato.");
      });
    }
    button(preview,"Scarica",async()=>{
      const link=document.createElement("a");
      link.download=item.name;link.href=URL.createObjectURL(blob);
      link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);hint("");
    });
    button(preview,"Chiudi anteprima",()=>{clear();hint("")});
    preview.scrollIntoView({block:"nearest"});hint("");
  }
  async function refresh(){
    clear();list.replaceChildren();
    panel.querySelector("h2").textContent=local?"File del notch":"File cloud";
    el("localFiles").setAttribute("aria-pressed",local);
    el("cloudFiles").setAttribute("aria-pressed",!local);
    el("shelfHint").textContent=(local?"Copie sul PC, condivise con il notch.":pc?"Disponibili anche a PC spento.":"I file restano qui. Scegli «Allega in chat» e invia il messaggio per far analizzare il file a Gemini.")+" Max 8 MB per file.";
    const {items}=await request("list");
    if(!panel.open)return;
    for(const item of items){
      const row=document.createElement("article"),caption=document.createElement("small");
      button(row,item.name,()=>show(item));
      caption.textContent=size(item.size)+" · "+new Date(item.created).toLocaleString("it-IT",{dateStyle:"short",timeStyle:"short"});
      row.append(caption);
      if(!pc && /\.(pdf|png|jpe?g|webp|txt|md|csv|json|log|html|xml|py|js)$/i.test(item.name)){
        button(row,"Allega in chat",()=>{
          panel.close();
          dispatchEvent(new CustomEvent("cloudfile",{detail:item}));
        });
      }
      if(both)button(row,local?"Al cloud":"Al notch",async()=>{
        const file=new File([await request("read",{id:item.id})],item.name);
        await request("put",file,!local);hint(local?"Copiato nel cloud.":"Copiato nel notch.");
      });
      button(row,"Elimina",async()=>{
        if(confirm("Eliminare questa copia di "+item.name+"?"))await request("delete",{id:item.id});
        await refresh();
      });
      list.append(row);
    }
    hint(items.length?items.length+" file · "+size(items.reduce((a,f)=>a+f.size,0))+" usati":"Nessun file salvato.");
  }
  async function upload(files){
    let error;
    for(const file of files){
      hint("Caricamento di "+file.name+"…");
      try{await request("put",file)}catch(e){error=e;break}
    }
    await refresh();
    if(error)throw error;
  }
  const open=()=>{
    if(busy)return;
    $("drawer").close();
    local=pc;
    panel.showModal();
    run(refresh);
  };
  if(!pc)$("clip").onclick=open;
  const entry=document.createElement("button");
  entry.textContent=pc?"File del notch":"File cloud";
  entry.id="shelfOpen";entry.onclick=open;
  $("allTools").prepend(entry);
  el("shelfPick").onclick=()=>{if(!busy)picker.click()};
  picker.onchange=()=>run(()=>upload(Array.from(picker.files)));
  panel.ondragover=e=>e.preventDefault();
  panel.ondrop=e=>{e.preventDefault();const files=Array.from(e.dataTransfer.files);if(files.length)run(()=>upload(files))};
  el("saveText").onclick=()=>run(async()=>{
    const field=panel.querySelector("textarea");
    if(!field.value.trim())throw Error("Incolla o scrivi del testo.");
    await upload([new File([field.value],"Appunti-"+Date.now()+".txt")]);
    field.value="";
  });
  el("shelfRefresh").onclick=()=>run(refresh);
  el("localFiles").onclick=()=>run(()=>{local=pc;return refresh()});
  el("cloudFiles").onclick=()=>run(()=>{local=false;return refresh()});
  el("shelfClose").onclick=()=>panel.close();
  panel.onclose=()=>{clear();list.replaceChildren();panel.querySelector("textarea").value=""};
  addEventListener("sessionlost",()=>panel.close());
})();
