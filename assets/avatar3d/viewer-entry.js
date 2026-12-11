import * as THREE from '../../Hermes3D/node_modules/three/build/three.module.js';
import { GLTFLoader } from '../../Hermes3D/node_modules/three/examples/jsm/loaders/GLTFLoader.js';

const zone=document.getElementById('esferaZona'),stage=document.getElementById('cyra3dStage');
const base=new URL('avatar3d/',document.baseURI);
if(zone&&stage){
 const status=stage.querySelector('.cyra3d-status');
 let renderer,scene,camera,face,head,headBase,worker,ready=false,loading=false,visible=false;
 let generation=-1,cues=[],active='viseme_sil',lastEnd=0,lastFrame=0,frameId=0;
 const faceMeshes=[];
 let lastBridgeState=null;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const morphNames=new Set(['jawOpen','mouthSmile','mouthPucker','browInnerUp','browDownLeft','browDownRight','eyeBlinkLeft','eyeBlinkRight']);
 function updateBridge(){
  const enabled=visible&&ready;
  if(window.pywebview?.api?.set_avatar_streaming&&enabled!==lastBridgeState){
   lastBridgeState=enabled;
   Promise.resolve(window.pywebview.api.set_avatar_streaming(enabled)).catch(()=>{lastBridgeState=null});
  }
 }
 function clearMouth(){cues=[];active='viseme_sil';lastEnd=0;}
 function audio(packet){
  if(!visible||!ready||!Number.isInteger(packet?.generation)||packet.generation<generation)return;
  if(packet.generation!==generation){generation=packet.generation;clearMouth();}
  if(packet.type==='reset'){clearMouth();worker?.postMessage(packet);return;}
  if(packet.type==='pcm'){lastEnd=packet.startMs+packet.durationMs;worker?.postMessage(packet);}
 }
 window.cyraAvatar3D={audio};
 function resize(){
  if(!renderer)return;
  const w=stage.clientWidth,h=stage.clientHeight;if(w<2||h<2)return;
  renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();
 }
 async function initialize(){
  if(loading||ready)return;loading=true;
  try{
   scene=new THREE.Scene();renderer=new THREE.WebGLRenderer({alpha:true,antialias:true});
   renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));renderer.setClearColor(0,0);
   renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.toneMapping=THREE.ACESFilmicToneMapping;
   renderer.domElement.setAttribute('aria-label','Personaje 3D de CYRA');stage.prepend(renderer.domElement);
   camera=new THREE.PerspectiveCamera(26,1,.01,20);camera.position.set(.025,.63,1.55);camera.lookAt(0,.48,0);
   scene.add(new THREE.HemisphereLight(0xc0e4ff,0x302623,2));
   for(const [color,power,x,y,z] of [[0xffe1c3,3,-1,1.3,1.5],[0x94dfff,2,1,.8,1],[0x67dfff,3,0,1,-1]]){
    const light=new THREE.DirectionalLight(color,power);light.position.set(x,y,z);scene.add(light);
   }
   const gltf=await new GLTFLoader().loadAsync(new URL('cyra-draft.glb',base).href);
   scene.add(gltf.scene);head=gltf.scene.getObjectByName('Head');headBase=head?.quaternion.clone();
   gltf.scene.traverse(o=>{if(o.morphTargetDictionary?.viseme_PP!==undefined){face=o;faceMeshes.push(o)}});
   if(!face||!head)throw new Error('Faltan los controles faciales del modelo');
   for(const name of Object.keys(face.morphTargetDictionary))if(name.startsWith('viseme_'))morphNames.add(name);
   worker=new Worker(new URL('lipsync-worker.js',base),{type:'module'});
   worker.onmessage=event=>{
    const p=event.data;
    if(p.type==='error'){status.textContent='Sincronización labial no disponible';clearMouth();return;}
    if(p.type==='cues'&&p.generation===generation){
     cues.push(...p.cues);cues.sort((a,b)=>a.at-b.at);if(cues.length>160)cues=cues.slice(-160);
    }
   };
   worker.onerror=()=>{status.textContent='No se pudo iniciar el análisis de voz';clearMouth();};
   ready=true;status.textContent='CYRA 3D · Prototipo';resize();updateBridge();
   if(visible&&!frameId){lastFrame=performance.now();frameId=requestAnimationFrame(frame)}
  }catch(error){
   status.textContent='No se pudo cargar CYRA 3D. Elegí otro tema y volvé a intentarlo.';
   console.error('CYRA 3D',error);renderer?.dispose();renderer?.domElement.remove();renderer=null;
  }finally{loading=false;}
 }
 function frame(now){
  frameId=0;if(!visible||!ready)return;
  const dt=Math.min((now-lastFrame)/1000,.06);lastFrame=now;
  const clock=Date.now();while(cues.length&&cues[0].at<=clock)active=cues.shift().name;
  const state=zone.dataset.cyraState;
  if(state!=='SPEAKING'||clock>lastEnd+160)active='viseme_sil';
  const blink=!reduced.matches&&now%4700<180?Math.sin((now%4700)/180*Math.PI):0;
  for(const mesh of faceMeshes)for(const name of morphNames){
   const index=mesh.morphTargetDictionary[name];if(index===undefined)continue;
   let value=name === active ? .8 : 0;
   if(name==='eyeBlinkLeft'||name==='eyeBlinkRight')value=blink;
   if(name==='browInnerUp'&&state==='THINKING')value=.28;
   if(name==='mouthSmile'&&state==='LISTENING')value=.12;
   mesh.morphTargetInfluences[index]+=(value-mesh.morphTargetInfluences[index])*(1-Math.exp(-dt*25));
  }
  head.quaternion.copy(headBase);
  if(!reduced.matches)head.quaternion.multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(.014*Math.sin(now*.0018),.035*Math.sin(now*.0009),state==='THINKING'?.035:0)));
  renderer.render(scene,camera);frameId=requestAnimationFrame(frame);
 }
 function visibility(){
  visible=zone.classList.contains('anim-cyra-avatar3d')&&!document.hidden;
  if(!visible){cancelAnimationFrame(frameId);frameId=0;clearMouth();}
  else if(!ready)initialize();
  else if(!frameId){resize();lastFrame=performance.now();frameId=requestAnimationFrame(frame);}
  if(zone.dataset.cyraState!=='SPEAKING')clearMouth();
  updateBridge();
 }
 new MutationObserver(visibility).observe(zone,{attributes:true,attributeFilter:['class','data-cyra-state']});
 new ResizeObserver(resize).observe(stage);
 document.addEventListener('visibilitychange',visibility);
 window.addEventListener('pywebviewready',updateBridge);
 visibility();
}
