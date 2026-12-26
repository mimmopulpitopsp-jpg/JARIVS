// A dedicated LAN helper can only receive wake requests and acknowledge them.
// Only a single-use setup invite may carry the PC's MAC and LAN broadcast.
const hash=async token=>Array.from(new Uint8Array(await crypto.subtle.digest(
  "SHA-256",new TextEncoder().encode(token))),b=>b.toString(16).padStart(2,"0")).join("");
const uid=()=>crypto.randomUUID();
const TAG="wake-relay";

export class Wake {
  constructor(bridge){this.bridge=bridge;this.db=bridge.state.storage}
  get relay(){
    return this.bridge.state.getWebSockets?.(TAG).find(ws=>ws.readyState===1);
  }
  async attach(req,denied){
    const token=req.headers.get("Authorization")?.match(/^Bearer ([0-9a-f]{64})$/)?.[1];
    if(!token || await hash(token)!==await this.db.get("wakeKey"))return denied();
    this.relay?.close(4002);
    return this.bridge.attach({id:uid(),role:TAG},TAG);
  }
  async message(ws,raw){
    if(ws!==this.relay||typeof raw!=="string"||raw.length>200)return;
    let m;
    try{m=JSON.parse(raw)}catch{return}
    if(!m || typeof m.sent!=="boolean")return;
    await this.db.transaction(async tx=>{
      const last=await tx.get("wakeJob");
      if(last?.state==="queued" && last.id===m.id && last.expires>Date.now())
        await tx.put("wakeJob",{...last,state:m.sent?"sent":"failed"});
    });
  }
  async configure(enable,json,profile){
    if(!enable){
      await this.db.delete(["wakeJob","wakeKey","wakeInvite"]);
      this.relay?.close(4003);
      return json({ok:true});
    }
    // The setup code can be used once. An existing relay keeps working
    // until the new device actually completes pairing.
    const code=uid().replaceAll("-","").slice(0,12);
    const invite={digest:await hash(code),expires:Date.now()+300000,attempts:0};
    if(profile && /^[0-9A-F]{2}(:[0-9A-F]{2}){5}$/.test(profile.mac) &&
       /^\d{1,3}(\.\d{1,3}){3}$/.test(profile.broadcast))
      invite.profile={mac:profile.mac,broadcast:profile.broadcast};
    await this.db.put("wakeInvite",invite);
    return json({ok:true,code});
  }
  async claim(code,json,denied){
    if(typeof code!=="string"||!/^[a-f0-9]{12}$/.test(code))return denied();
    const digest=await hash(code),token=(uid()+uid()).replaceAll("-","");
    const key=await hash(token);
    const invite=await this.db.transaction(async tx=>{
      const current=await tx.get("wakeInvite");
      if(!current)return;
      if(current.expires<=Date.now()||current.attempts>=6){await tx.delete("wakeInvite");return}
      if(current.digest!==digest){
        await tx.put("wakeInvite",{...current,attempts:current.attempts+1});
        return;
      }
      await tx.delete(["wakeJob","wakeInvite"]);
      await tx.put("wakeKey",key);
      return current;
    });
    if(!invite)return denied();
    this.relay?.close(4003);
    return json({ok:true,token,profile:invite.profile});
  }
  async request(start,json){
    const host=!!this.bridge.host, relay=this.relay;
    const status={connected:host,relay:!!relay,configured:!!await this.db.get("wakeKey")};
    if(!start||host){
      const job=await this.db.get("wakeJob");
      return json({...status,state:host?"online":job?.state==="queued"&&job.expires<=Date.now()?"expired":job?.state});
    }
    if(!relay)return json({error:status.configured?"Il dispositivo di casa è offline.":"Configura l’accensione da fuori casa in Altro."},409);
    const job=await this.db.transaction(async tx=>{
      const now=Date.now(), last=await tx.get("wakeJob");
      if(last?.expires>now)return;
      const job={id:uid(),state:"queued",expires:now+15000};
      await tx.put("wakeJob",job);
      return job;
    });
    if(!job)return json({error:"Accensione già richiesta. Attendi 15 secondi."},429);
    try{relay.send(JSON.stringify({wake:job.id,expires:job.expires}))}
    catch{return json({error:"Dispositivo di casa non raggiungibile."},503)}
    return json({...status,state:job.state});
  }
}
