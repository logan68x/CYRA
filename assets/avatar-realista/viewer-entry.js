import * as THREE from '../../Hermes3D/node_modules/three/build/three.module.js';

const zone=document.getElementById('esferaZona'),stage=document.getElementById('cyraReliefStage');
if(zone&&stage){
 const base=new URL('avatar-realista/',document.baseURI),source=document.querySelector('#cyraPortraitStage canvas');
 const note=stage.querySelector('[role="status"]'),reduced=matchMedia('(prefers-reduced-motion: reduce)');
 let renderer,scene,camera,mesh,original,weights,texture,frames=0,last=0,raf=0;
 let pointer=0,amount=.45,visible=false,loading=false,error='',rotation=0,pitch=0;
 const MAX_YAW=4*Math.PI/180,MAX_PITCH=2*Math.PI/180;
 const control=document.getElementById('cyraReliefMotion');
 try{const saved=localStorage.getItem('cyra_relief_motion');if(saved!==null&&Number.isFinite(Number(saved)))amount=Math.max(0,Math.min(1,Number(saved)))}catch{}
 if(control){control.value=String(Math.round(amount*100));control.oninput=()=>{
  amount=Math.max(0,Math.min(1,Number(control.value)/100));
  try{localStorage.setItem('cyra_relief_motion',String(amount))}catch{}
 }}
 async function initialize(){
  if(loading||mesh||error)return;loading=true;
  try{
   const response=await fetch(new URL('relief-geometry.json',base));if(!response.ok)throw Error('Falta la geometría del estudio');
   const data=await response.json();
   renderer=new THREE.WebGLRenderer({alpha:true,antialias:true,powerPreference:'low-power'});
   renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));renderer.outputColorSpace=THREE.SRGBColorSpace;
   renderer.domElement.setAttribute('aria-label','CYRA: estudio de relieve con giro limitado');stage.prepend(renderer.domElement);
   renderer.domElement.addEventListener('webglcontextlost',e=>{e.preventDefault();error='El visor perdió el acceso a la GPU. Reiniciá la aplicación.';note.textContent=error;stage.classList.remove('ready');cancelAnimationFrame(raf);raf=0});
   scene=new THREE.Scene();camera=new THREE.OrthographicCamera(-1,1,1,-1,.1,20);camera.position.z=5;
   const geometry=new THREE.BufferGeometry();original=new Float32Array(data.positions);weights=new Float32Array(data.head_weights);
   geometry.setAttribute('position',new THREE.BufferAttribute(original.slice(),3).setUsage(THREE.DynamicDrawUsage));
   geometry.setAttribute('uv',new THREE.Float32BufferAttribute(data.uvs,2));geometry.setIndex(data.triangles);
   texture=new THREE.CanvasTexture(source);texture.colorSpace=THREE.SRGBColorSpace;
   texture.minFilter=THREE.LinearFilter;texture.magFilter=THREE.LinearFilter;texture.generateMipmaps=false;
   mesh=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({map:texture,transparent:true,alphaTest:.035,side:THREE.DoubleSide}));
   mesh.frustumCulled=false;scene.add(mesh);new ResizeObserver(resize).observe(stage);resize();start();
  }catch(e){error=e.message;note.textContent='No se pudo iniciar el estudio: '+error}
  finally{loading=false}
 }
 function resize(){if(!renderer)return;const w=stage.clientWidth,h=stage.clientHeight;if(!w||!h)return;
  renderer.setSize(w,h,false);const aspect=w/h,halfHeight=Math.max(1.14,1.04/aspect);
  camera.top=halfHeight;camera.bottom=-halfHeight;camera.left=-halfHeight*aspect;camera.right=halfHeight*aspect;camera.updateProjectionMatrix();
 }
 function frame(now){
  raf=0;if(!visible||error)return;
  if(now-last<1000/30){start();return}const dt=Math.min(.1,(now-last)/1000);last=now;
  if(!window.cyraPortrait?.diagnostics().ready){start();return}
  const active=!reduced.matches,speaking=zone.dataset.cyraState==='SPEAKING',thinking=zone.dataset.cyraState==='THINKING';
  const yaw=active?Math.max(-MAX_YAW,Math.min(MAX_YAW,(pointer*.65+Math.sin(now*.00032)*.35)*MAX_YAW*amount)):0;
  const nod=active?Math.max(-MAX_PITCH,Math.min(MAX_PITCH,(Math.sin(now*(speaking?.0015:.00057))*.35+(thinking?.25:0))*MAX_PITCH*amount)):0;
  const blend=1-Math.exp(-dt*3);rotation+=(yaw-rotation)*blend;pitch+=(nod-pitch)*blend;
  if(reduced.matches){rotation=0;pitch=0;}
  const sinY=Math.sin(rotation),cosY=Math.cos(rotation),sinX=Math.sin(pitch),cosX=Math.cos(pitch),p=mesh.geometry.attributes.position.array;
  for(let i=0;i<weights.length;i++){
   const j=i*3,w=weights[i],x=original[j]+.02,y=original[j+1]+.36,z=original[j+2]-.16;
   const rx=x*cosY+z*sinY,rz=-x*sinY+z*cosY,ry=y*cosX-rz*sinX,zz=y*sinX+rz*cosX;
   p[j]=original[j]+(rx-x)*w;p[j+1]=original[j+1]+(ry-y)*w;p[j+2]=original[j+2]+(zz-z)*w;
  }
  mesh.geometry.attributes.position.needsUpdate=true;texture.needsUpdate=true;renderer.render(scene,camera);frames++;stage.classList.add('ready');
  note.textContent=({MUTED:'En reposo',LISTENING:'Escuchando',THINKING:'Pensando',SPEAKING:'Hablando'}[zone.dataset.cyraState]||'En reposo');start();
 }
 function start(){if(visible&&mesh&&!raf&&!error)raf=requestAnimationFrame(frame)}
 function visibility(){
  visible=zone.classList.contains('anim-cyra-relief-preview')&&!document.hidden&&window.cyraRealisticStudy?.allowed===true;
  if(!visible){cancelAnimationFrame(raf);raf=0;pointer=0;return}
  if(!mesh)initialize();else{resize();start()}
 }
 stage.addEventListener('pointermove',e=>{const r=stage.getBoundingClientRect();pointer=Math.max(-1,Math.min(1,(e.clientX-r.left)/r.width*2-1))});
 stage.addEventListener('pointerleave',()=>{pointer=0});
 new MutationObserver(visibility).observe(zone,{attributes:true,attributeFilter:['class']});
 document.addEventListener('visibilitychange',visibility);window.addEventListener('cyra-realistic-study-entitlement',visibility);
 window.cyraReliefStudy={diagnostics:()=>({ready:!!mesh,visible,frames,rotation,pitch,error,limitedAngle:true})};visibility();
}
