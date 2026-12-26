// The cloud shelf lives entirely in the authenticated personal Durable Object.
// Keep each value under 128 KiB and a single file under 100 storage keys.
const PART=96*1024, MAX=8*1024*1024, QUOTA=64*1024*1024;
const keys=item=>Array.from({length:Math.ceil(item.size/PART)},(_,i)=>"part:"+item.id+":"+i);
const safeName=value=>String(value||"").split(/[\\/]/).pop().replace(/[\x00-\x1f\x7f]/g,"").trim().slice(0,160);
export async function readShelfFile(db,id){
  if(typeof id!=="string"||!/^[-a-f0-9]{36}$/.test(id))return null;
  return db.transaction(async tx=>{
    const item=await tx.get("file:"+id);
    if(!item)return null;
    const parts=keys(item),bytes=new Uint8Array(item.size);
    for(let i=0;i<parts.length;i++){
      const part=await tx.get(parts[i]);
      if(!part)throw Error("File incompleto");
      bytes.set(new Uint8Array(part),i*PART);
    }
    return {name:item.name,bytes};
  });
}
export async function cloudShelf(req,db,op,json){
  if(op==="put"){
    const length=Number(req.headers.get("Content-Length"));
    if(!(length>0 && length<=MAX+65536))return json({error:"Limite di 8 MB per file."},413);
    let form;
    try{form=await req.formData()}catch{return json({},400)}
    const file=form.get("file"),name=safeName(file?.name);
    if(!name||typeof file.arrayBuffer!=="function")return json({},400);
    if(file.size>MAX)return json({},413);
    const item={id:crypto.randomUUID(),name,size:file.size,created:Date.now()};
    const body=await file.arrayBuffer();
    const saved=await db.transaction(async tx=>{
      const all=await tx.list({prefix:"file:"});
      let used=0;
      for(const entry of all.values())used+=entry.size;
      if(all.size>=100 || used+item.size>QUOTA)return false;
      const parts=keys(item);
      for(let i=0;i<parts.length;i++)await tx.put(parts[i],body.slice(i*PART,(i+1)*PART));
      await tx.put("file:"+item.id,item);
      return true;
    });
    return saved?json(item):json({error:"Archivio pieno. Libera spazio e riprova."},409);
  }
  if(op==="list"){
    const all=await db.list({prefix:"file:"});
    return json({items:[...all.values()].sort((a,b)=>b.created-a.created)});
  }
  if(!["read","delete"].includes(op))return json({},404);
  let id;
  try{({id}=await req.json())}catch{return json({},400)}
  if(typeof id!=="string"||!/^[-a-f0-9]{36}$/.test(id))return json({},400);
  if(op==="delete"){
    const removed=await db.transaction(async tx=>{
    const item=await tx.get("file:"+id);
    if(!item)return null;
      await tx.delete([...keys(item),"file:"+id]);
      return true;
    });
    return removed?json({ok:true}):json({error:"File non trovato."},404);
  }
  const result=await readShelfFile(db,id);
  if(!result)return json({error:"File non trovato."},404);
  return new Response(result.bytes,{headers:{"Content-Type":"application/octet-stream",
    "Content-Disposition":"attachment","X-Content-Type-Options":"nosniff","Cache-Control":"no-store"}});
}
