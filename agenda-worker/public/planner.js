"use strict";
// Interpret the user's own message only, never model output or attachment text.
// Construct wall-clock times in the phone's zone (including DST changes).
function localAgendaTime(value){
  const m=/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)$/.exec(value);
  if(!m)return NaN;
  const [,y,mo,d,h,min]=m.map(Number), when=new Date(y,mo-1,d,h,min);
  return when.getFullYear()===y && when.getMonth()===mo-1 && when.getDate()===d &&
    when.getHours()===h && when.getMinutes()===min?when.getTime():NaN;
}
function agendaRequest(input,now=Date.now()){
  const clean=input.trim().replace(/^(?:ciao\s+)?jarvis[,\s]+/i,"").replace(/[.!?]+$/,"").trim()
    .replace(/^per favore[,\s]+/i,"")
    .replace(/^(?:(?:puoi|potresti)\s+ricordarmi|mi\s+(?:puoi\s+ricordare|ricordi))\b(?=.*\b(?:tra|fra|alle|ore|oggi|domani)\b)/i,"ricordami")
    .replace(/^(?:puoi|potresti)\s+(?:impostare|impostarmi|mettere|mettermi|creare|crearmi|aggiungere|aggiungermi)\s+/i,"imposta ");
  const command=/^(?:(?:mi\s+)?(?:metti(?:mi)?|imposta(?:mi)?|crea(?:mi)?|avvia|aggiungi|programma)\s+)?(?:(?:una?|la|il)\s+)?(sveglia(?:mi)?|ricordami|promemoria|timer)\b\s*(.*)$/i.exec(clean);
  if(!command)return null;
  const kind=/^sveglia/i.test(command[1])?"alarm":/^timer/i.test(command[1])?"timer":"reminder";
  const body=command[2].replace(/^(?:per\s+)?(?:le|ore)\s+/i,"alle ");
  const invalid={error:"Precisa la scadenza, ad esempio «sveglia domani alle 7:30» o «ricordami tra 20 minuti di chiamare Luca»."};
  if(/\b(?:ogni|tutti i|tutte le|luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabato|domenica|prossim[ao])\b|\d[/-]\d/i.test(body))
    return {error:"Per una scadenza singola con data precisa usa la campanella. Specifica oggi o domani in chat."};
  const delay=/(?:^|\s)(?:(?:tra|fra|di|da|per)\s+)?(\d{1,5}|un|una)\s*(second[oi]|minut[oi]|or[ae]|sec|min|h)\b/i;
  const clock=/(?:^|\s)(?:per\s+)?(?:alle|all[e’']?|ore)\s*(\d{1,2})(?:(?:[:.]|\s+e\s+)(\d{1,2}|mezza|un quarto))?\b/i;
  const duration=delay.exec(body),time=clock.exec(body);
  const day=/(?:^|\s)(?:per\s+)?(dopodomani|domani|oggi)(?:\s+(?:mattina|sera|pomeriggio))?\b/i;
  const date=day.exec(body);
  if(duration && (time||date) || !duration && !time || kind==="timer"&&!duration)return invalid;
  let due,text;
  if(duration){
    const n=Number(duration[1].replace(/^una?$/i,"1"));
    if(n<=0)return invalid;
    due=now+n*(/^s/i.test(duration[2])?1000:/^m/i.test(duration[2])?60000:3600000);
    text=body.replace(delay,"");
  }else{
    let hours=Number(time[1]);
    const minutes=Number((time[2]||"0").replace(/mezza/i,"30").replace(/un quarto/i,"15"));
    if(hours>23||minutes>59)return invalid;
    if(/\b(?:sera|pomeriggio)\b/i.test(body)&&hours<12)hours+=12;
    const when=new Date(now);
    const offset=({oggi:0,domani:1,dopodomani:2})[date?.[1].toLowerCase()]||0;
    when.setDate(when.getDate()+offset);
    when.setHours(hours,minutes,0,0);
    if(!date&&when.getTime()<=now)when.setDate(when.getDate()+1);
    due=when.getTime();
    if(due<=now||when.getHours()!==hours)return invalid;
    text=body.replace(clock,"").replace(day,"").replace(/\b(?:di )?(mattina|sera|pomeriggio)\b/i,"");
  }
  if(delay.test(text)||clock.test(text)||day.test(text)||/^\s*[:.]\d/.test(text))return invalid;
  text=text.trim().replace(/^[:, -]+/,"").replace(/^(?:di|per)\s+/i,"").trim();
  if(!text&&kind==="reminder")return {error:"Scrivi anche cosa vuoi ricordare."};
  return {kind,due,text:text||(kind==="alarm"?"Sveglia":"Timer")};
}

async function saveCloudAlert(request){
  if(request.error)return request.error;
  const {kind,due,text}=request;
  if(!["reminder","alarm","timer"].includes(kind)||typeof text!=="string"||!text.trim()||
      !Number.isSafeInteger(due)||due<=Date.now())throw Error("Controlla il titolo e l’orario.");
  const result=await api("save",{kind,due,text});
  if(!result.ok||!result.item)throw Error("Salvataggio non confermato.");
  listVersion++;
  items=[result.item,...items.filter(x=>x.id!==result.item.id)].sort((a,b)=>a.due-b.due);
  draw(result.item.id);
  const date=new Date(result.item.due).toLocaleString("it-IT",{dateStyle:"short",timeStyle:kind==="timer"?"medium":"short"});
  return ({alarm:"Sveglia impostata",reminder:"Promemoria salvato",timer:"Timer avviato"})[kind]+
    " · "+date+" · "+result.item.text+pushWarning(result);
}
