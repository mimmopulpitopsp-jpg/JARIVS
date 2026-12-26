self.addEventListener("push",event=>{
  const data=event.data?.json()||{};
  event.waitUntil(self.registration.showNotification(data.title||"Jarvis",{
    body:data.body||"Avviso",tag:data.tag,icon:"/icon.png",data:{url:"/#agenda"}
  }));
});
self.addEventListener("notificationclick",event=>{
  event.notification.close();
  event.waitUntil((async()=>{
    for(const win of await clients.matchAll({type:"window",includeUncontrolled:true})){
      if(new URL(win.url).pathname==="/"){
        await win.focus();
        win.postMessage("agenda");
        return;
      }
    }
    await clients.openWindow("/#agenda");
  })());
});