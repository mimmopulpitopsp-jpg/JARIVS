import assert from "node:assert/strict";
import {createECDH, randomBytes, timingSafeEqual} from "node:crypto";
import {Agenda} from "./worker.js";
import {liveToken} from "../cloud/src/live.js";
import {providerKey,attachmentParts,chat} from "../cloud/src/worker.js";
import {runInNewContext} from "node:vm";
import {readFile} from "node:fs/promises";

const vapid=createECDH("prime256v1"), client=createECDH("prime256v1");
const env={VAPID_PUBLIC:vapid.generateKeys("base64url"), VAPID_PRIVATE:vapid.getPrivateKey("base64url")};
const phone={endpoint:"https://web.push.apple.com/example",keys:{
  auth:randomBytes(16).toString("base64url"),p256dh:client.generateKeys("base64url")
}};
const data=new Map([["phone",phone],["e:1",{kind:"timer",text:"Prova",next:1,due:Date.now(),origin:"https://example.org",id:"1"}]]);
let nextAlarm;
const db={
  get:key=>data.get(key), put:(key,val)=>data.set(key,val), delete:key=>Array.isArray(key)?key.forEach(k=>data.delete(k)):data.delete(key),
  list:({prefix})=>new Map([...data].filter(([key])=>key.startsWith(prefix))),
  transaction:fn=>fn(db), deleteAlarm:()=>{nextAlarm=null}, setAlarm:time=>{nextAlarm=time}
};
const sockets=[];
const relays=[];
const service=new Agenda({storage:db,getWebSockets:tag=>tag==="pc"?sockets:tag==="wake-relay"?relays:[]},env);
let calls=0;
globalThis.fetch=async (url,req)=>{
  assert.equal(url,phone.endpoint);
  assert.equal(req.method.toUpperCase(),"POST");
  assert.equal(req.headers["content-encoding"],"aes128gcm");
  assert.equal(req.headers.urgency,"high");
  assert.ok(req.body.byteLength>0);
  return new Response("",{status:++calls===1?503:201});
};
await service.alarm();
assert.equal(calls,1);
assert.equal(data.get("pushResult").state,"retry");
assert.equal(nextAlarm,data.get("e:1").next);
assert.ok(data.get("e:1").next>Date.now());
data.get("e:1").next=Date.now()-1;
await service.alarm();
assert.equal(calls,2);
assert.ok(!data.has("e:1"));
console.log("Web Push payload, retry, delivery acknowledgement OK (simulated push provider)");

crypto.subtle.timingSafeEqual ??= timingSafeEqual;
env.PC_TOKEN="test";
env.ASSISTANT={live:async()=>Response.json({token:"once"})};
function call(op,body={},headers={}){
  return service.fetch(new Request("https://example.org/api/"+op,{
    method:"POST",body:JSON.stringify(body),headers
  }));
}
const pc={Authorization:"Bearer test"};
assert.equal((await call("live")).status,401);
assert.equal((await call("desktop-invite",{},pc)).status,404);
assert.deepEqual(await (await call("list")).json(),{guest:true,items:[]});
assert.equal((await call("pc-link",{pair:true})).status,403);
assert.equal((await call("launch")).status,401);
const expired=await (await call("launch",{},pc)).json();
data.get("launch").expires=Date.now()-1;
assert.equal((await call("desktop-start",expired)).status,401);
const grantPC=await (await call("launch",{},pc)).json();
const login=await call("desktop-start",grantPC);
const user={Cookie:login.headers.get("Set-Cookie").split(";")[0]};
assert.equal((await call("desktop-start",grantPC)).status,401);
data.set("account",{expires:Date.now()+100000,token:"abcd"});
const previous={Cookie:"__Host-agenda=abcd"};
assert.equal((await call("memory",{},previous)).status,200);
assert.equal(data.get("account").home,true);
assert.equal((await call("restore-phone",{sub:{endpoint:phone.endpoint}})).status,401);
const wrong={...phone,keys:{...phone.keys,auth:"wrong"}};
assert.equal((await call("restore-phone",{sub:wrong})).status,401);
const restoredPhone=await call("restore-phone",{sub:phone});
const mobile={Cookie:restoredPhone.headers.get("Set-Cookie").split(";")[0]};
const receipt=data.get("pushResult").receipt;
const sent=(await (await call("list",{},pc)).json()).delivery;
assert.equal(sent.state,"accepted");
assert.equal(sent.receipt,undefined);
assert.equal((await call("push-shown",{receipt:crypto.randomUUID()})).status,401);
const handlers={};
let displayed,confirmed;
runInNewContext(await readFile(new URL("public/sw.js",import.meta.url),"utf8"),{
  self:{addEventListener:(name,fn)=>handlers[name]=fn,
    registration:{showNotification:async title=>{displayed=title}}},
  fetch:async(path,options)=>{
    assert.equal(path,"/api/push-shown");
    assert.equal(displayed,"Promemoria");
    confirmed=await call("push-shown",JSON.parse(options.body));
    return confirmed;
  }
});
let task;
handlers.push({data:{json:()=>({title:"Promemoria",receipt})},waitUntil:p=>{task=p}});
await task;
assert.equal(confirmed.status,200);
assert.equal(data.get("pushResult").state,"shown");
assert.equal((await call("push-shown",{receipt})).status,401);
const originalFetch=globalThis.fetch;
globalThis.fetch=async()=>new Response("",{status:410});
data.set("e:renew",{kind:"reminder",text:"Prova",next:1,due:Date.now(),origin:"https://example.org",id:"renew"});
await service.alarm();
assert.equal(data.has("phone"),false);
assert.equal(data.get("pushResult").state,"expired");
assert.equal((await call("subscribe",{sub:phone},mobile)).status,410);
globalThis.fetch=originalFetch;
assert.equal((await call("subscribe",{sub:phone},mobile)).status,200);
assert.ok(nextAlarm<=Date.now());
await service.alarm();
assert.equal(data.has("e:renew"),false);
assert.equal(nextAlarm,null);
console.log("Phone receipt, rejected replay, expired subscription and immediate recovery OK");
assert.equal((await call("wake-pc")).status,401);
assert.equal((await call("wake-config",{enable:true},mobile)).status,401);
assert.equal((await call("wake-pc",{},mobile)).status,409);
const profile={mac:"02:00:00:00:00:02",broadcast:"192.168.10.255"};
const invite=await (await call("wake-config",{enable:true,profile},pc)).json();
assert.equal((await call("wake-claim",{code:"123abc999abc"})).status,401);
const auth=await (await call("wake-claim",invite)).json();
assert.deepEqual(auth.profile,profile);
assert.equal(auth.token.length,64);
assert.equal(data.has("wakeInvite"),false);
assert.equal((await call("wake-claim",invite)).status,401);
assert.equal((await call("pc-link",{},{Authorization:"Bearer "+auth.token})).status,403);
assert.equal((await call("memory",{},{Authorization:"Bearer "+auth.token})).status,401);
const jobs=[];
relays.push({readyState:1,send:raw=>jobs.push(JSON.parse(raw)),close(){this.readyState=3},
  deserializeAttachment:()=>({role:"wake-relay"})});
assert.equal((await (await call("wake-status",{},pc)).json()).relay,true);
assert.equal((await call("wake-pc",{},pc)).status,401);
assert.equal((await (await call("wake-pc",{mac:"ignored"},mobile)).json()).state,"queued");
assert.equal((await call("wake-pc",{},mobile)).status,429);
assert.deepEqual(Object.keys(jobs[0]).sort(),["expires","wake"]);
await service.webSocketMessage(relays[0],JSON.stringify({id:"unrelated",sent:true}));
assert.equal((await (await call("wake-status",{},mobile)).json()).state,"queued");
await service.webSocketMessage(relays[0],JSON.stringify({id:jobs[0].wake,sent:true}));
assert.equal((await (await call("wake-status",{},mobile)).json()).state,"sent");
await call("wake-config",{enable:false},user);
assert.equal(data.has("wakeKey"),false);
assert.equal(relays[0].readyState,3);
const timeout=await (await call("wake-config",{enable:true},user)).json();
data.get("wakeInvite").expires=Date.now()-1;
assert.equal((await call("wake-claim",timeout)).status,401);
console.log("Wake-only pairing, replay, revocation, reachability and acknowledgements OK");
assert.equal((await call("memory",{},previous)).status,401);
assert.equal((await call("memory",{},mobile)).status,200);
assert.equal((await call("pair-current",{},mobile)).status,401);
assert.equal((await call("subscribe",{},user)).status,404);
assert.deepEqual(data.get("phone"),phone);
assert.equal((await call("live",{},user)).status,200);
await call("presence",{},pc);
assert.equal((await (await call("list",{},user)).json()).connected,false);
assert.equal((await call("pc-link",{},user)).status,409);
sockets.push({readyState:1});
assert.equal((await (await call("list",{},user)).json()).connected,true);
const link=await (await call("pc-link",{},user)).json();
assert.ok(link.ticket && !link.lan);
assert.equal((await call("pc-redeem",link,user)).status,401);
assert.equal((await call("pc-redeem",link,pc)).status,200);
assert.equal((await call("pc-redeem",link,pc)).status,401);
const due=Date.now()+60000;
const saved=await call("save",{id:"alarm1",kind:"alarm",text:"Sveglia",due},pc);
assert.ok((await saved.json()).subscribed);
assert.deepEqual((await (await call("presence",{},pc)).json()).tags,["alarm1"]);
assert.equal((await (await call("list",{},user)).json()).items[0].source,"PC");
await call("delete",{id:"alarm1"},pc);
assert.equal(data.has("e:alarm1"),false);
console.log("Dashboard sessions, desktop presence and PC alarms OK");

assert.equal((await call("shelf/list")).status,401);
assert.equal((await call("shelf/list",{},pc)).status,401);
const form=new FormData();
const payload=new Uint8Array(217000).map((_,i)=>i%251);
form.set("file",new Blob([payload]),"prova.bin");
const uploaded=await service.fetch(new Request("https://example.org/api/shelf/put",{
  method:"POST",body:form,headers:{...mobile,"Content-Length":String(payload.length+256)}}));
assert.equal(uploaded.status,200);
const file=await uploaded.json();
assert.equal((await (await call("shelf/list",{},user)).json()).items[0].name,"prova.bin");
assert.deepEqual(new Uint8Array(await (await call("shelf/read",file,user)).arrayBuffer()),payload);
env.ASSISTANT.reply=async(text,history,context,attachment)=>{
  assert.equal(attachment.name,file.name);
  assert.deepEqual(attachment.bytes,payload);
  return Response.json({reply:"Letto"});
};
assert.equal((await call("chat",{text:"leggi",fileId:file.id},pc)).status,401);
assert.equal((await call("chat",{text:"leggi",fileId:file.id},mobile)).status,200);
assert.equal((await service.memory()).turns[0].text,"📎 prova.bin\nleggi");
await call("memory",{clear:true},mobile);
assert.equal((await call("shelf/delete",file,mobile)).status,200);
assert.equal((await call("chat",{text:"leggi",fileId:file.id},mobile)).status,404);
assert.equal((await call("shelf/read",file,user)).status,404);
assert.equal([...data.keys()].some(k=>k.startsWith("part:")),false);
const look={enabled:true,scene:"vortice",motion:"calm",glow:26};
assert.equal((await call("appearance",look)).status,401);
assert.equal((await call("appearance",{...look,scene:"other"},user)).status,400);
assert.equal((await call("appearance",{...look,glow:101},user)).status,400);
const chosen=await (await call("appearance",look,mobile)).json();
assert.equal(chosen.glow,26);
assert.deepEqual((await (await call("presence",{},pc)).json()).appearance,chosen);
await call("presence",{appearance:{...chosen,scene:"plasma"}},pc);
await call("presence",{appearance:{...chosen,scene:"sfera"}},pc);
assert.equal((await (await call("list",{},mobile)).json()).appearance.scene,"plasma");
const late={kind:"timer",text:"Fine",due:Date.now()-4000,id:"late"};
assert.equal((await call("save",late,user)).status,400);
assert.equal((await call("save",late,pc)).status,200);
await service.alarm();
assert.equal((await (await call("save",late,pc)).json()).expired,true);
assert.equal(data.has("e:late"),false);
console.log("Authenticated multi-part file storage, appearance sync and offline alert recovery OK");

globalThis.fetch=async (url,req)=>{
  const body=JSON.parse(req.body);
  assert.equal(body.uses,1);
  assert.equal(body.bidiGenerateContentSetup.tools[0].functionDeclarations[0].name,"save_alert");
  assert.equal(body.bidiGenerateContentSetup.generationConfig.speechConfig.voiceConfig.prebuiltVoiceConfig.voiceName,"Charon");
  assert.ok(Date.parse(body.newSessionExpireTime)-Date.now()<=60000);
  assert.equal(req.headers["x-goog-api-key"],"secret");
  return Response.json({name:"ephemeral"});
};
const mock={GEMINI_API_KEY:"secret",GUARD:{idFromName:x=>x,get:()=>({fetch:()=>Response.json({ok:true})})}};
for(const key of ['"secret"', 'GEMINI_API_KEY=secret\r\n', '{"GEMINI_API_KEY":"secret"}'])
  assert.equal(providerKey({GEMINI_API_KEY:key}),"secret");
assert.equal(providerKey({GEMINI_API_KEY:"invalid:value"}),"");
const grant=await liveToken(mock);
assert.equal(grant.status,200);
assert.equal(grant.headers.get("Cache-Control"),"no-store");
assert.deepEqual(Object.keys(await grant.json()).sort(),["model","token"]);
const mic=await readFile(new URL("public/mic.js",import.meta.url),"utf8");
for(const sampleRate of [44100,48000]){
  let packets=0;
  runInNewContext(mic,{sampleRate,AudioWorkletProcessor:class {},registerProcessor(name,Processor){
    const node=new Processor();
    node.port={postMessage(buffer){
      assert.equal(buffer.byteLength,640);
      assert.equal(new Int16Array(buffer)[0],8192);
      packets++;
    }};
    for(let i=0;i<sampleRate;i+=128)
      node.process([[new Float32Array(Math.min(128,sampleRate-i)).fill(.25)]]);
  }});
  assert.equal(packets,50);
}
console.log("Single-use Live token, 44.1/48 kHz microphone and packet timing OK");

const planner=await readFile(new URL("public/planner.js",import.meta.url),"utf8");
const clock={};
runInNewContext(planner,clock);
const now=new Date(2026,1,1,12,30).getTime();
const alarm=clock.agendaRequest("Jarvis, imposta una sveglia per domani alle 7 e mezza",now);
assert.equal(alarm.kind,"alarm");
assert.equal(alarm.due,new Date(2026,1,2,7,30).getTime());
const reminder=clock.agendaRequest("Ricordami tra 15 minuti di telefonare a Marco.",now);
for(const input of ["Jarvis, puoi ricordarmi tra 15 minuti di telefonare a Marco?",
    "Mi ricordi tra 15 minuti di telefonare a Marco?",
    "Puoi aggiungere un promemoria tra 15 minuti di telefonare a Marco?"]){
  assert.deepEqual(clock.agendaRequest(input,now),reminder);
}
assert.equal(reminder.due,now+900000);
assert.equal(reminder.text,"telefonare a Marco");
assert.equal(clock.agendaRequest("Metti un timer da 30 secondi",now).due,now+30000);
assert.ok(clock.agendaRequest("Sveglia oggi alle 08:00",now).error);
assert.ok(clock.agendaRequest("Ricordami alle 25:60 di fare sport",now).error);
assert.equal(clock.agendaRequest("Non impostare una sveglia alle 8",now),null);
assert.ok(Number.isNaN(clock.localAgendaTime("2026-02-31T07:14")));
assert.equal(clock.localAgendaTime("2026-02-01T12:30"),now);
const bytes=new TextEncoder().encode("testo allegato");
assert.ok(attachmentParts({name:"x.txt",bytes}).parts[0].text.includes("testo allegato"));
assert.ok(attachmentParts({name:"x.pdf",bytes}).error);
assert.ok(attachmentParts({name:"x.exe",bytes}).error);
const pdf=attachmentParts({name:"x.pdf",bytes:new TextEncoder().encode("%PDF-1.6")});
assert.equal(pdf.parts[0].inlineData.mimeType,"application/pdf");
let requestBody;
globalThis.fetch=async (url,req)=>{
  requestBody=JSON.parse(req.body);
  return Response.json({candidates:[{content:{parts:[{text:"Risposta cloud"}]}}]});
};
const model={...mock,ROOM:{idFromName:id=>id,get:()=>({fetch:()=>Response.json({items:[]})})}};
const answer=await chat(new Request("https://assistant/chat",{method:"POST",body:JSON.stringify({text:"Leggi"})}),
  model,"",{name:"x.txt",bytes});
assert.equal((await answer.json()).reply,"Risposta cloud");
assert.ok(requestBody.contents[0].parts[1].text.includes("testo allegato"));
console.log("Italian alerts, voice tool and cloud attachment analysis OK");


assert.equal((await call("memory")).status,401);
assert.equal((await call("memory",{clear:true})).status,401);
await call("presence",{lan:"192.168.1.25"},pc);
await call("presence",{lan:"example.org"},pc);
assert.equal((await (await call("list",{},user)).json()).lan,undefined);
const initial=await (await call("memory",{profile:"  blue  "},user)).json();
let chatContext,liveContext;
env.ASSISTANT.reply=async(text,history,context)=>{
  chatContext={text,history,context};
  return Response.json({reply:"reply "+text});
};
env.ASSISTANT.live=async(voice,context)=>{
  liveContext=context;
  return Response.json({token:"once"});
};
await call("chat",{text:"test"},user);
await call("chat",{text:"again"},user);
assert.equal(chatContext.history[1].text,"reply test");
assert.ok(chatContext.context.includes("blue"));
for(let i=0;i<12;i++)
  await call("memory",{epoch:initial.epoch,question:"voice "+i,answer:"yes"},user);
const restored=await (new Agenda({storage:db},env)).memory();
assert.equal(restored.turns.length,24);
assert.equal(restored.turns[0].text,"voice 0");
await call("live",{},user);
assert.ok(liveContext.includes("blue")&&liveContext.includes("voice 11"));
await call("memory",{clear:true},user);
const cleared=await (await call("memory",{epoch:initial.epoch,question:"late",answer:"late"},user)).json();
assert.equal(cleared.profile,"");
assert.deepEqual(cleared.turns,[]);
const facts=[["identity","user_name","Test User"]];
const upload={facts,revision:"a".repeat(64)};
assert.equal((await call("pc-memory",upload,user)).status,401);
assert.equal((await call("pc-memory",upload,pc)).status,200);
await call("chat",{text:"who am I?"},user);
await call("live",{},user);
assert.ok(chatContext.context.includes("Test User")&&liveContext.includes("Test User"));
await call("memory",{pausePC:true},user);
await call("pc-memory",upload,pc);
await call("live",{},user);
assert.ok(!liveContext.includes("Test User"));
data.get("desktop").home=false;
assert.equal((await call("pc-link",{},user)).status,403);
assert.equal((await call("memory",{},user)).status,401);
const second=await call("desktop-start",await (await call("launch",{},pc)).json());
const admin={Cookie:second.headers.get("Set-Cookie").split(";")[0]};
const start=await call("enroll");
const pending={Cookie:start.headers.get("Set-Cookie").split(";")[0]};
const candidate=await (await call("pair-current",{},admin)).json();
assert.equal(candidate.label,(await start.json()).label);
assert.equal((await call("pair-answer",{id:candidate.id,accept:true},pending)).status,401);
assert.equal((await call("pair-answer",{id:candidate.id,accept:true},admin)).status,200);
assert.equal((await call("pair-check",{},pending)).status,200);
assert.equal((await call("pair-check",{},pending)).status,410);
assert.equal((await call("restore-phone",{sub:phone})).status,401);
console.log("Authenticated Home, desktop tickets, voice/chat memory and deletion OK");

