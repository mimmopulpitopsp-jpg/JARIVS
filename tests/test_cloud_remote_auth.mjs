import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {webcrypto} from "node:crypto";
import test from "node:test";
import {runInNewContext} from "node:vm";

if (!globalThis.crypto) globalThis.crypto = webcrypto;

const source = await readFile(new URL("../cloud/src/worker.js", import.meta.url), "utf8");
const {default: worker, Room} = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const accessCode = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
const cloudMemory = [];
const hash = async value => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)))]
  .map(byte => byte.toString(16).padStart(2, "0")).join("");

function response(data, status = 200) {
  return new Response(JSON.stringify(data), {status, headers: {"Content-Type": "application/json"}});
}
const requestUrl = req => new URL(req instanceof Request ? req.url : req);

const env = {
  SESSION_SECRET: "test-session-secret",
  GEMINI_API_KEY: "unit-test-placeholder",
  GUARD: {idFromName: name => name, get: () => ({fetch: async req => {
    const path = requestUrl(req).pathname;
    return response(path === "/wait" ? {wait: 0} : path === "/quota" ? {ok: true} : {});
  }})},
  ROOM: {idFromName: name => name, get: () => ({fetch: async req => {
    const url = requestUrl(req);
    if (url.pathname === "/epoch") return response({epoch: 1});
    if (url.pathname === "/status") return response({online: true});
    if (url.pathname === "/verify-key") {
      const body = await req.json();
      return response({available: true, ok: body.key === accessCode});
    }
    if (url.pathname === "/memory" && req.method === "GET") return response({items: cloudMemory});
    if (url.pathname === "/memory" && req.method === "POST") {
      cloudMemory.push(await req.json());
      return response({ok: true});
    }
    if (url.pathname === "/remote") return response({ok: true, platform: "Windows", screen: [1920, 1080]});
    return response({}, 404);
  }})},
};

async function request(path, {method = "GET", body, cookie} = {}) {
  return worker.fetch(new Request(`https://jarvis.test${path}`, {
    method,
    headers: {
      ...(body === undefined ? {} : {"Content-Type": "application/json"}),
      ...(cookie ? {Cookie: cookie} : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  }), env);
}

function cookieFrom(res) {
  return res.headers.get("Set-Cookie").split(";")[0];
}

test("Cloud chat never starts the desktop, even when the PC is online", async () => {
  const html = await readFile(new URL("../cloud/web/index.html", import.meta.url), "utf8");
  const fn = html.slice(html.indexOf("async function cloudSay("), html.indexOf("async function say("));
  for (const pcOnline of [true,false]) {
    const calls = [], messages = [];
    const say = runInNewContext(fn + "\ncloudSay", {
      pcOnline, api:async(path,body)=>{calls.push(body);return {id:"job"}},
      addMsg:(_,text)=>messages.push(text), speak:async()=>{},
    });
    await say("Compila il modulo e clicca Avanti");
    assert.equal(calls.length, 0);
    assert.match(messages.at(-1), /Collegati al PC/);
    await say("Aggiungi alla dashboard un pulsante che apra OpenSkydive");
    await say("Analizza il tuo codice");
    assert.deepEqual(calls.map(x=>x.agent), ["development","audit"]);
    assert.ok(calls.every(x=>x.service === !pcOnline && !x.connected));
  }
});

test("a long remote code alone grants access, while short codes are rejected", async () => {
  const shortCode = await request("/api/remote/login", {method: "POST", body: {key: "VURPO"}});
  assert.equal(shortCode.status, 401);
  assert.equal(shortCode.headers.get("Set-Cookie"), null);

  const unauthenticated = await request("/api/remote/info");
  assert.equal(unauthenticated.status, 401);

  const login = await request("/api/remote/login", {method: "POST", body: {key: accessCode}});
  assert.equal(login.status, 200);
  const remoteCookie = cookieFrom(login);
  const allowed = await request("/api/remote/info", {cookie: remoteCookie});
  assert.equal(allowed.status, 200);
});

test("changing the PC code invalidates existing remote sessions", async () => {
  const stored = new Map([["remote_key_hash", await hash("VURPO")], ["access_epoch", 1]]);
  let browserDisconnected = false;
  const browserSocket = {close: () => { browserDisconnected = true; }};
  const state = {
    storage: {
      get: async key => stored.get(key),
      put: async (key, value) => stored.set(key, value),
    },
    getWebSockets: role => role === "web" ? [browserSocket] : [],
    getTags: () => ["pc"],
  };
  const room = new Room(state);
  await room.webSocketMessage({}, JSON.stringify({type: "access_key", key: accessCode}));
  assert.equal(stored.get("access_epoch"), 2);
  assert.equal(stored.get("remote_key_hash"), await hash(accessCode));
  assert.equal(browserDisconnected, true);
});

test("authenticated cloud uploads are analyzed and only their summary enters persistent memory", async () => {
  cloudMemory.length = 0;
  const login = await request("/api/remote/login", {method:"POST", body:{key:accessCode}});
  const cookie = cookieFrom(login);
  const unauthenticated = await worker.fetch(new Request("https://jarvis.test/api/analyze-upload", {
    method:"POST", body:new FormData()
  }), env);
  assert.equal(unauthenticated.status, 401);

  const originalFetch = globalThis.fetch;
  const requests = [];
  globalThis.fetch = async (url, options) => {
    assert.match(String(url), /generativelanguage\.googleapis\.com/);
    requests.push(JSON.parse(options.body));
    return response({candidates:[{content:{parts:[{text:"Sintesi da file: il rapporto descrive tre risultati."}]}}]});
  };
  try {
    const form = new FormData();
    form.append("file", new Blob(["Il rapporto descrive tre risultati."], {type:"text/plain"}), "rapporto.txt");
    const upload = await worker.fetch(new Request("https://jarvis.test/api/analyze-upload", {
      method:"POST", headers:{Cookie:cookie}, body:form
    }), env);
    assert.equal(upload.status, 200);
    assert.deepEqual(await upload.json(), {
      reply:"Sintesi da file: il rapporto descrive tre risultati.", memorySaved:true, truncated:false
    });
    assert.equal(cloudMemory.length, 1);
    assert.equal(cloudMemory[0].source, "rapporto.txt");
    assert.equal(cloudMemory[0].summary, "Sintesi da file: il rapporto descrive tre risultati.");
    assert.match(JSON.stringify(requests[0].contents), /Il rapporto descrive tre risultati/);

    const chat = await request("/api/chat", {
      method:"POST", body:{text:"Cosa ricordi del rapporto?", history:[]}, cookie
    });
    assert.equal(chat.status, 200);
    assert.match(requests[1].systemInstruction.parts[0].text, /Sintesi da file: il rapporto descrive tre risultati/);

    const unsupported = new FormData();
    unsupported.append("file", new Blob(["x"], {type:"application/octet-stream"}), "programma.exe");
    const rejected = await worker.fetch(new Request("https://jarvis.test/api/analyze-upload", {
      method:"POST", headers:{Cookie:cookie}, body:unsupported
    }), env);
    assert.equal(rejected.status, 415);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("cloud memory bounds retained summaries and their size", async () => {
  const stored = new Map();
  const room = new Room({storage:{
    get:async key => stored.get(key),
    put:async (key,value) => stored.set(key,value),
  }});
  for (let i=0; i<22; i++) {
    const result = await room.fetch(new Request("https://r/memory", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({source:`${i}.txt`,summary:"s".repeat(1400)}),
    }));
    assert.equal(result.status, 200);
  }
  const response = await room.fetch(new Request("https://r/memory"));
  const memory = (await response.json()).items;
  assert.equal(memory.length, 20);
  assert.equal(memory[0].source, "2.txt");
  assert.equal(memory[19].source, "21.txt");
  assert.equal(memory[19].summary.length, 1200);
});

test("development requires an authenticated device and cannot install via the build service", async () => {
  const call = (body,cookie) => request("/api/development",{method:"POST",body,cookie});
  assert.equal((await call({action:"list"})).status,401);
  const login=await request("/api/remote/login",{method:"POST",body:{key:accessCode}});
  const cookie=cookieFrom(login);
  assert.equal((await call({action:"list"},cookie)).status,200);
  assert.equal((await call({action:"list",service:true},cookie)).status,503);
  const service={...env,DEV_URL:"https://build.example",DEV_SECRET:"test"};
  const denied=await worker.fetch(new Request("https://jarvis.test/api/development",{
    method:"POST",headers:{Cookie:cookie},body:JSON.stringify({service:true,action:"install"})
  }),service);
  assert.equal(denied.status,403);
});
