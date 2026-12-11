import { Processor } from './vendor/processor.mjs';
import { Training } from './vendor/training.mjs';
const names=['viseme_aa','viseme_E','viseme_I','viseme_O','viseme_U','viseme_PP','viseme_SS','viseme_TH','viseme_DD','viseme_FF','viseme_kk','viseme_nn','viseme_RR','viseme_CH','viseme_sil'];
let model,processor,rate=0,generation=-1,processed=0,lastEnd=0;
const ready=new Training().loadModel(new URL('./vendor/model-en-mixed.bin',import.meta.url))
 .then(result=>{model=result.model;postMessage({type:'ready'})})
 .catch(error=>{postMessage({type:'error',message:error.message});return null});
// Keep processing ordered even if several packets arrive while the model loads.
let chain=Promise.resolve();
onmessage=event=>{chain=chain.then(async()=>{
 await ready;if(!model)return;
 const p=event.data;
 if(!Number.isInteger(p.generation)||p.generation<generation)return;
 if(p.type==='reset'){generation=p.generation;processor=null;processed=0;lastEnd=0;postMessage({type:'reset',generation});return;}
 if(p.type!=='pcm'||typeof p.pcm!=='string'||p.pcm.length>128000||!Number.isFinite(p.startMs))return;
 if(![16000,22050,24000,44100,48000].includes(p.sampleRate))return;
 const bytes=atob(p.pcm);if(bytes.length%2)return;
 const samples=new Float32Array(bytes.length/2);
 for(let i=0;i<samples.length;i++){const n=bytes.charCodeAt(i*2)|(bytes.charCodeAt(i*2+1)<<8);samples[i]=(n>=32768?n-65536:n)/32768;}
 if(p.generation!==generation||p.sampleRate!==rate||Math.abs(p.startMs-lastEnd)>180){
  generation=p.generation;rate=p.sampleRate;processed=0;
  processor=new Processor({sampleRate:rate});processor.classifier.import({model,reset:true});
 }
 const cues=[];
 processor.worklet.port.postMessage=e=>{
  if(e.event==='viseme'||e.event==='ended')cues.push({
   at:p.startMs+(e.t-processed)*1000,name:e.event==='ended'?'viseme_sil':names[e.viseme],
  });
 };
 processor.process(samples);processed+=samples.length/rate;lastEnd=p.startMs+samples.length/rate*1000;
 postMessage({type:'cues',generation,cues,end:lastEnd});
}).catch(error=>postMessage({type:'error',message:error.message}));};
