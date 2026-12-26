const $ = id => document.getElementById(id);
const stamp = t => Math.floor(t/60)+':'+String(t%60).padStart(2,'0');
const localDay = d => new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,10);

// Extract an elapsed split in the browser. No coordinates or raw GPX leave this page.
export function firstSevenKm(text){
  if(/<!DOCTYPE/i.test(text)) throw Error('GPX non valido.');
  const doc = new DOMParser().parseFromString(text,'application/xml');
  if(doc.querySelector('parsererror')) throw Error('GPX non valido.');
  let start, previousTime, metres = 0;
  const rad = Math.PI/180;
  for(const segment of doc.getElementsByTagNameNS('*','trkseg')){
    let prev;
    for(const point of segment.getElementsByTagNameNS('*','trkpt')){
      const lat = Number(point.getAttribute('lat')), lon = Number(point.getAttribute('lon'));
      const time = Date.parse(point.getElementsByTagNameNS('*','time')[0]?.textContent);
      if(!point.hasAttribute('lat') || !point.hasAttribute('lon') || !Number.isFinite(lat+lon+time)
         || Math.abs(lat)>90 || Math.abs(lon)>180 || time<previousTime) throw Error('Servono coordinate e orari GPX in ordine.');
      start ??= time;
      if(prev){
        const h = Math.sin((lat-prev.lat)*rad/2)**2 + Math.cos(lat*rad)*Math.cos(prev.lat*rad)*Math.sin((lon-prev.lon)*rad/2)**2;
        const step = 12742000*Math.asin(Math.sqrt(Math.min(1,h)));
        if(metres+step>=7000){
          const finish = previousTime + (time-previousTime)*(7000-metres)/step;
          return {day: localDay(new Date(start)), seconds: Math.round((finish-start)/1000)};
        }
        metres+=step;
      }
      prev={lat,lon};
      previousTime=time;
    }
  }
  throw Error('Traccia sotto i 7 km o incompleta. Nessun tempo salvato.');
}

function setupRounds(){
  const stages = [['Riscaldamento',300],['1 · Guardia e passi',120],['Pausa',60],
                  ['2 · Jab e diretto',120],['Pausa',60],['3 · Equilibrio',120],['Defaticamento',180]];
  let index=0, remaining=300000, end=0, timer;
  function refresh(){
    if(timer){
      remaining=end-Date.now();
      while(remaining<=0 && index<stages.length){
        index++;
        if(index===stages.length){clearInterval(timer); timer=null;remaining=0;break;}
        end+=stages[index][1]*1000;
        remaining=end-Date.now();
      }
    }
    $('roundTime').textContent=stamp(Math.ceil(remaining/1000));
    $('roundTitle').textContent=stages[index]?.[0] || 'Seduta completata';
    $('roundToggle').textContent=timer?'Pausa':index===stages.length?'Ripeti':remaining===300000?'Avvia':'Riprendi';
  }
  $('roundReset').onclick=()=>{clearInterval(timer);timer=null;index=0;remaining=300000;refresh();};
  $('roundToggle').onclick=()=>{
    if(timer){refresh();clearInterval(timer);timer=null;}
    else {
      if(index===stages.length) $('roundReset').click();
      end=Date.now()+remaining;
      timer=setInterval(refresh,200);
    }
    refresh();
  };
  refresh();
}
export function setupTraining(api,headers,poll){
  const buttons=[...document.querySelectorAll('[data-tab]')];
  function switchTab(){
    const tab=buttons.find(b=>'#'+b.dataset.tab===location.hash)?.dataset.tab || 'running';
    for(const button of buttons){
      const on=button.dataset.tab===tab;
      $(button.dataset.tab).hidden=!on;
      button.setAttribute('aria-pressed',String(on));
    }
  }
  for(const button of buttons) button.onclick=()=>{location.hash=button.dataset.tab;};
  window.addEventListener('hashchange',switchTab);
  switchTab();
  setupRounds();
  $('day').value=$('day').max=localDay(new Date());
  $('gpx').onchange=async e=>{
    const file=e.target.files[0];
    if(!file) return;
    $('minutes').value='';
    try{
      if(file.size>15*1024*1024) throw Error('File oltre 15 MB.');
      const split=firstSevenKm(await file.text());
      $('day').value=split.day;
      $('minutes').value=Math.floor(split.seconds/60);
      $('seconds').value=split.seconds%60;
      $('runInfo').textContent='Stima GPS con pause. Controlla prima di salvare. Il percorso resta nel browser.';
    }catch(error){$('runInfo').textContent=error.message;}
    finally{e.target.value='';}
  };
  $('runForm').onsubmit=async e=>{
    e.preventDefault();
    const seconds=Number($('minutes').value)*60+Number($('seconds').value);
    if(!seconds){$('runInfo').textContent='Inserisci un tempo positivo.';return;}
    $('saveRun').disabled=true;
    try {
      const result=await fetch(api+'run',{method:'POST',headers:{...headers(),'Content-Type':'application/json'},
        body:JSON.stringify({day:$('day').value,seconds})});
      if(!result.ok) throw Error(result.status);
      $('runInfo').textContent=(await result.json()).saved?'Tempo registrato.':'Tempo già presente per questa data.';
      await poll();
    }catch(error){$('runInfo').textContent='Salvataggio non riuscito · '+error.message;}
    finally{$('saveRun').disabled=false;}
  };
  return runs=>{
    if(!runs?.length){$('gap').textContent='Inserisci il tuo primo tempo per iniziare.';return;}
    const latest=runs.at(-1).seconds, best=Math.min(...runs.map(r=>r.seconds));
    $('best').textContent=stamp(best);
    $('latest').textContent=stamp(latest);
    $('pace').textContent=stamp(Math.round(latest/7));
    $('gap').textContent=best===latest?'Miglior tempo registrato.':'Distacco dal record · +'+stamp(latest-best);
    $('runHistory').replaceChildren(...runs.slice(-8).reverse().map(r=>{
      const li=document.createElement('li');
      li.textContent=r.day.split('-').reverse().join('/')+' · '+stamp(r.seconds)+' · '+stamp(Math.round(r.seconds/7))+' / km';
      return li;
    }));
  };
}
