(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const api = () => window.pywebview && window.pywebview.api;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const toast = (message, type='success') => typeof window.mostrarToast === 'function' ? window.mostrarToast(message, type) : console.log(message);
  let library=[], nearby=[], searchResults=[], current=null, currentPlace={}, youtubePlayer=null, youtubeApiPromise=null;
  let playerPosition=null, suppressRestoreClick=false;

  function card(item,saved){
    const location=[item.city,item.region,item.country].filter(Boolean).join(' · ')||(item.kind==='youtube'?'YouTube':'Señal online');
    const logo=item.favicon?`<img src="${esc(item.favicon)}" alt="">`:esc(item.kind==='radio'?'RAD':item.kind==='youtube'?'YT':'LIVE');
    const alreadySaved=saved||library.some(source=>String(source.url||'').replace(/\/$/,'')===String(item.url||'').replace(/\/$/,''));
    const saveAction=saved?'<button type="button" data-media-delete>Eliminar</button>':alreadySaved?'<button type="button" disabled>Guardada</button>':'<button type="button" data-media-save>+ Guardar</button>';
    return `<article class="cyra-media-card" data-id="${esc(item.id)}"><span class="cyra-media-card__logo">${logo}</span><div class="cyra-media-card__info"><strong title="${esc(item.name)}">${esc(item.name)}</strong><small>${esc(location)}</small><div class="cyra-media-card__actions"><button type="button" class="is-play" data-media-play>▶ Reproducir</button>${saveAction}</div></div></article>`;
  }
  function render(){
    const radios=library.filter(item=>item.kind==='radio'),tvs=library.filter(item=>item.kind!=='radio');
    $('mediaRadioCount').textContent=radios.length;$('mediaTvCount').textContent=tvs.length;
    $('mediaRadioList').innerHTML=radios.length?radios.map(x=>card(x,true)).join(''):'<div class="cyra-media-empty">Todavía no hay radios guardadas.<br>Descubra emisoras cercanas o agregue una URL de audio.</div>';
    $('mediaTvList').innerHTML=tvs.length?tvs.map(x=>card(x,true)).join(''):'<div class="cyra-media-empty">Todavía no hay canales de TV.<br>Agregue una señal de YouTube o streaming.</div>';
    $('mediaNearbyList').innerHTML=nearby.length?nearby.map(x=>card(x,false)).join(''):'<div class="cyra-media-empty">Pulse “Actualizar radios” para descubrir señales de su zona.</div>';
  }
  async function loadLibrary(){if(!api()?.media_get_library)return;const r=await api().media_get_library();if(r?.ok){library=r.sources||[];currentPlace=r.place||{};$('mediaLocationLabel').textContent=[currentPlace.city,currentPlace.region,currentPlace.country].filter(Boolean).join(' · ')||'Ubicación no configurada';render();}}
  async function loadNearby(force=false){const list=$('mediaNearbyList');list.innerHTML='<div class="cyra-media-empty">Localizando señales disponibles…</div>';const r=await api()?.media_discover_nearby?.(force);if(r?.ok){nearby=r.sources||[];render();}else list.innerHTML=`<div class="cyra-media-empty">${esc(r?.error||'No fue posible consultar radios cercanas.')}</div>`;}
  function externalSearches(query,kind){
    const place=[currentPlace.city,currentPlace.country].filter(Boolean).join(' '),term=[query,place].filter(Boolean).join(' ');
    const options=[];
    if(kind==='all'||kind==='youtube')options.push({label:'Buscar en YouTube',detail:'Canales, directos y programas',url:`https://www.youtube.com/results?search_query=${encodeURIComponent(term)}`});
    if(kind==='all'||kind==='stream')options.push({label:'Buscar streaming oficial',detail:'Transmisiones públicas en vivo',url:`https://www.google.com/search?q=${encodeURIComponent(`${term} streaming oficial en vivo`)}`});
    if(kind==='all'||kind==='youtube')options.push({label:'Buscar TV en vivo',detail:'Canales oficiales de televisión',url:`https://www.google.com/search?q=${encodeURIComponent(`${term} canal de TV oficial en vivo`)}`});
    return options;
  }
  function renderSearchShortcuts(query,kind,enabled=true){
    const host=$('mediaSearchShortcuts'),options=enabled?externalSearches(query,kind):[];
    host.classList.toggle('hidden',!options.length);
    host.innerHTML=options.map(item=>`<button type="button" data-media-search-url="${esc(item.url)}"><span>↗</span><b>${esc(item.label)}</b><small>${esc(item.detail)}</small></button>`).join('');
  }
  async function searchMedia(){
    const query=$('mediaSearchQuery').value.trim(),kind=$('mediaSearchKind').value,host=$('mediaSearchResults');
    if(query.length<2){host.innerHTML='<div class="cyra-media-empty">Escriba al menos dos caracteres.</div>';return;}
    host.innerHTML='<div class="cyra-media-empty">Buscando señales disponibles…</div>';renderSearchShortcuts(query,kind,kind!=='radio');
    const r=await api()?.media_search_sources?.(query,kind,30);
    if(r?.ok){searchResults=r.sources||[];currentPlace=r.place||currentPlace;host.innerHTML=searchResults.length?searchResults.map(item=>card(item,false)).join(''):`<div class="cyra-media-empty">No encontramos radios con “${esc(query)}”.<br>Pruebe otra palabra o use las búsquedas públicas de arriba.</div>`;}
    else{searchResults=[];host.innerHTML=`<div class="cyra-media-empty">${esc(r?.error||'No fue posible realizar la búsqueda.')}</div>`;}
  }
  function openHub(){$('mediaCenterOverlay').classList.remove('hidden');$('mediaCenterOverlay').setAttribute('aria-hidden','false');return loadLibrary();}
  function closeHub(){$('mediaCenterOverlay').classList.add('hidden');$('mediaCenterOverlay').setAttribute('aria-hidden','true');}

  function parseYoutube(url){
    try{const u=new URL(url);const list=u.searchParams.get('list')||'';let videoId=u.searchParams.get('v')||'';if(!videoId&&u.hostname.includes('youtu.be'))videoId=u.pathname.split('/').filter(Boolean)[0]||'';if(!videoId&&/\/(embed|shorts|live)\//.test(u.pathname))videoId=u.pathname.split('/').filter(Boolean).pop()||'';if(videoId&&!/^[A-Za-z0-9_-]{11}$/.test(videoId))videoId='';return{videoId,list};}catch(_){return{videoId:'',list:''};}
  }
  function ensureYoutubeApi(){
    if(window.YT?.Player)return Promise.resolve(window.YT);if(youtubeApiPromise)return youtubeApiPromise;
    youtubeApiPromise=new Promise((resolve,reject)=>{const previous=window.onYouTubeIframeAPIReady;const timer=setTimeout(()=>reject(new Error('YouTube no respondió a tiempo.')),12000);window.onYouTubeIframeAPIReady=()=>{clearTimeout(timer);try{if(typeof previous==='function')previous();}catch(_){}resolve(window.YT);};if(!document.querySelector('script[src="https://www.youtube.com/iframe_api"]')){const s=document.createElement('script');s.src='https://www.youtube.com/iframe_api';s.onerror=()=>{clearTimeout(timer);reject(new Error('No se pudo cargar YouTube.'));};document.head.appendChild(s);}});return youtubeApiPromise;
  }
  function destroyYoutubePlayer(){if(youtubePlayer?.destroy){try{youtubePlayer.destroy();}catch(_){}}youtubePlayer=null;}
  function showYoutubeFallback(item,code=0){
    const messages={2:'El enlace o identificador del video no es válido.',5:'Esta emisión no puede reproducirse con el reproductor HTML5.',100:'La emisión terminó, fue eliminada o es privada.',101:'El canal no permite reproducir esta emisión fuera de YouTube.',150:'El canal no permite reproducir esta emisión fuera de YouTube.',153:'YouTube no pudo identificar el origen del reproductor integrado.'};
    $('mediaPlayerContent').innerHTML=`<div class="cyra-media-fallback"><span>!</span><strong>No se puede insertar esta emisión</strong><p>${esc(messages[code]||'YouTube rechazó la reproducción integrada.')}</p><button type="button" id="mediaFallbackExternal">Abrir emisión en YouTube ↗</button></div>`;
    $('mediaFallbackExternal')?.addEventListener('click',()=>api()?.open_url_in_browser?.(item.url));
  }
  async function playYoutube(item){
    const parsed=parseYoutube(item.url);if(!parsed.videoId&&!parsed.list){showYoutubeFallback(item,2);return;}
    $('mediaPlayerContent').innerHTML='<div id="cyraYoutubeMount" class="cyra-youtube-mount"><span>Cargando YouTube…</span></div>';
    try{const YT=await ensureYoutubeApi();const playerVars={autoplay:1,rel:0,playsinline:1,enablejsapi:1};if(/^https?:\/\//i.test(location.origin))playerVars.origin=location.origin;if(parsed.list){playerVars.listType='playlist';playerVars.list=parsed.list;}
      youtubePlayer=new YT.Player('cyraYoutubeMount',{width:'100%',height:'100%',videoId:parsed.videoId||undefined,playerVars,events:{onReady:event=>{const frame=event.target.getIframe?.();frame?.setAttribute('referrerpolicy','strict-origin-when-cross-origin');try{event.target.playVideo();}catch(_){}},onError:event=>{destroyYoutubePlayer();showYoutubeFallback(item,Number(event.data)||0);},onAutoplayBlocked:()=>toast('Pulse reproducir: el sistema bloqueó el inicio automático.','error')}});
    }catch(_){destroyYoutubePlayer();showYoutubeFallback(item,153);}
  }
  function isDirectMedia(url){try{return /\.(m3u8|mp4|webm|ogg|ogv|m4v|mov|mp3|aac|m4a|wav)$/.test(new URL(url).pathname.toLowerCase());}catch(_){return false;}}
  function play(item){
    if(!item)return;current=item;destroyYoutubePlayer();const player=$('cyraMediaPlayer'),content=$('mediaPlayerContent');$('mediaPlayerTitle').textContent=item.name;$('mediaPlayerMiniTitle').textContent=item.name;$('mediaPlayerKind').textContent=(item.kind||'stream').toUpperCase();player.classList.remove('hidden','is-minimized','is-maximized');
    if(item.kind==='youtube')playYoutube(item);else if(item.kind==='radio')content.innerHTML=`<audio src="${esc(item.url)}" controls autoplay></audio>`;else if(isDirectMedia(item.url))content.innerHTML=`<video src="${esc(item.url)}" controls autoplay playsinline></video>`;else{content.innerHTML=`<iframe src="${esc(item.url)}" title="${esc(item.name)}" allow="autoplay; encrypted-media; picture-in-picture" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>`;toast('Si el sitio impide ser insertado, use el botón ↗ para abrirlo.');}
  }
  function placePlayer(player,left,top){
    const maxLeft=Math.max(0,window.innerWidth-player.offsetWidth),maxTop=Math.max(0,window.innerHeight-player.offsetHeight);
    const x=Math.max(0,Math.min(Number(left)||0,maxLeft)),y=Math.max(0,Math.min(Number(top)||0,maxTop));
    player.style.right='auto';player.style.bottom='auto';player.style.left=`${x}px`;player.style.top=`${y}px`;playerPosition={left:x,top:y};
  }
  function rememberPlayerPosition(player){const rect=player.getBoundingClientRect();playerPosition={left:rect.left,top:rect.top};}
  function restorePlayerPosition(player){
    requestAnimationFrame(()=>{if(playerPosition)placePlayer(player,playerPosition.left,playerPosition.top);else{player.style.left='';player.style.top='';player.style.right='22px';player.style.bottom='22px';}});
  }
  function makePlayerDraggable(){
    const player=$('cyraMediaPlayer'),header=player?.querySelector('header'),mini=$('mediaPlayerRestore');if(!player||!header||!mini)return;
    const bind=(surface,isMini)=>surface.addEventListener('pointerdown',event=>{
      if((event.pointerType==='mouse'&&event.button!==0)||player.classList.contains('is-maximized')||(!isMini&&event.target.closest('button')))return;
      const rect=player.getBoundingClientRect(),startX=event.clientX,startY=event.clientY,startLeft=rect.left,startTop=rect.top;let moved=false;
      player.style.right='auto';player.style.bottom='auto';player.style.left=`${startLeft}px`;player.style.top=`${startTop}px`;player.classList.add('is-dragging');surface.setPointerCapture?.(event.pointerId);event.preventDefault();
      const move=moveEvent=>{const dx=moveEvent.clientX-startX,dy=moveEvent.clientY-startY;if(Math.abs(dx)>3||Math.abs(dy)>3)moved=true;placePlayer(player,startLeft+dx,startTop+dy);};
      const end=endEvent=>{surface.removeEventListener('pointermove',move);surface.removeEventListener('pointerup',end);surface.removeEventListener('pointercancel',end);try{surface.releasePointerCapture?.(endEvent.pointerId);}catch(_){}player.classList.remove('is-dragging');rememberPlayerPosition(player);if(isMini&&moved){suppressRestoreClick=true;setTimeout(()=>{suppressRestoreClick=false;},350);}};
      surface.addEventListener('pointermove',move);surface.addEventListener('pointerup',end);surface.addEventListener('pointercancel',end);
    });
    bind(header,false);bind(mini,true);
    window.addEventListener('resize',()=>{if(!player.classList.contains('hidden')&&!player.classList.contains('is-maximized')){const rect=player.getBoundingClientRect();placePlayer(player,rect.left,rect.top);}});
  }
  function control(action,sourceId=''){
    const player=$('cyraMediaPlayer');if(action==='open'){openHub().then(()=>{if(sourceId)play(library.find(x=>String(x.id)===String(sourceId)));});return;}if(action==='close'){destroyYoutubePlayer();player.classList.add('hidden');$('mediaPlayerContent').innerHTML='';current=null;return;}if(action==='minimize'){if(!player.classList.contains('is-maximized'))rememberPlayerPosition(player);player.classList.add('is-minimized');player.classList.remove('is-maximized');restorePlayerPosition(player);return;}if(action==='restore'){const wasMaximized=player.classList.contains('is-maximized');player.classList.remove('is-minimized','is-maximized');if(wasMaximized)restorePlayerPosition(player);else requestAnimationFrame(()=>{const rect=player.getBoundingClientRect();placePlayer(player,rect.left,rect.top);});return;}if(action==='maximize'){if(!player.classList.contains('is-maximized'))rememberPlayerPosition(player);player.classList.remove('is-minimized');player.classList.add('is-maximized');player.style.left='';player.style.top='';player.style.right='';player.style.bottom='';return;}
    const media=player.querySelector('audio,video');if(media&&action==='pause')media.pause();if(media&&action==='resume')media.play().catch(()=>{});if(youtubePlayer&&action==='pause')try{youtubePlayer.pauseVideo();}catch(_){}if(youtubePlayer&&action==='resume')try{youtubePlayer.playVideo();}catch(_){}
  }
  window.cyraMediaControl=payload=>{const p=typeof payload==='string'?{action:payload}:payload||{};control(p.action||'open',p.sourceId||'');};
  function bindList(container,sourceFn,saved){container?.addEventListener('click',async e=>{const node=e.target.closest('.cyra-media-card');if(!node)return;const item=sourceFn().find(x=>String(x.id)===node.dataset.id);if(e.target.closest('[data-media-play]'))play(item);if(!saved&&e.target.closest('[data-media-save]')){const r=await api()?.media_add_source?.(item);if(r?.ok){toast('Señal agregada a su biblioteca.');await loadLibrary();if(container===$('mediaSearchResults'))searchMedia();}else toast(r?.error||'No se pudo guardar.','error');}if(saved&&e.target.closest('[data-media-delete]')){await api()?.media_delete_source?.(item.id);await loadLibrary();}});}
  function readFile(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.readAsDataURL(file);});}
  async function importFiles(files){const status=$('aiNotebookImportStatus'),source=$('aiNotebookSource').value;let count=0;status.textContent='Importando y convirtiendo contenido…';for(const file of files){try{const data=await readFile(file);const r=await api()?.obsidian_import_ai_notebook?.(data,file.name,source);if(r?.ok)count+=r.count||0;else toast(r?.error||`No se pudo importar ${file.name}`,'error');}catch(error){toast(String(error),'error');}}status.textContent=count?`${count} nota(s) incorporada(s) al Segundo Cerebro.`:'No se importaron notas.';if(count)toast(`${count} nota(s) importada(s) a Obsidian.`);}
  function init(){
    $('btnMediaCenter')?.addEventListener('click',openHub);$('btnCloseMediaCenter')?.addEventListener('click',closeHub);$('mediaCenterOverlay')?.addEventListener('click',e=>{if(e.target===$('mediaCenterOverlay'))closeHub();});document.querySelectorAll('[data-media-tab]').forEach(btn=>btn.addEventListener('click',()=>{document.querySelectorAll('[data-media-tab]').forEach(x=>x.classList.toggle('is-active',x===btn));document.querySelectorAll('[data-media-panel]').forEach(x=>x.classList.toggle('is-active',x.dataset.mediaPanel===btn.dataset.mediaTab));if(btn.dataset.mediaTab==='nearby'&&!nearby.length)loadNearby();}));
    document.querySelectorAll('[data-library-tab]').forEach(btn=>btn.addEventListener('click',()=>{document.querySelectorAll('[data-library-tab]').forEach(x=>x.classList.toggle('is-active',x===btn));document.querySelectorAll('[data-library-panel]').forEach(x=>x.classList.toggle('is-active',x.dataset.libraryPanel===btn.dataset.libraryTab));}));
    $('btnRefreshNearbyRadios')?.addEventListener('click',()=>loadNearby(true));$('btnExploreLocalYoutube')?.addEventListener('click',()=>{const place=[currentPlace.city,currentPlace.country].filter(Boolean).join(' ');api()?.open_url_in_browser?.(`https://www.youtube.com/results?search_query=${encodeURIComponent(`canales locales streaming en vivo ${place}`)}`);document.querySelector('[data-media-tab="add"]')?.click();});bindList($('mediaLibraryList'),()=>library,true);bindList($('mediaNearbyList'),()=>nearby,false);bindList($('mediaSearchResults'),()=>searchResults,false);
    $('mediaSearchForm')?.addEventListener('submit',e=>{e.preventDefault();searchMedia();});$('mediaSearchShortcuts')?.addEventListener('click',e=>{const button=e.target.closest('[data-media-search-url]');if(button)api()?.open_url_in_browser?.(button.dataset.mediaSearchUrl);});
    $('mediaAddForm')?.addEventListener('submit',async e=>{e.preventDefault();const source={name:$('mediaSourceName').value.trim(),kind:$('mediaSourceKind').value,url:$('mediaSourceUrl').value.trim()};const r=await api()?.media_add_source?.(source);if(r?.ok){e.target.reset();toast('Señal agregada.');await loadLibrary();document.querySelector('[data-media-tab="library"]').click();}else toast(r?.error||'No se pudo agregar.','error');});
    $('mediaPlayerExternal')?.addEventListener('click',()=>{if(current?.url)api()?.open_url_in_browser?.(current.url);});$('mediaPlayerMinimize')?.addEventListener('click',()=>control('minimize'));$('mediaPlayerMaximize')?.addEventListener('click',()=>control($('cyraMediaPlayer').classList.contains('is-maximized')?'restore':'maximize'));$('mediaPlayerClose')?.addEventListener('click',()=>control('close'));$('mediaPlayerRestore')?.addEventListener('click',event=>{if(suppressRestoreClick){suppressRestoreClick=false;event.preventDefault();return;}control('restore');});makePlayerDraggable();$('btnImportAiNotebook')?.addEventListener('click',()=>$('aiNotebookFiles')?.click());$('aiNotebookFiles')?.addEventListener('change',e=>{if(e.target.files?.length)importFiles([...e.target.files]);e.target.value='';});
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();
