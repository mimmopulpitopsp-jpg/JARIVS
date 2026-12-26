const cacheName="agenda-v15";
self.addEventListener("install",e=>e.waitUntil((async()=>{
  const cache=await caches.open(cacheName);
  await cache.addAll(["/","/app.js","/planner.js","/voice.js","/remote.js","/wake.js","/development.js","/mic.js","/style.css","/manifest.webmanifest","/icon.png","/shelf.js","/shelf.css","/scene.js"]);
  await self.skipWaiting();
})()));
self.addEventListener("activate",e=>e.waitUntil((async()=>{
  for(const name of await caches.keys())if(name.startsWith("agenda-")&&name!==cacheName)await caches.delete(name);
  await clients.claim();
})()));
self.addEventListener("fetch",e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=="GET"||u.origin!==location.origin||u.pathname.startsWith("/api/"))return;
  e.respondWith(fetch(e.request).catch(()=>caches.match(e.request)));
});
self.addEventListener("push",e=>{
  e.waitUntil((async()=>{
    let m;
    try{m=e.data?.json()}catch{}
    await self.registration.showNotification(m?.title||"Jarvis",{
      body:m?.body||"Apri l’agenda per verificare la scadenza.",tag:m?.tag,icon:"/icon.png"
    });
    if(m?.receipt)await fetch("/api/push-shown",{method:"POST",credentials:"omit",
      headers:{"Content-Type":"application/json"},body:JSON.stringify({receipt:m.receipt})}).catch(()=>{});
  })());
});
self.addEventListener("notificationclick",e=>{
  e.notification.close();
  e.waitUntil((async()=>{
    for(const w of await clients.matchAll({type:"window",includeUncontrolled:true})){
      if(["/","/pc/"].includes(new URL(w.url).pathname)){
        await w.focus();
        w.postMessage("agenda");
        return;
      }
    }
    return clients.openWindow("/#agenda");
  })());
});
