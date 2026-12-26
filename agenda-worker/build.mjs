// Reuse the desktop dashboard, including its voice and screen controls.
import {mkdir,copyFile} from "node:fs/promises";
await copyFile(new URL("../remote/wake_relay.py",import.meta.url),new URL("public/wake_relay.py",import.meta.url));
for(const name of ["shelf.js","shelf.css","scene.js"]){
  await copyFile(new URL("../dashboard/static/"+name,import.meta.url),new URL("public/"+name,import.meta.url));
}
await copyFile(new URL("../dashboard/static/development.js",import.meta.url),
               new URL("public/development.js",import.meta.url));
for(const [file,route] of [["mobile","pc"],["app","pc/tools"]]){
  const dir=new URL("public/"+route+"/",import.meta.url);
  await mkdir(dir,{recursive:true});
  await copyFile(new URL("../dashboard/static/"+file+".html",import.meta.url),new URL("index.html",dir));
}
