// The PC opens one outbound TLS socket. Browser channels are scoped to a
// freshly paired Home session. Only the PC can deliver responses to them.
const encode=new TextEncoder(), decode=new TextDecoder();
const MAX_BODY=9*1024*1024;
const failure=(status,error)=>Response.json({error},{status,headers:{"Cache-Control":"no-store"}});
const offline=()=>failure(503,"Apri o riavvia Jarvis sul PC, poi riprova.");
function packet(header,bytes){
  const prefix=encode.encode(header), result=new Uint8Array(prefix.length+bytes.byteLength);
  result.set(prefix);
  result.set(new Uint8Array(bytes),prefix.length);
  return result;
}
function close(ws,code=4001){
  try{ws.close(code)}catch{}
}

export class HomeBridge {
  constructor(state){
    this.state=state;
    this.pending=new Map();
  }
  get host(){
    return this.state.getWebSockets?.("pc").find(ws=>{
      const seen=ws.deserializeAttachment?.()?.heartbeat;
      return ws.readyState===1 && (!seen || Date.now()-seen<35000);
    });
  }
  drop(slot){
    for(const ws of this.state.getWebSockets?.("client")||[]){
      const meta=ws.deserializeAttachment();
      if(!slot || meta.slot===slot){
        if(this.host)this.host.send(JSON.stringify({id:meta.id,close:true}));
        close(ws);
      }
    }
    for(const entry of this.pending.values())if(!slot||entry.slot===slot)entry.finish(offline());
  }
  attach(meta,tag,protocol){
    const [client,server]=Object.values(new WebSocketPair());
    this.state.acceptWebSocket(server,[tag,meta.id]);
    server.serializeAttachment(meta);
    const headers=protocol?{"Sec-WebSocket-Protocol":protocol}:{};
    return new Response(null,{status:101,webSocket:client,headers});
  }
  connect(){
    if(this.host)return failure(409,"PC già collegato");
    for(const ws of this.state.getWebSockets("pc"))close(ws);
    this.drop();
    return this.attach({id:"host"},"pc");
  }
  async request(req,slot,expires){
    const url=new URL(req.url),path=url.pathname.slice("/api/bridge".length);
    const host=this.host;
    if(!host)return offline();
    const id=crypto.randomUUID();
    if(req.headers.get("Upgrade")?.toLowerCase()==="websocket"){
      const protocol=req.headers.get("Sec-WebSocket-Protocol")||"";
      if(!/^jarvis\.[\w-]{43}$/.test(protocol)||!["/ws","/ws/remote-screen","/ws/phone-audio"].includes(path))
        return failure(403,"Canale sconosciuto");
      if(this.state.getWebSockets("client").length>=16)return failure(429,"Troppi collegamenti");
      const response=this.attach({id,slot,expires},"client",protocol);
      host.send(JSON.stringify({id,path,method:"WS",token:protocol.slice(7)}));
      return response;
    }
    if(this.pending.size>=24)return failure(429,"Attendi e riprova.");
    const token=req.headers.get("Authorization")?.match(/^Bearer ([\w-]{43})$/)?.[1]||"";
    if(path!=="/dashboard-login"&&!token)return failure(403,"Accesso PC mancante.");
    const contentType=req.headers.get("Content-Type")||"application/json";
    const limit=["/api/upload","/api/shelf/put"].includes(path)?MAX_BODY:65536;
    if(+req.headers.get("Content-Length")>limit)return failure(413,"File troppo grande.");
    const bytes=await req.arrayBuffer();
    if(bytes.byteLength>limit)return failure(413,"File troppo grande.");
    const header=JSON.stringify({id,path,method:req.method,contentType,token});
    return new Promise(resolve=>{
      const finish=response=>{
        clearTimeout(timer);
        this.pending.delete(id);
        resolve(response);
      };
      const timer=setTimeout(()=>finish(offline()),18000);
      this.pending.set(id,{finish,slot});
      try{host.send(bytes.byteLength?packet(header+"\n",bytes):header)}
      catch{finish(offline())}
    });
  }
  message(ws,data){
    const meta=ws.deserializeAttachment();
    if(meta.id==="host"){
      if(ws!==this.host)return close(ws);
      const binary=typeof data!=="string";
      const m=binary?{id:decode.decode(data.slice(0,36))}:JSON.parse(data);
      if(m.id==="heartbeat"){
        ws.serializeAttachment({...meta,heartbeat:Date.now()});
        return;
      }
      const entry=this.pending.get(m.id);
      if(entry){
        entry.finish(new Response(binary?data.slice(36):m.body||"{}",{
          status:m.status||200,headers:{"Content-Type":binary?"application/octet-stream":"application/json",
            "X-Content-Type-Options":"nosniff","Cache-Control":"no-store"}
        }));
        return;
      }
      const target=this.state.getWebSockets(m.id)[0];
      if(!target||target.readyState!==1)return;
      if(target.deserializeAttachment().expires<=Date.now())return close(target);
      if(m.close)return close(target,m.close);
      target.send(binary?data.slice(36):m.text);
    }else{
      const pc=this.host;
      if(!pc||meta.expires<=Date.now()||ws.readyState!==1)return close(ws);
      if((data.byteLength??data.length)>65536)return close(ws,1009);
      pc.send(typeof data==="string"?JSON.stringify({id:meta.id,text:data}):packet(meta.id,data));
    }
  }
  closed(ws){
    const {id}=ws.deserializeAttachment();
    if(id==="host"){
      if(!this.host||this.host===ws)this.drop();
    }else this.host?.send(JSON.stringify({id,close:true}));
    close(ws,1000);
  }
}
