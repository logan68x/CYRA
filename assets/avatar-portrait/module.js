/* Purchase/activation UI. The Python bridge validates the signed license. */
(()=>{
 const state=window.cyraPortraitModule={allowed:false,ready:false};
 const message=()=>document.getElementById('cyraPortraitModuleStatus');
 function render(s){
  const becameEnabled=!state.allowed&&s.enabled;
  state.allowed=!!s.enabled;state.ready=true;
  document.querySelectorAll('#cfgTheme option[value="cyra-portrait"],#cfgAnimation option[value="cyra-portrait"]').forEach(o=>{o.disabled=!state.allowed});
  if(state.allowed){
   for(const id of ['cfgTheme','cfgAnimation']){
    const el=document.getElementById(id);if(!el)continue;
    el.disabled=false;delete el.dataset.cyraPlanLocked;el.removeAttribute('aria-disabled');el.classList.remove('cyra-plan-locked');el.title='';
   }
  }
  const label=s.development_preview?'Vista de desarrollo activa':s.licensed?'Módulo activado':s.installed?'Módulo instalado · requiere activación':'Módulo no instalado';
  message().textContent=label+(s.error?' · '+s.error:'');
  document.getElementById('cyraPortraitBuyAR').disabled=!s.checkout_urls?.AR;
  document.getElementById('cyraPortraitBuyINTL').disabled=!s.checkout_urls?.INTL;
  document.getElementById('cyraPortraitPurchaseNote').textContent=s.purchase_available?'Después de comprar, activá la clave recibida en esta cuenta.':'US$10 · pago único. Los enlaces de cobro aún no están publicados.';
  window.dispatchEvent(new Event('cyra-portrait-entitlement'));
  if(becameEnabled&&window.pywebview?.api?.get_settings)window.pywebview.api.get_settings().then(cfg=>{
   if(cfg.cyra_theme==='cyra-portrait'||cfg.dashboard_animation==='cyra-portrait'){
    document.getElementById('cfgTheme').value=cfg.cyra_theme||'cyan';
    document.getElementById('cfgAnimation').value=cfg.dashboard_animation||'cyra-portrait';
    window.aplicarTemaYAnimacion?.(cfg.cyra_theme||'cyan',cfg.dashboard_animation||'cyra-portrait');
   }
  }).catch(()=>{});
 }
 async function refresh(){
  if(!window.pywebview?.api?.get_portrait_module_status)return;
  try{const s=await window.pywebview.api.get_portrait_module_status();if(s.ok)render(s);else message().textContent=s.error}
  catch{message().textContent='No se pudo comprobar la activación'}
 }
 window.refreshCyraPortraitModule=refresh;
 document.getElementById('cyraPortraitActivate').onclick=async()=>{
  const input=document.getElementById('cyraPortraitKey');const button=document.getElementById('cyraPortraitActivate');button.disabled=true;
  try{const s=await window.pywebview.api.activate_portrait_module(input.value.trim());if(s.ok){input.value='';render(s)}else message().textContent=s.error}
  catch{message().textContent='No se pudo activar el módulo'}finally{button.disabled=false}
 };
 document.getElementById('cyraPortraitRefresh').onclick=refresh;
 for(const [id,region] of [['cyraPortraitBuyAR','AR'],['cyraPortraitBuyINTL','INTL']])document.getElementById(id).onclick=async()=>{
  try{const r=await window.pywebview.api.open_portrait_module_purchase(region);if(!r.ok)message().textContent=r.error}
  catch{message().textContent='No se pudo abrir el enlace de compra'}
 };
 window.addEventListener('pywebviewready',refresh);refresh();
 const realMessage=()=>document.getElementById('cyraRealisticStatus');
 window.cyraRealisticStudy={allowed:false};
 function renderReal(s){
  window.cyraRealisticStudy.allowed=!!s.preview_available;
  const option=document.querySelector('#cfgAnimation option[value="cyra-relief-preview"]');
  if(option){option.disabled=!s.preview_available;option.hidden=!s.preview_available;}
  const controls=document.getElementById('cyraReliefControls');
  if(controls)controls.hidden=!s.preview_available;
  if(!s.preview_available&&document.getElementById('esferaZona')?.classList.contains('anim-cyra-relief-preview')){
   document.getElementById('cfgAnimation').value='cyra-6d';
   window.aplicarTemaYAnimacion?.('cyan','cyra-6d');
  }
  window.dispatchEvent(new Event('cyra-realistic-study-entitlement'));
  realMessage().textContent=(s.licensed?'Licencia registrada para esta cuenta. ':'')+
   'En desarrollo · modelo y visor pendientes · venta no publicada.'+(s.error?' '+s.error:'');
 }
 async function refreshReal(){
  if(!window.pywebview?.api?.get_realistic_module_status)return;
  try{const s=await window.pywebview.api.get_realistic_module_status();if(s.ok)renderReal(s);else realMessage().textContent=s.error}
  catch{realMessage().textContent='No se pudo comprobar la licencia de CYRA Realista.'}
 }
 const realActivate=document.getElementById('cyraRealisticActivate');
 if(realActivate){
  realActivate.onclick=async()=>{
   const input=document.getElementById('cyraRealisticKey');realActivate.disabled=true;
   try{const s=await window.pywebview.api.activate_realistic_module(input.value.trim());
    if(s.ok){input.value='';renderReal(s)}else realMessage().textContent=s.error;
   }catch{realMessage().textContent='No se pudo registrar la licencia.'}
   finally{realActivate.disabled=false}
  };
  document.getElementById('cyraRealisticRefresh').onclick=refreshReal;
  window.addEventListener('pywebviewready',refreshReal);refreshReal();
 }
})();
