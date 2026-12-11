import * as THREE from 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';
export { THREE };
const time={value:0};
export function glow(color,a=1){return new THREE.ShaderMaterial({transparent:true,depthWrite:false,blending:THREE.AdditiveBlending,
  uniforms:{c:{value:new THREE.Color(color)},a:{value:a},t:time},
  vertexShader:'varying vec3 n,e;varying float y;void main(){vec4 w=modelMatrix*vec4(position,1.);vec4 v=viewMatrix*w;y=w.y;n=normalize(normalMatrix*normal);e=-v.xyz;gl_Position=projectionMatrix*v;}',
  fragmentShader:'uniform vec3 c;uniform float a,t;varying vec3 n,e;varying float y;void main(){float f=pow(1.-abs(dot(normalize(n),normalize(e))),2.);float l=.8+.2*sin(y*90.-t*4.);float s=smoothstep(.08,0.,abs(y-sin(t*.7)*2.));gl_FragColor=vec4(c*(l+s),(.12+f*.9+s*.3)*a);}'})}
export function stage(z){
  const r=new THREE.WebGLRenderer({antialias:true,alpha:true}), s=new THREE.Scene(),
        c=new THREE.PerspectiveCamera(40,1,.1,100), g=new THREE.Group();
  document.body.append(r.domElement); s.add(g); c.position.z=z;
  s.add(new THREE.Points(new THREE.BufferGeometry().setFromPoints(Array.from({length:700},()=>new THREE.Vector3().randomDirection().multiplyScalar(20+Math.random()*20))),new THREE.PointsMaterial({color:0x8899ff,size:.08})));
  const fit=()=>{r.setPixelRatio(devicePixelRatio);r.setSize(innerWidth,innerHeight);c.aspect=innerWidth/innerHeight;c.updateProjectionMatrix()};
  addEventListener('resize',fit); fit();
  let drag=false,last=0;
  const turn=(x,y)=>{g.rotation.y+=x*.006;g.rotation.x=Math.max(-1,Math.min(1,g.rotation.x+y*.006));last=Date.now()};
  r.domElement.onpointerdown=()=>drag=true; addEventListener('pointerup',()=>drag=false);
  addEventListener('pointermove',e=>drag&&turn(e.movementX,e.movementY));
  addEventListener('message',e=>e.origin===location.origin&&turn(e.data.dx,e.data.dy));
  addEventListener('wheel',e=>c.position.z=Math.max(2,Math.min(12,c.position.z+e.deltaY*.003)));
  r.setAnimationLoop(ms=>{time.value=ms/1000;if(Date.now()-last>3000)g.rotation.y+=.0015;r.render(s,c)});
  return {g,c,r};
}
