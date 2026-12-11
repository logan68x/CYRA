/* ============================================================
   CYRA PIXEL OFFICE ENGINE — office.js
   Motor completo: tiles, sprites, animación, interacción
   Inspirado en Pixel Agents (pixel-art office visualizer)
   ============================================================ */

'use strict';

// ── CONSTANTES ───────────────────────────────────────────────
const T   = 32;   // tile size (px)
const COLS = 25;  // mapa: columnas
const ROWS = 15;  // mapa: filas

// IDs de tiles
const V=0,FL=1,CA=2,NW=3,IW=4,WN=5,DR=6,DK=7,
      BS=8,PL=9,EL=10,SF=11,TL=12,SR=13,WB=14,RC=15,SW=16;

// ── MAPAS DE PISOS ────────────────────────────────────────────
const FLOOR_MAPS = [
  // ── PISO 0: Lobby & Control Central ─────────────────────────
  [
    [V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V],
    [V,NW,NW,WN,NW,NW,NW,WN,NW,NW,NW,WN,NW,NW,WN,NW,NW,NW,WN,NW,NW,NW,NW,NW,V],
    [V,SW,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,SW,V],
    [V,SW,FL,DK,FL,FL,DK,FL,FL,FL,FL,FL,FL,FL,DK,FL,FL,DK,FL,FL,FL,FL,FL,SW,V],
    [V,SW,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,SW,V],
    [V,SW,FL,CA,CA,CA,CA,CA,FL,FL,FL,FL,FL,CA,CA,CA,CA,CA,CA,FL,FL,FL,FL,SW,V],
    [V,SW,FL,CA,SF,TL,SF,CA,FL,PL,FL,FL,PL,CA,SF,TL,SF,CA,CA,FL,FL,FL,FL,SW,V],
    [V,SW,FL,CA,CA,CA,CA,CA,FL,FL,FL,FL,FL,CA,CA,CA,CA,CA,CA,FL,FL,FL,FL,SW,V],
    [V,SW,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,SW,V],
    [V,SW,FL,DK,FL,FL,DK,FL,FL,FL,BS,FL,BS,FL,FL,DK,FL,FL,DK,FL,FL,FL,FL,SW,V],
    [V,SW,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,SW,V],
    [V,SW,FL,FL,RC,RC,RC,RC,RC,FL,FL,FL,FL,FL,FL,PL,FL,FL,PL,FL,FL,FL,FL,SW,V],
    [V,SW,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,FL,SW,V],
    [V,SW,DR,FL,FL,FL,FL,FL,FL,EL,EL,FL,FL,FL,FL,FL,FL,DR,FL,FL,FL,FL,FL,SW,V],
    [V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V],
  ],
  // ── PISO 1: Operaciones ─────────────────────────────────────
  [
    [V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V],
    [V,NW,NW,WN,NW,IW,NW,NW,WN,NW,IW,NW,NW,WN,IW,NW,NW,WN,NW,IW,NW,NW,NW,NW,V],
    [V,SW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,SW,V],
    [V,SW,DK,FL,DK,IW,DK,FL,DK,FL,IW,DK,FL,DK,IW,DK,FL,DK,FL,IW,DK,FL,DK,SW,V],
    [V,SW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,SW,V],
    [V,SW,CA,FL,CA,IW,CA,FL,CA,FL,IW,CA,FL,CA,IW,CA,FL,CA,FL,IW,CA,FL,CA,SW,V],
    [V,SW,CA,SF,CA,IW,CA,SF,CA,FL,IW,CA,SF,CA,IW,CA,SF,CA,FL,IW,CA,SF,CA,SW,V],
    [V,SW,CA,FL,CA,IW,CA,FL,CA,FL,IW,CA,FL,CA,IW,CA,FL,CA,FL,IW,CA,FL,CA,SW,V],
    [V,SW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,SW,V],
    [V,SW,DK,FL,DK,IW,DK,FL,DK,FL,IW,DK,FL,DK,IW,DK,FL,DK,FL,IW,DK,FL,DK,SW,V],
    [V,SW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,SW,V],
    [V,SW,PL,FL,PL,IW,PL,FL,PL,FL,IW,PL,FL,PL,IW,PL,FL,PL,FL,IW,PL,FL,PL,SW,V],
    [V,SW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,SW,V],
    [V,SW,DR,FL,FL,IW,FL,FL,EL,EL,IW,FL,FL,DR,IW,FL,DR,FL,FL,IW,FL,DR,FL,SW,V],
    [V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V],
  ],
  // ── PISO 2: Centro de Inteligencia ──────────────────────────
  [
    [V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V],
    [V,NW,NW,WN,NW,NW,NW,IW,NW,WN,NW,NW,IW,NW,NW,WN,NW,IW,NW,NW,WN,NW,NW,NW,V],
    [V,SW,SR,FL,FL,SR,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,FL,IW,SR,FL,FL,SR,FL,SW,V],
    [V,SW,FL,DK,FL,FL,DK,IW,DK,FL,DK,FL,IW,DK,FL,DK,FL,IW,FL,DK,FL,FL,DK,SW,V],
    [V,SW,SR,FL,FL,SR,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,FL,IW,SR,FL,FL,SR,FL,SW,V],
    [V,SW,FL,FL,CA,FL,FL,IW,FL,CA,FL,CA,IW,FL,CA,FL,FL,IW,FL,FL,CA,FL,FL,SW,V],
    [V,SW,WB,DK,CA,DK,WB,IW,DK,CA,DK,CA,IW,WB,CA,DK,WB,IW,WB,DK,CA,DK,WB,SW,V],
    [V,SW,FL,FL,CA,FL,FL,IW,FL,CA,FL,CA,IW,FL,CA,FL,FL,IW,FL,FL,CA,FL,FL,SW,V],
    [V,SW,SR,FL,FL,SR,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,FL,IW,SR,FL,FL,SR,FL,SW,V],
    [V,SW,FL,DK,FL,FL,DK,IW,DK,FL,DK,FL,IW,DK,FL,DK,FL,IW,FL,DK,FL,FL,DK,SW,V],
    [V,SW,SR,FL,FL,SR,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,FL,IW,SR,FL,FL,SR,FL,SW,V],
    [V,SW,BS,FL,BS,FL,BS,IW,BS,FL,BS,FL,IW,BS,FL,BS,FL,IW,BS,FL,BS,FL,BS,SW,V],
    [V,SW,FL,FL,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,FL,IW,FL,FL,FL,FL,FL,SW,V],
    [V,SW,DR,FL,FL,FL,FL,IW,EL,EL,FL,DR,IW,DR,FL,FL,FL,IW,DR,FL,FL,FL,DR,SW,V],
    [V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V,V],
  ],
];

// ── ZONAS INTERACTIVAS ────────────────────────────────────────
const OFFICE_ZONES = [
  // Piso 0 — Lobby
  { id:'chat',    floor:0, x:2, y:2, w:6, h:8,
    name:'Sala de Chat', icon:'💬',
    color:'#7c3aed', module:'chat',
    desc:'Centro de comunicación principal. Aquí CYRA procesa todas las conversaciones con IA, gestiona contexto y memoria de largo plazo.',
    stats:[
      { label:'Motor IA', value:'Gemini 2.5 Pro', cls:'ok' },
      { label:'Modelos', value:'7 disponibles', cls:'ok' },
      { label:'Memoria', value:'Activa', cls:'ok' },
    ],
    actions:[
      { label:'Abrir Chat', target:'chat', primary:true },
      { label:'Nueva Conversación', target:'new_chat', primary:false },
    ],
  },
  { id:'documents', floor:0, x:14, y:2, w:8, h:8,
    name:'Archivo de Documentos', icon:'📁',
    color:'#059669', module:'documents',
    desc:'Centro de creación y gestión de documentos. Genera PDF, Word, Excel y presentaciones profesionales con IA.',
    stats:[
      { label:'Formatos', value:'PDF / DOCX / XLSX', cls:'ok' },
      { label:'Estado', value:'Listo', cls:'ok' },
      { label:'Plantillas', value:'12 activas', cls:'ok' },
    ],
    actions:[
      { label:'Crear Documento', target:'document_creator', primary:true },
      { label:'Ver Archivos', target:'file_controller', primary:false },
    ],
  },
  { id:'reception', floor:0, x:4, y:10, w:7, h:4,
    name:'Recepción — Control de Voz', icon:'🎙️',
    color:'#d97706', module:'tts',
    desc:'Centro de control de voz de CYRA. Aquí se gestionan el Text-to-Speech con edge-tts y el reconocimiento de voz con Vosk offline.',
    stats:[
      { label:'TTS', value:'edge-tts (Kore)', cls:'ok' },
      { label:'STT', value:'Vosk Offline', cls:'ok' },
      { label:'Wake Word', value:'Activo', cls:'ok' },
    ],
    actions:[
      { label:'Toggle Voz', target:'toggle_tts', primary:true },
      { label:'Configurar Voz', target:'config_voice', primary:false },
    ],
  },

  // Piso 1 — Operaciones
  { id:'sales',    floor:1, x:1, y:1, w:4, h:13,
    name:'Centro de Ventas', icon:'💰',
    color:'#ef4444', module:'sales',
    desc:'Agente de ventas multi-canal. Coordina facturación ARCA/AFIP, gestión de pedidos, control de stock y soporte al cliente.',
    stats:[
      { label:'Orquestador', value:'Activo', cls:'ok' },
      { label:'Facturación', value:'ARCA/AFIP', cls:'ok' },
      { label:'Canales', value:'3 activos', cls:'ok' },
    ],
    actions:[
      { label:'Ver Panel Ventas', target:'sales_agent', primary:true },
      { label:'Generar Reporte', target:'sales_report', primary:false },
    ],
  },
  { id:'comms',   floor:1, x:5, y:1, w:5, h:13,
    name:'Comunicaciones', icon:'📡',
    color:'#0088cc', module:'comms',
    desc:'Hub de comunicaciones. Gestiona WhatsApp, Telegram y Gmail de forma autónoma con respuestas automáticas y clasificación de mensajes.',
    stats:[
      { label:'WhatsApp', value:'Conectado', cls:'ok' },
      { label:'Telegram', value:'Bot Activo', cls:'ok' },
      { label:'Gmail', value:'OAuth 2.0', cls:'ok' },
    ],
    actions:[
      { label:'Estado Canales', target:'unified_comms', primary:true },
      { label:'Bot Telegram', target:'telegram_bot', primary:false },
    ],
  },
  { id:'google',  floor:1, x:10, y:1, w:5, h:13,
    name:'Suite Google', icon:'🔵',
    color:'#ea4335', module:'google',
    desc:'Integración completa con Google Workspace. Gestión de Gmail, Calendar, Drive y Maps con autenticación OAuth 2.0.',
    stats:[
      { label:'Gmail', value:'Activo', cls:'ok' },
      { label:'Calendar', value:'Activo', cls:'ok' },
      { label:'Drive', value:'Sincronizado', cls:'ok' },
    ],
    actions:[
      { label:'Google Tools', target:'google_suite', primary:true },
      { label:'Ver Calendario', target:'google_calendar', primary:false },
    ],
  },
  { id:'employee', floor:1, x:15, y:1, w:8, h:13,
    name:'Empleado Digital', icon:'🤖',
    color:'#7c3aed', module:'employee',
    desc:'CYRA como Empleado Digital empresarial. Opera 24/7 atendiendo clientes, generando reportes y coordinando con Hermes Agent.',
    stats:[
      { label:'Estado', value:'Standby', cls:'warn' },
      { label:'Hermes Agent', value:'Offline', cls:'err' },
      { label:'Modo', value:'Desktop', cls:'ok' },
    ],
    actions:[
      { label:'Activar Empleado', target:'digital_employee', primary:true },
      { label:'Configurar Empresa', target:'empresa_config', primary:false },
    ],
  },

  { id:'marketing_adam', floor:1, x:6, y:2, w:4, h:5,
    name:'Oficina de Marketing (Adam)', icon:'📢',
    color:'#f59e0b', module:'marketing',
    desc:'Agente especialista en estrategia de marca, redacción publicitaria, creación de eslóganes y exportación de propuestas en Word (.docx).',
    stats:[
      { label:'Agente', value:'Adam', cls:'ok' },
      { label:'Modelo', value:'Ollama (qwen3:8b)', cls:'ok' },
      { label:'Exportación', value:'DOCX / Word', cls:'ok' },
    ],
    actions:[
      { label:'Pedir Eslóganes / Estrategia', target:'adam_marketing_chat', primary:true },
      { label:'Generar Propuesta Word (.docx)', target:'adam_generate_docx', primary:false },
    ],
  },
  { id:'security_bog', floor:2, x:2, y:5, w:5, h:5,
    name:'Oficina de Ciberseguridad (Bog)', icon:'🛡️',
    color:'#3b82f6', module:'security',
    desc:'Agente especialista en seguridad informática, pentesting, auditoría de código y generación de listas de verificación en formato Word (.docx).',
    stats:[
      { label:'Agente', value:'Bog', cls:'ok' },
      { label:'Modelo', value:'Llama-CPP / Local', cls:'ok' },
      { label:'Auditoría', value:'Zero Vulnerabilities', cls:'ok' },
    ],
    actions:[
      { label:'Solicitar Auditoría de Seguridad', target:'bog_security_chat', primary:true },
      { label:'Generar Checklist Word (.docx)', target:'bog_generate_docx', primary:false },
    ],
  },
  { id:'ai_lab',   floor:2, x:1, y:1, w:6, h:13,
    name:'Lab de Inteligencia Artificial', icon:'🧠',
    color:'#7c3aed', module:'ai',
    desc:'Laboratorio de modelos IA. Gestiona Gemini, Claude, GPT vía OpenRouter y los modelos Ollama locales (Qwen 35B, Coder, Reasoner).',
    stats:[
      { label:'Gemini Flash', value:'Online', cls:'ok' },
      { label:'Ollama 35B', value:'Local', cls:'ok' },
      { label:'OpenRouter', value:'Activo', cls:'ok' },
    ],
    actions:[
      { label:'Selector de Modelo', target:'model_selector', primary:true },
      { label:'Estado Ollama', target:'ollama_status', primary:false },
    ],
  },
  { id:'code_lab', floor:2, x:8, y:1, w:5, h:13,
    name:'Laboratorio de Código', icon:'⚡',
    color:'#10b981', module:'code',
    desc:'Centro de programación autónoma. Auto-programmer, análisis de código, git control y herramienta especializada Ollama Coder.',
    stats:[
      { label:'Auto-Programmer', value:'Listo', cls:'ok' },
      { label:'Ollama Coder', value:'qwen3-coder', cls:'ok' },
      { label:'Git Control', value:'Activo', cls:'ok' },
    ],
    actions:[
      { label:'Auto-Programmer', target:'auto_programmer', primary:true },
      { label:'Git Control', target:'git_control', primary:false },
    ],
  },
  { id:'memory',   floor:2, x:13, y:1, w:5, h:13,
    name:'Centro de Memoria', icon:'💾',
    color:'#f59e0b', module:'memory',
    desc:'Gestor central de memoria de CYRA. Almacena conversaciones, preferencias, memoria de largo plazo y configuraciones persistentes.',
    stats:[
      { label:'Memoria LT', value:'Activa', cls:'ok' },
      { label:'Conversaciones', value:'Historial', cls:'ok' },
      { label:'Config', value:'Persistente', cls:'ok' },
    ],
    actions:[
      { label:'Ver Memoria', target:'memory_manager', primary:true },
      { label:'Limpiar Historial', target:'clear_history', primary:false },
    ],
  },
  { id:'automation', floor:2, x:18, y:1, w:6, h:13,
    name:'Torre de Automatización', icon:'⚙️',
    color:'#ec4899', module:'automation',
    desc:'Centro de automatizaciones y tareas. Gestiona recordatorios, scheduler, motor de reglas, objetivos y automatizaciones proactivas.',
    stats:[
      { label:'Scheduler', value:'Corriendo', cls:'ok' },
      { label:'Reglas', value:'12 activas', cls:'ok' },
      { label:'Morning Brief', value:'06:30', cls:'ok' },
    ],
    actions:[
      { label:'Ver Automatizaciones', target:'automation_center', primary:true },
      { label:'Nueva Tarea', target:'new_task', primary:false },
    ],
  },
];

// ── PERSONAJES ────────────────────────────────────────────────
const CHARACTERS = [
  {
    id:'cyra', name:'CYRA', floor:0, tx:3, ty:3,
    state:'idle', facing:'down',
    px:0, py:0, // pixel position (set in init)
    animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#f5d5b8', hair:'#1a0a3a', body:'#7c3aed', legs:'#2d1a5e', shoes:'#1a0a2a',
  },
  {
    id:'sales', name:'Sales Agent', floor:1, tx:2, ty:3,
    state:'typing', facing:'down',
    px:0, py:0, animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#f5d5b8', hair:'#5c2a0a', body:'#ef4444', legs:'#2d1a1a', shoes:'#1a0a0a',
  },
  {
    id:'code',  name:'Code Agent', floor:2, tx:9, ty:6,
    state:'typing', facing:'down',
    px:0, py:0, animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#d4b896', hair:'#0a0a0a', body:'#10b981', legs:'#0f2d20', shoes:'#0a1a10',
  },
  {
    id:'hermes',name:'Hermes', floor:2, tx:20, ty:6,
    state:'idle', facing:'right',
    px:0, py:0, animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#f5d5b8', hair:'#f59e0b', body:'#ec4899', legs:'#2d1a2d', shoes:'#1a0a1a',
  },
  {
    id:'memory_agent', name:'Memory Bot', floor:2, tx:14, ty:3,
    state:'idle', facing:'down',
    px:0, py:0, animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#d4c5a0', hair:'#d97706', body:'#f59e0b', legs:'#3d2a0a', shoes:'#1a1204',
  },
  {
    id:'adam', name:'Adam (Marketing)', floor:1, tx:7, ty:3,
    state:'typing', facing:'down',
    px:0, py:0, animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#f5d5b8', hair:'#d97706', body:'#f59e0b', legs:'#3d2a0a', shoes:'#1a1204',
  },
  {
    id:'bog', name:'Bog (Ciberseguridad)', floor:2, tx:3, ty:6,
    state:'typing', facing:'down',
    px:0, py:0, animT:0,
    dialogText: null, dialogTimer: 0,
    skin:'#b8c5d4', hair:'#0f172a', body:'#2563eb', legs:'#1e293b', shoes:'#0f172a',
  },
];

// ── DIÁLOGOS DE PERSONAJES ────────────────────────────────────
const CHAR_DIALOGS = {
  cyra:   ['Sistemas listos.','Procesando...','¿En qué ayudo?','Análisis completo.','Ejecutando...'],
  sales:  ['Venta registrada!','Cliente atendido.','Stock actualizado.','Presupuesto listo.'],
  code:   ['Compilando...','Bug encontrado.','PR enviado.','Tests pasando ✓'],
  hermes: ['Hermes offline','Reconectando...','En espera...'],
  memory_agent: ['Memorizando...','Datos guardados.','Contexto cargado.'],
  adam:   ['¡Eslóganes creados!','Estrategia de branding lista.','Generando reporte Word (.docx)','Optimizando campaña.'],
  bog:    ['Auditoría completada.','Escaneando puertos...','Zero vulnerabilidades.','Generando reporte de seguridad .docx'],
};

// ── PARTÍCULAS ────────────────────────────────────────────────
let particles = [];
function spawnParticles(px, py, color, count=8) {
  for(let i=0;i<count;i++){
    particles.push({
      x: px + Math.random()*T,
      y: py + Math.random()*T,
      vx: (Math.random()-0.5)*2,
      vy: -(Math.random()*2+0.5),
      life: 1.0,
      decay: 0.02 + Math.random()*0.03,
      r: Math.random()*3+1,
      color,
    });
  }
}

// ── ESTADO ────────────────────────────────────────────────────
let state = {
  floor: 0,
  selectedZone: null,
  hoveredZone: null,
  mouseX: -1, mouseY: -1,  // tile coords
  canvasOffX: 0, canvasOffY: 0, // canvas position in window
  time: 0,
  animFrame: 0,
  lastAnimTick: 0,
  walking: {}, // char id → {path, step}
};

// ── CANVAS SETUP ──────────────────────────────────────────────
const canvas = document.getElementById('office-canvas');
const ctx    = canvas.getContext('2d');

function resizeCanvas() {
  const wrapper = document.getElementById('canvas-wrapper');
  const w = wrapper.clientWidth;
  const h = wrapper.clientHeight;
  const scaleX = Math.floor(w / (COLS * T));
  const scaleY = Math.floor(h / (ROWS * T));
  const scale  = Math.max(1, Math.min(scaleX, scaleY));
  canvas.width  = COLS * T;
  canvas.height = ROWS * T;
  canvas.style.width  = (COLS * T * scale) + 'px';
  canvas.style.height = (ROWS * T * scale) + 'px';
  // store offset for mouse coord conversion
  const rect = canvas.getBoundingClientRect();
  state.canvasOffX = rect.left;
  state.canvasOffY = rect.top;
  state.scale = scale;
}

// ── TILE RENDERER ─────────────────────────────────────────────
function drawTile(id, px, py, t) {
  const g = ctx;
  const hi = (state.hoveredZone && isInZone(px/T, py/T, state.hoveredZone));
  const sel= (state.selectedZone && isInZone(px/T, py/T, state.selectedZone));

  switch(id) {
    case V: // Void
      g.fillStyle = '#05050f';
      g.fillRect(px,py,T,T);
      break;

    case FL: { // Floor
      g.fillStyle = hi ? '#1e1e48' : (sel ? '#201a4a' : '#14143a');
      g.fillRect(px,py,T,T);
      g.strokeStyle = '#1e1e52';
      g.lineWidth = 0.5;
      g.strokeRect(px+0.5,py+0.5,T-1,T-1);
      // subtle diagonal pattern
      g.fillStyle = 'rgba(255,255,255,0.01)';
      g.fillRect(px,py,1,T);
      g.fillRect(px,py,T,1);
      break; }

    case CA: { // Carpet
      const cc = hi ? '#3a2070' : '#271555';
      g.fillStyle = cc;
      g.fillRect(px,py,T,T);
      g.fillStyle = 'rgba(168,85,247,0.15)';
      g.fillRect(px+3,py+3,T-6,T-6);
      g.fillStyle = 'rgba(168,85,247,0.08)';
      g.fillRect(px+8,py+8,T-16,T-16);
      break; }

    case NW: { // North wall
      g.fillStyle = '#0e1428';
      g.fillRect(px,py,T,T);
      // Brick lines
      for(let r=0;r<3;r++){
        g.strokeStyle = '#161e38';
        g.lineWidth=0.5;
        const yy=py+r*10+2;
        const off=(r%2===0)?0:T/2;
        g.beginPath();g.moveTo(px,yy);g.lineTo(px+T,yy);g.stroke();
        g.beginPath();g.moveTo(px+off,yy);g.lineTo(px+off,yy+10);g.stroke();
      }
      // Top edge highlight
      g.fillStyle = '#1a2450';
      g.fillRect(px,py,T,2);
      break; }

    case WN: { // Window
      g.fillStyle = '#0e1428';
      g.fillRect(px,py,T,T);
      // Window frame
      g.fillStyle = '#1a2a4a';
      g.fillRect(px+3,py+3,T-6,T-6);
      // Sky gradient
      const grd=g.createLinearGradient(0,py+4,0,py+T-4);
      grd.addColorStop(0,'#0a1a4a');
      grd.addColorStop(1,'#0d2a6a');
      g.fillStyle=grd;
      g.fillRect(px+4,py+4,T-8,T-8);
      // Stars
      g.fillStyle='rgba(255,255,255,0.6)';
      [[6,7],[12,10],[9,14],[3,12],[14,6]].forEach(([dx,dy])=>{
        g.fillRect(px+dx,py+dy,1,1);
      });
      // Window pane
      g.strokeStyle='rgba(100,150,255,0.2)';
      g.lineWidth=0.5;
      g.beginPath();g.moveTo(px+T/2,py+4);g.lineTo(px+T/2,py+T-4);g.stroke();
      g.beginPath();g.moveTo(px+4,py+T/2);g.lineTo(px+T-4,py+T/2);g.stroke();
      // Reflection
      g.fillStyle='rgba(255,255,255,0.06)';
      g.fillRect(px+5,py+5,3,T-12);
      break; }

    case IW: { // Inner wall / partition
      g.fillStyle = '#0e1428';
      g.fillRect(px,py,T,T);
      g.fillStyle = '#131c38';
      g.fillRect(px+T/2-1,py,2,T);
      g.fillStyle = '#1a2450';
      g.fillRect(px+T/2,py,1,T);
      break; }

    case SW: { // Side wall
      g.fillStyle = '#0a1020';
      g.fillRect(px,py,T,T);
      // Vertical stripe
      for(let i=0;i<4;i++){
        g.fillStyle = (i%2===0) ? '#0e1428' : '#121c38';
        g.fillRect(px+i*8,py,8,T);
      }
      g.fillStyle='rgba(100,100,255,0.04)';
      g.fillRect(px+T-2,py,2,T);
      break; }

    case DK: { // Desk + monitor
      // Desk body (wood)
      g.fillStyle = '#3a2214';
      g.fillRect(px+2,py+13,T-4,T-14);
      // Desk surface
      g.fillStyle = '#5c3520';
      g.fillRect(px+1,py+11,T-2,4);
      // Desk edge highlight
      g.fillStyle = '#7a4a2a';
      g.fillRect(px+1,py+11,T-2,1);
      // Legs
      g.fillStyle = '#2a1a0e';
      g.fillRect(px+3,py+25,3,T-25);
      g.fillRect(px+T-6,py+25,3,T-25);
      // Monitor stand
      g.fillStyle = '#1a1a2a';
      g.fillRect(px+13,py+8,4,5);
      // Monitor frame
      g.fillStyle = '#0a0a14';
      g.fillRect(px+7,py+0,T-14,10);
      // Screen
      const glowing = (t%120 < 60);
      const sc = glowing ? '#6d28d9' : '#1e1860';
      g.fillStyle = sc;
      g.fillRect(px+8,py+1,T-16,8);
      // Screen glow lines
      if(glowing){
        g.fillStyle='rgba(168,85,247,0.4)';
        g.fillRect(px+9,py+2,8,1);
        g.fillRect(px+9,py+4,12,1);
        g.fillRect(px+9,py+6,6,1);
      } else {
        g.fillStyle='rgba(100,100,200,0.3)';
        g.fillRect(px+9,py+2,6,1);
        g.fillRect(px+9,py+4,10,1);
        g.fillRect(px+9,py+6,4,1);
      }
      // Screen glow ambient
      g.fillStyle=`rgba(124,58,237,${glowing?0.1:0.04})`;
      g.fillRect(px,py,T,14);
      break; }

    case BS: { // Bookshelf
      g.fillStyle = '#2a1a0e';
      g.fillRect(px,py,T,T);
      // Shelf planks
      for(let i=0;i<3;i++){
        g.fillStyle = '#3a2a1a';
        g.fillRect(px+1,py+i*10+2,T-2,2);
        // Books
        const bcolors=['#7c3aed','#059669','#ef4444','#f59e0b','#0088cc','#ec4899'];
        let bx=px+2;
        while(bx<px+T-4){
          const bw=3+Math.floor(Math.random()*3);
          g.fillStyle=bcolors[(bx+i)%bcolors.length];
          g.fillRect(bx,py+i*10+4,bw,6);
          bx+=bw+1;
        }
      }
      break; }

    case PL: { // Plant
      // Pot
      g.fillStyle = '#7a3520';
      g.fillRect(px+9,py+20,12,8);
      g.fillStyle = '#5a2510';
      g.fillRect(px+10,py+19,10,2);
      // Stem
      g.fillStyle = '#0a3a14';
      g.fillRect(px+14,py+10,2,12);
      // Leaves (animated sway)
      const sw = Math.sin(t*0.03)*2;
      g.fillStyle = '#0a5a1a';
      g.fillRect(px+6+sw,py+6,8,8);
      g.fillRect(px+14-sw,py+4,8,8);
      g.fillStyle = '#0a7a20';
      g.fillRect(px+8+sw,py+2,8,8);
      g.fillRect(px+14,py+8,6,6);
      // Highlight
      g.fillStyle='rgba(0,200,50,0.2)';
      g.fillRect(px+8+sw,py+4,3,3);
      break; }

    case EL: { // Elevator
      g.fillStyle = '#0e1a2e';
      g.fillRect(px,py,T,T);
      // Door frame
      g.fillStyle = '#1a2a4a';
      g.fillRect(px+2,py+2,T-4,T-2);
      // Door panels (animated opening)
      const phase = Math.floor(t/60)%2===0 ? 0 : Math.min(8,((t%60)/60)*8);
      g.fillStyle='#0a1428';
      g.fillRect(px+3,py+3,T/2-4-phase,T-4);
      g.fillRect(px+T/2+phase,py+3,T/2-4-phase,T-4);
      // Center line
      g.fillStyle='#3a5a8a';
      g.fillRect(px+T/2-1,py+3,1,T-4);
      // Light bar top
      g.fillStyle = (t%60<30)?'#f59e0b':'rgba(245,158,11,0.3)';
      g.fillRect(px+4,py+3,T-8,2);
      // Floor indicator
      g.fillStyle='#f59e0b';
      g.fillStyle='#64748b';
      g.fillRect(px+9,py+T-8,T-18,4);
      break; }

    case SF: { // Sofa
      // Main cushion
      g.fillStyle = '#2a1a5e';
      g.fillRect(px+2,py+8,T-4,T-10);
      // Back
      g.fillStyle = '#1e1248';
      g.fillRect(px+2,py+4,T-4,6);
      // Cushion divider
      g.fillStyle = '#1a0e3a';
      g.fillRect(px+T/2-1,py+8,1,T-10);
      // Armrests
      g.fillStyle = '#1e1248';
      g.fillRect(px+0,py+6,3,T-6);
      g.fillRect(px+T-3,py+6,3,T-6);
      // Highlight
      g.fillStyle='rgba(124,58,237,0.15)';
      g.fillRect(px+3,py+9,T-6,2);
      break; }

    case TL: { // Coffee table
      g.fillStyle = '#3a2214';
      g.fillRect(px+4,py+10,T-8,T-12);
      // Table top
      g.fillStyle = '#5c3520';
      g.fillRect(px+3,py+8,T-6,4);
      // Items on table
      g.fillStyle = '#1a4731'; // plant
      g.fillRect(px+13,py+4,4,6);
      g.fillStyle = '#c0392b'; // cup
      g.fillRect(px+6,py+5,4,4);
      g.fillStyle = '#f5f5dc'; // papers
      g.fillRect(px+18,py+5,5,3);
      break; }

    case SR: { // Server rack
      g.fillStyle = '#0e1420';
      g.fillRect(px,py,T,T);
      // Rack frame
      g.fillStyle = '#1a2030';
      g.fillRect(px+2,py+1,T-4,T-2);
      // Units
      for(let i=0;i<5;i++){
        const uc=(i%2===0)?'#1e2a40':'#16203a';
        g.fillStyle=uc;
        g.fillRect(px+3,py+2+i*6,T-6,5);
        // LEDs
        const ledon=(t+i*15)%60<30;
        g.fillStyle=ledon?'#10b981':'#1a4a3a';
        g.fillRect(px+T-6,py+3+i*6,2,2);
        g.fillStyle=(t+i*20)%90<45?'#7c3aed':'#2a1a5e';
        g.fillRect(px+T-9,py+3+i*6,2,2);
      }
      // Front bar
      g.fillStyle='#2a3a50';
      g.fillRect(px+2,py,2,T);
      g.fillRect(px+T-4,py,2,T);
      break; }

    case WB: { // Whiteboard / big monitor
      g.fillStyle = '#0a1428';
      g.fillRect(px,py,T,T);
      // Screen frame
      g.fillStyle = '#0e1a38';
      g.fillRect(px+1,py+2,T-2,T-6);
      // Screen content
      g.fillStyle = '#0d0d30';
      g.fillRect(px+2,py+3,T-4,T-8);
      // Animated waveform
      const wave=Math.sin(t*0.05);
      g.strokeStyle='rgba(124,58,237,0.6)';
      g.lineWidth=1;
      g.beginPath();
      for(let xi=0;xi<T-4;xi++){
        const yy=py+T/2+Math.sin((xi*0.5)+t*0.05)*4*wave;
        xi===0?g.moveTo(px+2+xi,yy):g.lineTo(px+2+xi,yy);
      }
      g.stroke();
      // Stand
      g.fillStyle='#1a2030';
      g.fillRect(px+T/2-2,py+T-4,4,4);
      g.fillRect(px+T/2-5,py+T-2,10,2);
      break; }

    case RC: { // Reception counter
      g.fillStyle = '#1e3a5a';
      g.fillRect(px,py+4,T,T-4);
      // Counter top
      g.fillStyle = '#2a5070';
      g.fillRect(px,py+3,T,4);
      g.fillStyle = '#3a6080';
      g.fillRect(px,py+3,T,1);
      // Logo/sign
      g.fillStyle='rgba(124,58,237,0.5)';
      g.fillRect(px+6,py+7,T-12,3);
      // Keyboard on top
      g.fillStyle='#0a1428';
      g.fillRect(px+4,py+8,T-8,2);
      break; }

    case DR: { // Door
      g.fillStyle = '#14143a';
      g.fillRect(px,py,T,T);
      // Door frame
      g.fillStyle = '#1a1a4a';
      g.fillRect(px+2,py,T-4,T);
      // Door panel
      g.fillStyle = '#1e1e54';
      g.fillRect(px+4,py+2,T-8,T-2);
      // Panels
      g.fillStyle='rgba(100,100,200,0.1)';
      g.fillRect(px+5,py+3,T-10,T/2-4);
      g.fillRect(px+5,py+T/2,T-10,T/2-4);
      // Handle
      g.fillStyle='#f59e0b';
      g.fillRect(px+T-7,py+T/2-2,3,4);
      // Glow at base
      g.fillStyle='rgba(245,158,11,0.2)';
      g.fillRect(px,py+T-3,T,3);
      break; }

    default:
      g.fillStyle='#14143a';
      g.fillRect(px,py,T,T);
  }
}

// ── ZONE HELPERS ──────────────────────────────────────────────
function isInZone(tx, ty, zone) {
  return zone && zone.floor===state.floor &&
    tx >= zone.x && tx < zone.x+zone.w &&
    ty >= zone.y && ty < zone.y+zone.h;
}
function getZoneAtTile(tx, ty) {
  return OFFICE_ZONES.find(z =>
    z.floor===state.floor && tx>=z.x && tx<z.x+z.w && ty>=z.y && ty<z.y+z.h
  ) || null;
}

// ── ZONE OVERLAY ──────────────────────────────────────────────
function drawZoneOverlay(t) {
  for(const z of OFFICE_ZONES) {
    if(z.floor !== state.floor) continue;
    const px = z.x*T, py = z.y*T;
    const pw = z.w*T, ph = z.h*T;
    const isHov = (state.hoveredZone === z);
    const isSel = (state.selectedZone === z);

    // Fill overlay
    const hex = z.color;
    const alpha = isSel ? 0.18 : (isHov ? 0.12 : 0.06);
    ctx.fillStyle = hex + Math.round(alpha*255).toString(16).padStart(2,'0');
    ctx.fillRect(px, py, pw, ph);

    // Border
    const pulse = 0.5 + 0.5*Math.sin(t*0.04);
    const ba = isSel ? 0.9 : (isHov ? 0.8 : 0.3 + 0.2*pulse);
    ctx.strokeStyle = hex + Math.round(ba*255).toString(16).padStart(2,'0');
    ctx.lineWidth = isSel ? 2.5 : (isHov ? 2 : 1.5);
    ctx.strokeRect(px+0.5, py+0.5, pw-1, ph-1);

    // Zone label (only when hovered/selected or always for clarity)
    if(isHov || isSel || true) {
      const cx = px + pw/2;
      const cy = py + ph/2;
      ctx.save();
      ctx.globalAlpha = isHov ? 0.9 : (isSel ? 1.0 : 0.5);
      ctx.font = 'bold 11px "Share Tech Mono"';
      ctx.fillStyle = '#fff';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      // Icon
      ctx.font = '16px sans-serif';
      ctx.fillText(z.icon, cx, cy - 10);
      ctx.font = '9px "Share Tech Mono"';
      ctx.fillStyle = isHov||isSel ? '#fff' : 'rgba(255,255,255,0.6)';
      ctx.fillText(z.name, cx, cy + 8);
      ctx.restore();
    }

    // Selection glow corner markers
    if(isSel) {
      const ms = 6;
      ctx.strokeStyle = hex;
      ctx.lineWidth = 2;
      // TL
      ctx.beginPath();ctx.moveTo(px,py+ms);ctx.lineTo(px,py);ctx.lineTo(px+ms,py);ctx.stroke();
      // TR
      ctx.beginPath();ctx.moveTo(px+pw-ms,py);ctx.lineTo(px+pw,py);ctx.lineTo(px+pw,py+ms);ctx.stroke();
      // BL
      ctx.beginPath();ctx.moveTo(px,py+ph-ms);ctx.lineTo(px,py+ph);ctx.lineTo(px+ms,py+ph);ctx.stroke();
      // BR
      ctx.beginPath();ctx.moveTo(px+pw-ms,py+ph);ctx.lineTo(px+pw,py+ph);ctx.lineTo(px+pw,py+ph-ms);ctx.stroke();
    }
  }
}

// ── CHARACTER SPRITE RENDERER ─────────────────────────────────
function drawCharacter(char, t) {
  const px = char.tx * T;
  const py = char.ty * T;
  const at = char.animT;

  // Shadow
  ctx.fillStyle = 'rgba(0,0,0,0.35)';
  ctx.fillRect(px+8, py+26, 16, 4);

  // Walking leg animation
  let legL=0, legR=0, bodyBob=0;
  if(char.state==='walking'){
    legL = Math.sin(at*0.4)*4;
    legR = -legL;
    bodyBob = Math.abs(Math.sin(at*0.4))*1;
  } else if(char.state==='idle'){
    bodyBob = Math.sin(at*0.08)*0.8;
  }

  const by = Math.round(bodyBob);

  // Shoes
  ctx.fillStyle = char.shoes;
  ctx.fillRect(px+6, py+26-by+legL, 5, 4);
  ctx.fillRect(px+21, py+26-by+legR, 5, 4);

  // Legs
  ctx.fillStyle = char.legs;
  ctx.fillRect(px+7, py+18-by+legL/2, 4, 10);
  ctx.fillRect(px+21, py+18-by+legR/2, 4, 10);

  // Body
  ctx.fillStyle = char.body;
  ctx.fillRect(px+5, py+9-by, 22, 11);
  // Body highlight
  ctx.fillStyle='rgba(255,255,255,0.1)';
  ctx.fillRect(px+6, py+10-by, 20, 2);
  // Body shadow
  ctx.fillStyle='rgba(0,0,0,0.2)';
  ctx.fillRect(px+5, py+18-by, 22, 2);

  // Collar
  ctx.fillStyle='rgba(255,255,255,0.15)';
  ctx.fillRect(px+12, py+9-by, 8, 3);

  // Arms (typing animation)
  if(char.state==='typing'){
    const arm = Math.sin(at*0.5)*3;
    ctx.fillStyle = char.skin;
    ctx.fillRect(px+2, py+11-by+arm, 4, 6);
    ctx.fillRect(px+26, py+11-by-arm, 4, 6);
  } else {
    ctx.fillStyle = char.body;
    ctx.fillRect(px+2, py+10-by, 4, 10);
    ctx.fillRect(px+26, py+10-by, 4, 10);
  }

  // Head
  ctx.fillStyle = char.skin;
  ctx.fillRect(px+10, py+1-by, 12, 10);

  // Hair
  ctx.fillStyle = char.hair;
  ctx.fillRect(px+10, py+1-by, 12, 4);
  ctx.fillRect(px+10, py+1-by, 2, 7); // sideburn L
  ctx.fillRect(px+20, py+1-by, 2, 7); // sideburn R

  // Eyes
  const blink = (Math.floor(at/80)%15===0) && (at%15 < 3);
  if(!blink){
    ctx.fillStyle = '#1a0a00';
    ctx.fillRect(px+13, py+5-by, 2, 2);
    ctx.fillRect(px+17, py+5-by, 2, 2);
    // Eye shine
    ctx.fillStyle='rgba(255,255,255,0.7)';
    ctx.fillRect(px+13, py+5-by, 1, 1);
    ctx.fillRect(px+17, py+5-by, 1, 1);
  } else {
    ctx.fillStyle='#1a0a00';
    ctx.fillRect(px+13, py+6-by, 2, 1);
    ctx.fillRect(px+17, py+6-by, 2, 1);
  }

  // Typing hands near keyboard
  if(char.state==='typing'){
    const hb = Math.abs(Math.sin(at*0.6))*2;
    ctx.fillStyle = char.skin;
    ctx.fillRect(px+4, py+21-hb, 4, 3);
    ctx.fillRect(px+24, py+21+hb, 4, 3);
  }

  // Name tag above head
  ctx.font = '6px "Share Tech Mono"';
  ctx.fillStyle = 'rgba(255,255,255,0.8)';
  ctx.textAlign = 'center';
  ctx.fillText(char.name, px+T/2, py-2-by);

  // Dialog bubble
  if(char.dialogText && char.dialogTimer > 0){
    const bx = px + T/2 - 40;
    const by2 = py - 28 - by;
    ctx.fillStyle = 'rgba(10,10,30,0.92)';
    ctx.strokeStyle = char.body;
    ctx.lineWidth=1.5;
    ctx.beginPath();
    ctx.roundRect(bx, by2, 80, 18, 3);
    ctx.fill();ctx.stroke();
    // Arrow
    ctx.fillStyle='rgba(10,10,30,0.92)';
    ctx.beginPath();
    ctx.moveTo(px+T/2-4, by2+18);
    ctx.lineTo(px+T/2, by2+24);
    ctx.lineTo(px+T/2+4, by2+18);
    ctx.fill();
    ctx.strokeStyle=char.body;ctx.lineWidth=1;
    ctx.beginPath();
    ctx.moveTo(px+T/2-4, by2+18);
    ctx.lineTo(px+T/2, by2+24);
    ctx.lineTo(px+T/2+4, by2+18);
    ctx.stroke();
    // Text
    ctx.fillStyle='#e2e8f0';
    ctx.font='6px "Share Tech Mono"';
    ctx.textAlign='center';
    ctx.textBaseline='middle';
    ctx.fillText(char.dialogText, bx+40, by2+9);
    ctx.textBaseline='alphabetic';
  }
}

// ── PARTICLE RENDERER ─────────────────────────────────────────
function updateAndDrawParticles() {
  particles = particles.filter(p => p.life > 0);
  for(const p of particles){
    p.x += p.vx;
    p.y += p.vy;
    p.vy += 0.05; // gravity
    p.life -= p.decay;
    ctx.globalAlpha = p.life;
    ctx.fillStyle = p.color;
    ctx.fillRect(p.x, p.y, p.r, p.r);
  }
  ctx.globalAlpha = 1;
}

// ── AMBIENT GLOW ──────────────────────────────────────────────
function drawAmbientGlow(t) {
  // Draw soft colored glow for each zone on current floor
  for(const z of OFFICE_ZONES){
    if(z.floor !== state.floor) continue;
    const pulse = 0.3 + 0.1*Math.sin(t*0.02);
    const cx = (z.x + z.w/2)*T;
    const cy = (z.y + z.h/2)*T;
    const rad = Math.max(z.w, z.h)*T*0.5;
    const grd = ctx.createRadialGradient(cx,cy,0,cx,cy,rad);
    grd.addColorStop(0, z.color + Math.round(pulse*40).toString(16).padStart(2,'0'));
    grd.addColorStop(1, 'transparent');
    ctx.fillStyle = grd;
    ctx.fillRect(z.x*T, z.y*T, z.w*T, z.h*T);
  }
}

// ── FLOOR LABEL ───────────────────────────────────────────────
function drawFloorLabel() {
  const labels = [
    'PISO 1 — LOBBY & CONTROL',
    'PISO 2 — OPERACIONES',
    'PISO 3 — CENTRO DE INTELIGENCIA',
  ];
  const colors  = ['#7c3aed','#ef4444','#10b981'];
  ctx.save();
  ctx.font='bold 8px "Share Tech Mono"';
  ctx.fillStyle = colors[state.floor];
  ctx.globalAlpha=0.7;
  ctx.textAlign='right';
  ctx.fillText(labels[state.floor], COLS*T-6, ROWS*T-6);
  ctx.restore();
}

// ── MAIN RENDER ───────────────────────────────────────────────
function render(timestamp) {
  const t = timestamp || 0;
  state.time = t;

  // Animate sprites at 12fps
  if(t - state.lastAnimTick > 83){
    state.animFrame++;
    state.lastAnimTick = t;
    CHARACTERS.forEach(c => {
      c.animT++;
      if(c.dialogTimer > 0) c.dialogTimer--;
    });
  }

  ctx.clearRect(0, 0, canvas.width, canvas.height);

  // Draw tile map
  const map = FLOOR_MAPS[state.floor];
  for(let row=0; row<ROWS; row++){
    for(let col=0; col<COLS; col++){
      drawTile(map[row][col], col*T, row*T, state.animFrame);
    }
  }

  // Draw ambient glow (before overlay)
  ctx.save();
  ctx.globalCompositeOperation = 'screen';
  drawAmbientGlow(state.animFrame);
  ctx.restore();

  // Draw zone overlays
  drawZoneOverlay(state.animFrame);

  // Draw characters on this floor
  ctx.save();
  CHARACTERS.filter(c=>c.floor===state.floor).forEach(c=>{
    drawCharacter(c, state.animFrame);
  });
  ctx.restore();

  // Draw particles
  updateAndDrawParticles();

  // Floor label
  drawFloorLabel();

  // Hovered tile highlight
  if(state.mouseX>=0 && state.mouseY>=0){
    ctx.strokeStyle='rgba(255,255,255,0.15)';
    ctx.lineWidth=1;
    ctx.strokeRect(state.mouseX*T+0.5, state.mouseY*T+0.5, T-1, T-1);
  }

  requestAnimationFrame(render);
}

// ── INFO PANEL ────────────────────────────────────────────────
function openInfoPanel(zone) {
  state.selectedZone = zone;
  const panel  = document.getElementById('info-panel');
  const icon   = document.getElementById('info-icon');
  const title  = document.getElementById('info-title');
  const desc   = document.getElementById('info-description');
  const stats  = document.getElementById('info-stats');
  const acts   = document.getElementById('info-actions');

  icon.textContent  = zone.icon;
  icon.style.background = zone.color + '30';
  icon.style.border = `1px solid ${zone.color}80`;
  title.textContent = zone.name;
  title.style.color = zone.color;

  desc.textContent = zone.desc;

  stats.innerHTML = zone.stats.map(s=>`
    <div class="stat-row">
      <span class="stat-label">${s.label}</span>
      <span class="stat-value ${s.cls||''}">${s.value}</span>
    </div>
  `).join('');

  acts.innerHTML = zone.actions.map(a=>`
    <button class="action-btn ${a.primary?'primary':'secondary'}"
            data-target="${a.target}">
      ${a.primary?'▶ ':''}${a.label}
    </button>
  `).join('');

  // Action handlers
  acts.querySelectorAll('.action-btn').forEach(btn=>{
    btn.addEventListener('click', ()=>handleAction(btn.dataset.target, zone));
  });

  panel.classList.remove('hidden');
  spawnParticles(zone.x*T + zone.w*T/2, zone.y*T + zone.h*T/2, zone.color, 16);

  // Trigger character dialog
  const charOnFloor = CHARACTERS.filter(c=>c.floor===state.floor);
  if(charOnFloor.length>0){
    const c = charOnFloor[0];
    const dialogs = CHAR_DIALOGS[c.id] || ['...'];
    c.dialogText  = dialogs[Math.floor(Math.random()*dialogs.length)];
    c.dialogTimer = 120;
  }
}

function closeInfoPanel() {
  state.selectedZone = null;
  document.getElementById('info-panel').classList.add('hidden');
}

// ── ACTION HANDLER ────────────────────────────────────────────
function handleAction(target, zone) {
  const chatCommands = {
    'adam_marketing_chat': () => goToChat('Adam: Diseña 5 eslóganes y una estrategia de marketing para nuestro producto'),
    'adam_generate_docx':   () => goToChat('Adam: Genera una propuesta de marketing completa en formato Word (.docx)'),
    'bog_security_chat':   () => goToChat('Bog: Realiza una auditoría de ciberseguridad y evalúa vulnerabilidades'),
    'bog_generate_docx':     () => goToChat('Bog: Genera un checklist de ciberseguridad y políticas en formato Word (.docx)'),
    'chat':           () => goToChat(),
    'new_chat':       () => goToChat('nueva conversación'),
    'toggle_tts':     () => goToChat('toggle voz'),
    'document_creator': () => goToChat('crear documento'),
    'sales_agent':    () => goToChat('estado agente de ventas'),
    'telegram_bot':   () => goToChat('estado bot telegram'),
    'google_suite':   () => goToChat('google tools'),
    'digital_employee': () => goToChat('empleado digital status'),
    'model_selector': () => goToChat('cambiar modelo IA'),
    'auto_programmer': () => goToChat('auto programmer'),
    'memory_manager': () => goToChat('ver memoria'),
    'automation_center': () => goToChat('ver automatizaciones'),
  };
  if(chatCommands[target]) {
    chatCommands[target]();
  } else {
    goToChat(target);
  }
}

function goToChat(cmd) {
  try { localStorage.setItem('cyra_office_cmd', cmd||''); } catch(e){}
  if (window.history.length > 1) {
    window.history.back();
  } else {
    window.location.href = 'interfaz.html';
  }
}

// ── BACK BUTTON ───────────────────────────────────────────────
document.getElementById('btn-back').addEventListener('click', ()=>{
  if (window.history.length > 1) {
    window.history.back();
  } else {
    window.location.href = 'interfaz.html';
  }
});

// ── TOOLTIP ───────────────────────────────────────────────────
function showTooltip(zone, mx, my) {
  const tip = document.getElementById('tile-tooltip');
  document.getElementById('tooltip-name').textContent = zone.name;
  document.getElementById('tooltip-hint').textContent = '→ Clic para abrir';
  tip.style.left = (mx + 16) + 'px';
  tip.style.top  = Math.max(10, my - 30) + 'px';
  tip.classList.remove('hidden');
}
function hideTooltip() {
  document.getElementById('tile-tooltip').classList.add('hidden');
}

// ── MOUSE HANDLERS ────────────────────────────────────────────
canvas.addEventListener('mousemove', e => {
  const rect = canvas.getBoundingClientRect();
  const scaleX = canvas.width  / rect.width;
  const scaleY = canvas.height / rect.height;
  const cx = (e.clientX - rect.left) * scaleX;
  const cy = (e.clientY - rect.top)  * scaleY;
  const tx = Math.floor(cx / T);
  const ty = Math.floor(cy / T);
  state.mouseX = tx;
  state.mouseY = ty;

  const zone = getZoneAtTile(tx, ty);
  state.hoveredZone = zone;
  canvas.style.cursor = zone ? 'pointer' : 'default';

  document.getElementById('footer-coords').textContent =
    `x:${tx} y:${ty}`;

  if(zone) showTooltip(zone, e.clientX, e.clientY);
  else     hideTooltip();
});

canvas.addEventListener('mouseleave', () => {
  state.mouseX = -1; state.mouseY = -1;
  state.hoveredZone = null;
  hideTooltip();
});

canvas.addEventListener('click', e => {
  const rect = canvas.getBoundingClientRect();
  const scaleX = canvas.width  / rect.width;
  const scaleY = canvas.height / rect.height;
  const cx = (e.clientX - rect.left) * scaleX;
  const cy = (e.clientY - rect.top)  * scaleY;
  const tx = Math.floor(cx / T);
  const ty = Math.floor(cy / T);
  const zone = getZoneAtTile(tx, ty);
  if(zone) openInfoPanel(zone);
  else     closeInfoPanel();
});

// ── FLOOR NAVIGATION ──────────────────────────────────────────
function setFloor(floor) {
  if(floor === state.floor) return;
  state.floor = floor;
  state.selectedZone = null;
  state.hoveredZone  = null;
  closeInfoPanel();
  hideTooltip();

  const names = [
    'Piso 1 — Lobby & Control Central',
    'Piso 2 — Operaciones',
    'Piso 3 — Centro de Inteligencia',
  ];
  const indicators = ['▼','●','▲'];
  document.getElementById('floor-name').textContent = names[floor];
  document.getElementById('footer-floor').textContent = names[floor];
  document.getElementById('elevator-indicator').textContent = indicators[floor];

  document.querySelectorAll('.elevator-btn').forEach(btn=>{
    btn.classList.toggle('active', parseInt(btn.dataset.floor)===floor);
  });

  for(let r=1;r<ROWS-1;r++){
    if(FLOOR_MAPS[floor][r][9]===EL||FLOOR_MAPS[floor][r][10]===EL){
      spawnParticles(9*T, r*T, '#f59e0b', 12);
    }
  }
}

document.querySelectorAll('.elevator-btn').forEach(btn=>{
  btn.addEventListener('click', ()=> setFloor(parseInt(btn.dataset.floor)));
});

// ── CLOSE PANEL ───────────────────────────────────────────────
document.getElementById('info-close').addEventListener('click', closeInfoPanel);

// ── KEYBOARD ─────────────────────────────────────────────────
document.addEventListener('keydown', e=>{
  if(e.key==='Escape') closeInfoPanel();
  if(e.key==='1') setFloor(0);
  if(e.key==='2') setFloor(1);
  if(e.key==='3') setFloor(2);
});

// ── RANDOM DIALOGOS (each 5s) ────────────────────────────────
setInterval(()=>{
  const chars = CHARACTERS.filter(c=>c.floor===state.floor&&c.id!=='hermes');
  if(chars.length===0) return;
  const c = chars[Math.floor(Math.random()*chars.length)];
  if(c.dialogTimer > 0) return;
  const dlgs = CHAR_DIALOGS[c.id]||['...'];
  c.dialogText  = dlgs[Math.floor(Math.random()*dlgs.length)];
  c.dialogTimer = 90;
}, 5000);

// ── RESIZE ────────────────────────────────────────────────────
window.addEventListener('resize', ()=>{
  resizeCanvas();
});

// ── INIT ──────────────────────────────────────────────────────
function init(){
  resizeCanvas();
  const cyra = CHARACTERS.find(c=>c.id==='cyra');
  if(cyra){ cyra.dialogText='¡Bienvenido a CYRA HQ!'; cyra.dialogTimer=150; }
  requestAnimationFrame(render);
}

init();
