/* Canonical portrait + precomputed facial animation; no runtime GPU model. */
(()=>{
 'use strict';
 const zone=document.getElementById('esferaZona'),stage=document.getElementById('cyraPortraitStage');
 if(!zone||!stage)return;
 const base=new URL('avatar-portrait/',document.baseURI),status=stage.querySelector('[role="status"]');
 const canvas=stage.querySelector('canvas'),ctx=canvas.getContext('2d');
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 let ready=false,loading=false,visible=false,worker,workerReady=false,bridgeState=null,raf=0;
 let bridgeAnimation=null;
 const studyMode=()=>zone.classList.contains('anim-cyra-relief-preview')&&window.cyraRealisticStudy?.allowed===true;
 let source,alpha,poses,mouth={},blinks=[],generation=-1,cues=[],end=0,current='rest',previous='rest',changed=0;
 let lastDraw=0,lastError='',drawn=0,rmsEnergy=0,rmsAt=0;
 let poseLayer,poseCtx,weights={},expressions={},expressionWeights={},nextBlink=0,blinkStarted=-1,lastState='';
 const image=url=>new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(new Error('No se pudo cargar '+url));img.src=url});
 function clear(){cues=[];end=0;current='rest';previous='rest';weights={};rmsEnergy=0;rmsAt=0;}
 function bridge(){
  const enabled=visible&&ready&&workerReady;
  const animation=studyMode()?'cyra-relief-preview':'cyra-portrait';
  if(window.pywebview?.api?.set_avatar_streaming&&(bridgeState!==enabled||bridgeAnimation!==animation)){
   bridgeState=enabled;bridgeAnimation=animation;
   Promise.resolve(window.pywebview.api.set_avatar_streaming(enabled,animation)).catch(()=>{bridgeState=null});
  }
 }
 function audio(packet){
  if(!visible||!ready||!workerReady||!Number.isInteger(packet?.generation)||packet.generation<generation)return;
  if(packet.generation!==generation){generation=packet.generation;clear();}
  if(packet.type==='reset'){clear();worker.postMessage(packet);return;}
  if(packet.type==='pcm'){
   end=packet.startMs+packet.durationMs;worker.postMessage(packet);
   try{
    var _b=atob(packet.pcm),_n=_b.length>>1,_s=0;
    for(var _i=0;_i<_n;_i++){var _v=(_b.charCodeAt(_i*2)|(_b.charCodeAt(_i*2+1)<<8));_s+=(_v>=32768?_v-65536:_v)**2;}
    rmsEnergy=Math.sqrt(_s/_n)/32768;rmsAt=packet.startMs;
   }catch(_e){}
  }
 }
 window.cyraPortrait={audio,diagnostics:()=>({ready,visible,workerReady,generation,queued:cues.length,current,drawn,lastError})};
 async function initialize(){
  if(loading||ready)return;loading=true;
  try{
   const response=await fetch(new URL('poses.json',base));if(!response.ok)throw new Error('Faltan las poses');
   poses=await response.json();
   const [src,mask]=await Promise.all([
    image(new URL('../img/cyra-canonical/CYRA-referencia-maestra.png',base)),image(new URL('foreground-mask.png',base))]);
   source=src;canvas.width=poses.width;canvas.height=poses.height;
   poseLayer=document.createElement('canvas');poseLayer.width=canvas.width;poseLayer.height=canvas.height;poseCtx=poseLayer.getContext('2d');
   alpha=document.createElement('canvas');alpha.width=canvas.width;alpha.height=canvas.height;
   const ac=alpha.getContext('2d',{willReadFrequently:true});ac.drawImage(mask,0,0,alpha.width,alpha.height);
   const pixels=ac.getImageData(0,0,alpha.width,alpha.height);
   for(let i=0;i<pixels.data.length;i+=4){
    pixels.data[i+3]=pixels.data[i];pixels.data[i]=pixels.data[i+1]=pixels.data[i+2]=255;
   }
   ac.putImageData(pixels,0,0);
   await Promise.all(Object.entries(poses.mouth).map(async([key,pose])=>{mouth[key]={...pose,img:await image(new URL(pose.file,base))}}));
   blinks=await Promise.all(poses.blink.map(async pose=>({...pose,img:await image(new URL(pose.file,base))})));
   await Promise.all(Object.entries(poses.expressions||{}).map(async([key,pose])=>{expressions[key]={...pose,img:await image(new URL(pose.file,base))}}));
   worker=new Worker(new URL('../avatar3d/lipsync-worker.js',base),{type:'module'});
   worker.onmessage=({data:p})=>{
    if(p.type==='ready'){workerReady=true;bridge();}
    if(p.type==='error'){lastError=p.message;status.textContent='Labios no disponibles';clear();}
    if(p.type==='cues'&&p.generation===generation){
     cues.push(...p.cues);cues.sort((a,b)=>a.at-b.at);if(cues.length>160)cues=cues.slice(-160);
    }
   };
   worker.onerror=()=>{workerReady=false;lastError='No se pudo iniciar el análisis de voz';clear();bridge()};
   ready=true;stage.classList.add('ready');bridge();start();
  }catch(error){lastError=error.message;status.textContent='No se pudo cargar el retrato animado';console.error(error)}
  finally{loading=false}
 }
 function drawPose(pose,opacity=1){if(!pose||opacity<=0)return;ctx.globalAlpha=opacity;ctx.drawImage(pose.img,...pose.rect);ctx.globalAlpha=1;}
 function frame(now){
  raf=0;if(!visible||!ready)return;
  if(now-lastDraw<1000/30){raf=requestAnimationFrame(frame);return;}
  const dt=Math.min((now-lastDraw)/1000,.10);lastDraw=now;
  const wall=Date.now(),state=zone.dataset.cyraState;
  let next=current;
  while(cues.length&&cues[0].at<=wall)next=cues.shift().name.replace('viseme_','');
  if(state!=='SPEAKING'||wall>end+120)next='rest';
  if(state==='SPEAKING'&&wall<=end+120&&next==='rest'&&rmsEnergy>0.04&&wall>=rmsAt&&(wall-rmsAt)<240)next=rmsEnergy>.14?'aa':'E';
  if(!mouth[next])next='rest';
  if(next!==current){previous=current;current=next;changed=now;}
  ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(source,0,0);
  // Blend all active pose weights, so rapid cues cannot restart a hard crossfade.
  poseCtx.clearRect(0,0,canvas.width,canvas.height);poseCtx.globalCompositeOperation='lighter';
  let totalWeight=0;
  for(const key of Object.keys(mouth)){
   const target=current===key?1:0;
   weights[key]=(weights[key]||0)+(target-(weights[key]||0))*(1-Math.exp(-dt*(target?28:20)));
   if(weights[key]<.002){weights[key]=0;continue;}
   totalWeight+=weights[key];
  }
  for(const key of Object.keys(mouth))if(weights[key]){poseCtx.globalAlpha=weights[key]/Math.max(1,totalWeight);poseCtx.drawImage(mouth[key].img,...mouth[key].rect);}
  poseCtx.globalAlpha=1;poseCtx.globalCompositeOperation='source-over';ctx.drawImage(poseLayer,0,0);
  for(const key of Object.keys(expressions)){
   const target=!reduced.matches?(key==='attentive'&&state==='LISTENING'?.28:key==='thinking'&&state==='THINKING'?.35:0):0;
   expressionWeights[key]=(expressionWeights[key]||0)+(target-(expressionWeights[key]||0))*(1-Math.exp(-dt*3));
   drawPose(expressions[key],expressionWeights[key]);
  }
  if(!reduced.matches){
   if(lastState==='SPEAKING'&&state==='LISTENING'&&blinkStarted<0)nextBlink=now+220+Math.random()*180;
   if(!nextBlink)nextBlink=now+2800+Math.random()*3200;
   if(now>=nextBlink&&blinkStarted<0)blinkStarted=now;
   if(blinkStarted>=0){
    const phase=(now-blinkStarted)/260;
    if(phase>=1){blinkStarted=-1;nextBlink=now+3200+Math.random()*4200;}
    else{
     const closure=phase<.35?Math.sin(phase/.35*Math.PI/2):Math.cos((phase-.35)/.65*Math.PI/2);
     const pos=Math.max(0,closure*blinks.length-1),lo=Math.floor(pos),fraction=pos-lo;
     drawPose(blinks[Math.min(lo,blinks.length-1)],Math.min(1,closure*blinks.length));
     drawPose(blinks[Math.min(lo+1,blinks.length-1)],fraction*Math.min(1,closure*blinks.length));
    }
   }
  }
  lastState=state;
  ctx.globalCompositeOperation='destination-in';ctx.drawImage(alpha,0,0);ctx.globalCompositeOperation='source-over';
  status.textContent=lastError?'Labios no disponibles':({MUTED:'En reposo',LISTENING:'Escuchando',THINKING:'Pensando',SPEAKING:'Hablando'}[state]||'Retrato animado');
  drawn++;raf=requestAnimationFrame(frame);
 }
 function start(){if(visible&&ready&&!raf)raf=requestAnimationFrame(frame)}
 function visibility(){
  visible=!document.hidden&&(studyMode()||(zone.classList.contains('anim-cyra-portrait')&&window.cyraPortraitModule?.allowed!==false));
  if(window.cyraPortraitModule?.allowed===false)status.textContent='Activá el módulo en Configuración';
  if(!visible){cancelAnimationFrame(raf);raf=0;clear();}
  else if(!ready)initialize();else start();
  if(zone.dataset.cyraState!=='SPEAKING')clear();
  bridge();
 }
 new MutationObserver(visibility).observe(zone,{attributes:true,attributeFilter:['class','data-cyra-state']});
 document.addEventListener('visibilitychange',visibility);window.addEventListener('pywebviewready',bridge);
 window.addEventListener('cyra-portrait-entitlement',visibility);
 window.addEventListener('cyra-realistic-study-entitlement',visibility);
 visibility();
})();
