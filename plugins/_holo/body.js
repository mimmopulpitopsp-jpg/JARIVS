import {setupTraining} from './training.js';
const $ = id => document.getElementById(id);
const remote = location.pathname.startsWith('/holo/');
const api = remote ? '/holo/api/' : '/api/';
const headers = () => remote ? {'X-Jarvis-Token': sessionStorage.getItem('jarvis_token') || ''} : {'X-Holo':'1'};
const muscle = $('muscle');
const rear = new Set(['dorso','tricipiti','glutei','femorali','polpacci']);
let log = [], revision = -1, refreshView = () => {}, requestID = 0;
const fmt = new Intl.NumberFormat('it-IT',{maximumFractionDigits:2});
const date = new Intl.DateTimeFormat('it-IT',{day:'numeric', month:'short',hour:'2-digit',minute:'2-digit'});
const total = (list, map) => list.reduce((s,w) => s + map(w),0);

function render(){
  const selected = muscle.value;
  const mine = log.filter(w => !selected || w.muscle === selected);
  const days = Array.from({length:7},(_,i) => {
    const d = new Date();
    d.setHours(0,0,0,0);
    d.setDate(d.getDate()+i-6);
    return d;
  });
  const week = mine.filter(w => w.time*1000 >= days[0] && w.time*1000 <= Date.now());
  $('scope').textContent = selected || 'Tutto il corpo';
  $('sets').textContent = fmt.format(total(week,w => w.sets));
  $('reps').textContent = fmt.format(total(week,w => w.sets*w.reps));
  $('volume').textContent = fmt.format(total(week,w => w.sets*w.reps*w.weight_kg));
  const counts = days.map(d => total(week.filter(w => new Date(w.time*1000).toDateString() === d.toDateString()),w=>w.sets));
  $('chart').replaceChildren(...days.map((d,i)=>{
    const col = document.createElement('div'), label=d.toLocaleDateString('it-IT',{weekday:'short'});
    col.title = label+' · '+counts[i]+' serie';
    col.setAttribute('aria-label',col.title);
    col.innerHTML='<i><em></em></i><small></small>';
    col.querySelector('em').style.height = counts[i]*100/Math.max(1,...counts)+'%';
    col.querySelector('small').textContent = label;
    return col;
  }));
  $('history').replaceChildren(...mine.slice(-10).reverse().map(w=>{
    const li = document.createElement('li'), sub = document.createElement('span');
    li.textContent = w.exercise+' · '+w.sets+' × '+w.reps+' · '+fmt.format(w.weight_kg)+' kg';
    sub.textContent = w.muscle+' · '+date.format(w.time*1000)+(w.heart_rate?' · '+w.heart_rate+' bpm':'');
    li.append(sub);
    return li;
  }));
  if(!mine.length) $('history').textContent = 'Nessuna serie registrata.';
  refreshView(selected, new Set(log.filter(w=> w.time*1000 >= days[0]).map(w=>w.muscle)));
}
muscle.onchange = () => { $('message').textContent=''; render(); };
async function poll(){
  const id = ++requestID;
  try {
    const response = await fetch(api+'body',{headers:headers(),cache:'no-store'});
    if(!response.ok) throw Error(response.status);
    const data = await response.json();
    if(id!==requestID) return;
    if(muscle.length===1) for(const key of data.muscles) muscle.add(new Option(key,key));
    showRuns(data.runs);
    log=data.log.filter(w=>Number.isFinite(w.time) && w.sets>0 && w.reps>0 && w.weight_kg>=0);
    if(data.focus.n !== revision){
      revision=data.focus.n;
      muscle.value=data.focus.muscle || '';
      $('answer').textContent=data.focus.answer || '';
    }
    $('status').textContent='● Connesso';
    render();
  } catch(e) { $('status').textContent='Dati non disponibili · '+e.message; }
}
async function watch(){
  if(!document.hidden) await poll();
  setTimeout(watch,4000);
}
const showRuns=setupTraining(api,headers,poll);
watch();
$('entry').onsubmit = async e => {
  e.preventDefault();
  if(!muscle.value) { $('message').textContent='Seleziona un gruppo muscolare nella vista 3D.'; muscle.focus(); return; }
  if($('save').disabled) return;
  const params=new URLSearchParams(new FormData(e.target));
  params.set('muscle',muscle.value);
  $('save').disabled=true;
  try{
    const result=await fetch(api+'log?'+params,{headers:headers(),cache:'no-store'});
    if(!result.ok) throw Error(result.status);
    $('message').textContent='Serie salvata.';
    await poll();
  }catch(e){ $('message').textContent='Salvataggio non riuscito · '+e.message; }
  finally { $('save').disabled=false; }
};
let timer;
$('rest').onclick=()=>{
  if(timer){clearInterval(timer);timer=null;$('timer').textContent='01:00';$('rest').textContent='Avvia';return;}
  const end=Date.now()+60000;
  $('rest').textContent='Ferma';
  const tick=()=>{
    const left=Math.max(0,Math.ceil((end-Date.now())/1000));
    $('timer').textContent=left===60?'01:00':'00:'+String(left).padStart(2,'0');
    if(!left){clearInterval(timer);timer=null;$('rest').textContent='Riavvia';}
  };
  timer=setInterval(tick,250);tick();
};

// Approximate training regions in the neutral pose of the bundled athlete.
function region(x,y,z){
  x=Math.abs(x);
  if(y>.66 || y<-.83) return '';
  if(y>.61 && x<.11) return '';
  if(x>.18 && y>.03) {
    if(y>.48) return 'spalle';
    if(y>.21) return z>0?'bicipiti':'tricipiti';
    return '';
  }
  if(y>.40) return z>0?'petto':'dorso';
  if(y>.04) return z>0?'addome':'dorso';
  if(x>.235) return '';
  if(y>-.13 && z<0) return 'glutei';
  if(y>-.47) return z>0?'quadricipiti':'femorali';
  return 'polpacci';
}
async function model(){
  const T=await import('./body-three.js');
  const view=$('view'), scene=new T.Scene(), camera=new T.PerspectiveCamera(32,1,.1,15);
  const renderer=new T.WebGLRenderer({antialias:true,alpha:true});
  renderer.setPixelRatio(Math.min(2,devicePixelRatio));
  const canvas=renderer.domElement;
  view.append(canvas);
  const asset=await new T.GLTFLoader().loadAsync('./athlete.glb');
  const body=asset.scene, mesh=body.getObjectByProperty('isMesh',true);
  scene.add(body,new T.HemisphereLight(0xe4f6ff,0xa7a0b7,1.7));
  for(const [x,y,z,color,intensity] of [[3,5,4,0xfff3df,2.4],[-3,1,-2,0x71ddff,3],[2,2,-4,0xffffff,1.7]]){
    const l=new T.DirectionalLight(color,intensity);l.position.set(x,y,z);scene.add(l);
  }
  const geo=mesh.geometry.clone(), pos=geo.attributes.position;
  const keys=Array.from({length:pos.count},(_,i)=>region(pos.getX(i),pos.getY(i),pos.getZ(i)));
  const colors=new T.Float32BufferAttribute(new Float32Array(pos.count*4),4);
  geo.setAttribute('color',colors);
  const overlay=new T.Mesh(geo,new T.MeshBasicMaterial({transparent:true,vertexColors:true,
    depthWrite:false,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1}));
  mesh.add(overlay);
  const draw=()=>renderer.render(scene,camera);
  new ResizeObserver(()=>{
    const w=view.clientWidth,h=view.clientHeight;
    if(!w||!h) return;
    renderer.setSize(w,h);camera.aspect=w/h;
    camera.position.z=Math.max(3.64,1.6/camera.aspect);
    camera.updateProjectionMatrix();draw();
  }).observe(view);
  let prev=null, down;
  refreshView=(key,trained)=>{
    if(key!==prev && key) body.rotation.y=rear.has(key)?Math.PI:0;
    prev=key;
    keys.forEach((k,i)=>{
      if(k && key===k) colors.setXYZW(i,.08,1,.72,.56);
      else colors.setXYZW(i,.15,.56,1,trained.has(k)?.38:0);
    });
    colors.needsUpdate=true;draw();
  };
  canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);down=[e.clientX,e.clientY,body.rotation.y];};
  canvas.onpointermove=e=>{if(down){body.rotation.y=down[2]+(e.clientX-down[0])*.012;draw();}};
  canvas.onpointercancel=()=>{down=null;};
  canvas.onpointerup=e=>{
    const origin=down;down=null;
    if(!origin || Math.hypot(e.clientX-origin[0],e.clientY-origin[1])>5)return;
    const rect=canvas.getBoundingClientRect(),ray=new T.Raycaster();
    ray.setFromCamera({x:(e.clientX-rect.left)*2/rect.width-1,y:1-(e.clientY-rect.top)*2/rect.height},camera);
    const hit=ray.intersectObject(mesh,false)[0];
    const part=hit?region(...mesh.worldToLocal(hit.point).toArray()):'';
    muscle.value=part;muscle.onchange();
  };
  $('front').onclick=()=>{body.rotation.y=0;draw();};
  $('back').onclick=()=>{body.rotation.y=Math.PI;draw();};
  $('reset').onclick=()=>{body.rotation.y=0;muscle.value='';muscle.onchange();};
  window.addEventListener('message',e=>{
    if(e.origin===location.origin && Number.isFinite(e.data?.dx)){body.rotation.y+=e.data.dx*.01;draw();}
  });
  $('load').remove();render();
}
model().catch(e=>{console.error(e);$('load').textContent='3D non disponibile. Usa il menu dei muscoli.';});
