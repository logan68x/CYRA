// ============ CYRA-HRZ - Solo interfaz (sin funcionalidades) ============
// Este archivo contiene unicamente comportamiento visual: toggles, abrir/cerrar
// modales, autoajuste del textarea y mostrar/ocultar contrasenas.
// No hace peticiones de red ni guarda datos.

document.addEventListener('DOMContentLoaded', () => {

  // ----- Pickup de comando desde CYRA HQ — Pixel Office -----
  try {
    const _officeCmd = localStorage.getItem('cyra_office_cmd');
    if (_officeCmd) {
      localStorage.removeItem('cyra_office_cmd');
      setTimeout(() => {
        const _inp = document.getElementById('userInput');
        const _btn = document.getElementById('sendBtn');
        if (_inp && _btn && _officeCmd.trim()) {
          _inp.value = _officeCmd.trim();
          _inp.dispatchEvent(new Event('input'));
          _btn.click();
        }
      }, 1000);
    }
  } catch(_e) {}

  // ----- Sidebar: expandir / contraer -----
  const sidebar = document.getElementById('sidebar');
  const btnExpand = document.getElementById('btnExpandSidebar');
  if (btnExpand && sidebar) {
    btnExpand.addEventListener('click', () => {
      const expanded = sidebar.classList.toggle('expanded');
      // Al expandir el "Historial cognitivo", recargar las conversaciones para
      // que nunca se muestre vacío tras salir y volver a entrar.
      if (expanded && typeof window.cargarConversaciones === 'function') {
        window.cargarConversaciones();
      }
    });
  }

  const btnMenuMobile = document.getElementById('toggleSidebarMobile');
  if (btnMenuMobile && sidebar) {
    btnMenuMobile.addEventListener('click', () => {
      const expanded = sidebar.classList.toggle('expanded');
      if (expanded && typeof window.cargarConversaciones === 'function') {
        window.cargarConversaciones();
      }
    });
  }

  // ----- Apertura de modales desde la sidebar / header -----
const aperturas = [
    { btn: 'btnGeneratedImagesSidebar', overlay: 'generatedImagesOverlay' },
    { btn: 'btnInstagramSidebar', overlay: 'instagramOverlay' },
    { btn: 'btnConfigIconSidebar', overlay: 'configOverlay' },
    { btn: 'btnHerramientasSidebar', overlay: 'herramientasOverlay' },
    // Telegram (btnTelegramIconSidebar) ahora abre el historial de conversación, no el modal.
    { btn: 'btnGoogle', overlay: 'googleOverlay' },
    { btn: 'btnSkills', overlay: 'skillsOverlay' },
    { btn: 'btnModoAcciones', overlay: 'accionesOverlay' },
    { btn: 'btnBorrarTodasChatsIcon', overlay: 'confirmModal' },
  ];
aperturas.forEach(({ btn, overlay }) => {
    const b = document.getElementById(btn);
    const o = document.getElementById(overlay);
    if (b && o) {
      b.addEventListener('click', () => o.classList.remove('hidden'));
    }
  });

  // ----- Panel HERRAMIENTAS DEL SISTEMA -----
  const herramientasOverlayEl = document.getElementById('herramientasOverlay');
  const herramientasGrid = document.getElementById('herramientasGrid');
  const herramientasStatus = document.getElementById('herramientasStatus');

  async function cargarHerramientas() {
    if (!herramientasGrid || !window.pywebview?.api?.system_tools_list) return;
    if (herramientasStatus) { herramientasStatus.textContent = 'Cargando herramientas…'; herramientasStatus.style.color = ''; }
    try {
      const res = await window.pywebview.api.system_tools_list();
      if (!res || !res.ok) {
        if (herramientasStatus) { herramientasStatus.textContent = res?.error || 'No se pudieron cargar las herramientas.'; herramientasStatus.style.color = '#f87171'; }
        return;
      }
      const tools = res.tools || [];
      herramientasGrid.innerHTML = '';
      tools.forEach(tool => {
        const card = document.createElement('article');
        card.className = 'cyra-tools-card';
        card.dataset.toolId = tool.id;
        const head = document.createElement('div');
        head.className = 'cyra-tools-card-head';
        const name = document.createElement('b'); name.textContent = tool.title || tool.id;
        const cat = document.createElement('small'); cat.textContent = (tool.category || 'SISTEMA').toUpperCase();
        head.append(name, cat);
        const desc = document.createElement('p'); desc.textContent = tool.desc || '';
        const foot = document.createElement('div');
        foot.className = 'cyra-tools-card-actions';
        const btnRun = document.createElement('button');
        btnRun.type = 'button';
        btnRun.className = 'cyra-tools-btn';
        btnRun.textContent = 'Ejecutar';
        if (tool.direct) {
          btnRun.addEventListener('click', () => ejecutarHerramienta(tool));
        } else {
          btnRun.disabled = true;
          btnRun.title = 'Solo ejecutable por CYRA desde el chat';
        }
        const btnAsk = document.createElement('button');
        btnAsk.type = 'button';
        btnAsk.className = 'cyra-tools-btn cyra-tools-btn--ask';
        btnAsk.textContent = 'Pedir a CYRA';
        btnAsk.addEventListener('click', event => pedirHerramientaACyra(tool, event));
        foot.append(btnRun, btnAsk);
        card.append(head, desc, foot);
        herramientasGrid.appendChild(card);
      });
      if (herramientasStatus) {
        herramientasStatus.textContent = (res.contador || tools.length) + ' herramientas disponibles';
        herramientasStatus.style.color = '#4ade80';
      }
    } catch (e) {
      if (herramientasStatus) { herramientasStatus.textContent = e.message; herramientasStatus.style.color = '#f87171'; }
    }
  }

  async function ejecutarHerramienta(tool) {
    if (!window.pywebview?.api?.run_system_tool) return;
    if (herramientasStatus) { herramientasStatus.textContent = 'Ejecutando ' + (tool.title || tool.id) + '…'; herramientasStatus.style.color = ''; }
    try {
      const res = await window.pywebview.api.run_system_tool(tool.id);
      if (res && res.ok) {
        if (herramientasStatus) {
          herramientasStatus.textContent = (res.result || res.resultado || 'Hecho') + (res.solicitado ? ' · CYRA recibirá la solicitud' : '');
          herramientasStatus.style.color = '#4ade80';
        }
      } else {
        if (herramientasStatus) { herramientasStatus.textContent = res?.error || 'No se pudo ejecutar.'; herramientasStatus.style.color = '#f87171'; }
      }
    } catch (e) {
      if (herramientasStatus) { herramientasStatus.textContent = e.message; herramientasStatus.style.color = '#f87171'; }
    }
  }

  function pedirHerramientaACyra(tool, event) {
    const input = document.getElementById('userInput');
    const prompt = tool.prompt || ('Ejecutá la herramienta de sistema "' + (tool.title || tool.id) + '" y contame el resultado.');
    if (input) {
      input.value = prompt;
      input.focus();
    }
    if (typeof activarModoChat === 'function') activarModoChat();
    if (herramientasOverlayEl) herramientasOverlayEl.classList.add('hidden');
    setTimeout(() => {
      if (typeof enviarMensaje === 'function') enviarMensaje(event, {trigger:'tool_shortcut'});
      else if (input) input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    }, 350);
  }

  const btnRefreshTools = document.getElementById('btnRefreshTools');
  if (btnRefreshTools) btnRefreshTools.addEventListener('click', cargarHerramientas);

  if (herramientasOverlayEl) {
    const toolsObserver = new MutationObserver((mutations) => {
      mutations.forEach(m => {
        if (m.attributeName === 'class' && !herramientasOverlayEl.classList.contains('hidden')) {
          cargarHerramientas();
        }
      });
    });
    toolsObserver.observe(herramientasOverlayEl, { attributes: true });
  }

  // ----- TOML & AGENTES CONFIGURATION -----
  const btnLoadToml = document.getElementById('btnLoadConfigToml');
  const btnSaveToml = document.getElementById('btnSaveConfigToml');
  const msgToml     = document.getElementById('configTomlMsg');

  async function loadConfigTomlUI() {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.get_config_toml) {
      try {
        const res = await window.pywebview.api.get_config_toml();
        if (res && res.ok && res.config) {
          const cfg = res.config;
          const defModel = document.getElementById('cfgTomlDefaultModel');
          const defProv  = document.getElementById('cfgTomlDefaultProvider');
          if (defModel) defModel.value = cfg.model || '';
          if (defProv)  defProv.value = cfg.provider || 'Ollama';
          
          if (cfg.agents) {
            if (cfg.agents.adam) {
              const m = document.getElementById('cfgAgentAdamModel');
              const p = document.getElementById('cfgAgentAdamPrompt');
              if (m) m.value = cfg.agents.adam.model || '';
              if (p) p.value = cfg.agents.adam.prompt || '';
            }
            if (cfg.agents.bog) {
              const m = document.getElementById('cfgAgentBogModel');
              const p = document.getElementById('cfgAgentBogPrompt');
              if (m) m.value = cfg.agents.bog.model || '';
              if (p) p.value = cfg.agents.bog.prompt || '';
            }
          }
          if (msgToml) msgToml.textContent = '✅ config.toml cargado desde ~/.codex/config.toml';
        }
      } catch (e) {
        if (msgToml) msgToml.textContent = '❌ Error cargando config.toml: ' + e;
      }
    }
  }

  async function saveConfigTomlUI() {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.save_config_toml) {
      try {
        const adamM = document.getElementById('cfgAgentAdamModel');
        const adamP = document.getElementById('cfgAgentAdamPrompt');
        const bogM  = document.getElementById('cfgAgentBogModel');
        const bogP  = document.getElementById('cfgAgentBogPrompt');
        const defM  = document.getElementById('cfgTomlDefaultModel');
        const defP  = document.getElementById('cfgTomlDefaultProvider');

        const data = {
          model: defM ? defM.value.trim() : 'aratan/qwen3.7-abliterated-35b-q4:latest',
          provider: defP ? defP.value : 'Ollama',
          agents: {
            cyra: { name: 'CYRA Core', role: 'Coordinadora General', provider: 'Ollama', model: 'qwen3.7-35b', prompt: 'Eres CYRA.' },
            adam: {
              name: 'Adam',
              role: 'Experto en Marketing y Eslóganes',
              provider: 'Ollama',
              model: adamM ? adamM.value.trim() : 'qwen3:8b',
              prompt: adamP ? adamP.value.trim() : 'Eres Adam, experto en marketing.'
            },
            bog: {
              name: 'Bog',
              role: 'Especialista en Ciberseguridad',
              provider: 'Llama-CPP',
              model: bogM ? bogM.value.trim() : 'llama3.2:3b',
              prompt: bogP ? bogP.value.trim() : 'Eres Bog, especialista en ciberseguridad.'
            }
          },
          model_providers: [
            { name: 'Ollama', url: 'http://localhost:11434', api_key: '', format: 'openai' },
            { name: 'Llama-CPP', url: 'http://localhost:8080', api_key: '', format: 'openai' }
          ]
        };
        const res = await window.pywebview.api.save_config_toml(data);
        if (res && res.ok) {
          if (msgToml) msgToml.textContent = '✅ Guardado exitosamente en ~/.codex/config.toml';
        } else {
          if (msgToml) msgToml.textContent = '❌ Error al guardar config.toml';
        }
      } catch(e) {
        if (msgToml) msgToml.textContent = '❌ Error: ' + e;
      }
    }
  }

  if (btnLoadToml) btnLoadToml.addEventListener('click', loadConfigTomlUI);
  if (btnSaveToml) btnSaveToml.addEventListener('click', saveConfigTomlUI);
  setTimeout(loadConfigTomlUI, 800);

  // ----- Cierre de modales (X, botones data-close, click fuera, ESC) -----
  document.querySelectorAll('[data-close]').forEach(btn => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-close');
      const o = document.getElementById(id);
      if (o) o.classList.add('hidden');
    });
  });

  document.querySelectorAll('.overlay').forEach(overlay => {
    overlay.addEventListener('click', e => {
      if (e.target === overlay) overlay.classList.add('hidden');
    });
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      document.querySelectorAll('.overlay:not(.hidden)').forEach(o => o.classList.add('hidden'));
    }
  });

  // ----- Switch TTS (encendido / apagado visual) -----
  const ttsToggle = document.getElementById('ttsToggle');
  if (ttsToggle) {
    ttsToggle.addEventListener('click', () => ttsToggle.classList.toggle('activo'));
  }

  // ----- Boton busqueda web (estado activo visual) -----
  const btnWeb = document.getElementById('btnBusquedaWeb');
  if (btnWeb) {
    btnWeb.addEventListener('click', () => btnWeb.classList.toggle('activo'));
  }

  // ----- Boton charla por voz (estado activo visual) -----
  const btnCharla = document.getElementById('voiceCharlaBtn');
  if (btnCharla) {
    btnCharla.addEventListener('click', () => btnCharla.classList.toggle('activo'));
  }

  // ----- Boton voz (rec visual) -----
  const btnVoz = document.getElementById('voiceBtn');
  if (btnVoz) {
    btnVoz.addEventListener('click', () => btnVoz.classList.toggle('recording'));
  }

  // ----- Autoajuste del textarea -----
  const userInput = document.getElementById('userInput');
  if (userInput) {
    userInput.addEventListener('input', () => {
      userInput.style.height = 'auto';
      userInput.style.height = Math.min(userInput.scrollHeight, 140) + 'px';
    });
  }

  // ----- Mostrar / ocultar contrasenas en los campos con icono ojo -----
  document.querySelectorAll('.btn-toggle-ojo').forEach(btn => {
    btn.addEventListener('click', () => {
      const wrap = btn.closest('.campo-token-con-ojo');
      if (!wrap) return;
      const input = wrap.querySelector('input');
      const ojoVer = btn.querySelector('.icono-ojo-ver');
      const ojoOcultar = btn.querySelector('.icono-ojo-ocultar');
      if (!input) return;
      const visible = input.type === 'text';
      input.type = visible ? 'password' : 'text';
      if (ojoVer) ojoVer.classList.toggle('hidden', !visible);
      if (ojoOcultar) ojoOcultar.classList.toggle('hidden', visible);
    });
  });

  // ----- Filtrado visual de la lista de skills -----
  const buscadorSkills = document.getElementById('busquedaSkills');
  if (buscadorSkills) {
    buscadorSkills.addEventListener('input', () => {
      const q = buscadorSkills.value.toLowerCase().trim();
      document.querySelectorAll('#skillsLista .skill-item').forEach(item => {
        const nombre = (item.dataset.skillName || '').toLowerCase();
        item.style.display = nombre.includes(q) ? '' : 'none';
      });
    });
  }

  // ----- Click en items de conversacion para resaltar el activo -----
  document.querySelectorAll('#conversacionesLista .conversacion-item').forEach(item => {
    item.addEventListener('click', e => {
      if (e.target.closest('.btn-accion-conversacion')) return;
      document.querySelectorAll('#conversacionesLista .conversacion-item').forEach(i => i.classList.remove('active'));
      item.classList.add('active');
    });
  });
});

// ============ Tareas (gestión: crear, listar, completar, eliminar) ============
document.addEventListener('DOMContentLoaded', () => {
  const tareasOverlay = document.getElementById('tareasOverlay');
  const btnTareas = document.getElementById('btnTareasSidebar');

  function _escapeHtml(str) {
    return String(str || '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[c]);
  }

  function _formatearHora12h(hora) {
    // 'HH:MM' (24h) -> '9:20 pm'
    const m = /^(\d{1,2}):(\d{2})/.exec(hora || '');
    if (!m) return hora;
    let h = parseInt(m[1], 10);
    const min = m[2];
    const suf = h < 12 ? 'am' : 'pm';
    h = h % 12; if (h === 0) h = 12;
    return min === '00' ? (h + ' ' + suf) : (h + ':' + min + ' ' + suf);
  }

  function _formatearCuandoTarea(fecha, hora) {
    const partes = [];
    if (fecha) {
      try {
        const d = new Date(fecha + 'T00:00:00');
        // Si la fecha no es válida, mostrar el texto crudo sin romper la interfaz.
        if (isNaN(d.getTime())) {
          partes.push(fecha);
          if (hora) partes.push(_formatearHora12h(hora));
          return partes.join(' · ');
        }
        const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
        const diff = Math.round((d - hoy) / 86400000);
        // Fecha completa: "domingo, 28 de junio"
        const fechaLarga = d.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' });
        // Etiqueta relativa
        let etiqueta = '';
        if (diff === 0) etiqueta = 'Hoy';
        else if (diff === 1) etiqueta = 'Mañana';
        else if (diff === -1) etiqueta = 'Ayer';
        else if (diff >= 2 && diff <= 7) etiqueta = 'Próximo';
        if (etiqueta && diff >= 2 && diff <= 7) {
          // "Próximo jueves, 2 de julio"
          partes.push(etiqueta + ' ' + fechaLarga);
        } else if (etiqueta) {
          // "Hoy · domingo, 28 de junio"
          partes.push(etiqueta + ' · ' + fechaLarga);
        } else {
          partes.push(fechaLarga);
        }
      } catch (e) { partes.push(fecha); }
    }
    if (hora) partes.push(_formatearHora12h(hora));
    return partes.join(' · ');
  }

  // ----- Cambio de pestañas (Crear tarea / Mis tareas) -----
  function activarTab(nombre) {
    document.querySelectorAll('.tareas-tab').forEach(t => {
      t.classList.toggle('activa', t.dataset.tab === nombre);
    });
    document.querySelectorAll('.tareas-panel').forEach(p => {
      p.classList.toggle('activa', p.dataset.panel === nombre);
    });
    if (nombre === 'lista') recargarTareas();
  }
  document.querySelectorAll('.tareas-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      // Al ir manualmente a "Crear tarea", limpiar cualquier edición en curso
      if (tab.dataset.tab === 'crear' && typeof _resetFormularioTarea === 'function') {
        _resetFormularioTarea();
      }
      activarTab(tab.dataset.tab);
    });
  });

  async function recargarTareas() {
    const cont = document.getElementById('tareasLista');
    if (!cont || !window.pywebview || !window.pywebview.api) return;
    try {
      const res = await window.pywebview.api.tareas_list();
      if (!res || !res.ok) { cont.innerHTML = '<div style="font-size:13px;color:var(--text-muted);">No se pudieron cargar las tareas.</div>'; return; }
      const items = (res.tareas || []).filter(t => !t.done);
      if (!items.length) {
        cont.innerHTML = '<div style="font-size:13px;color:var(--text-muted);">No tienes tareas pendientes.</div>';
        return;
      }
      cont.innerHTML = '';
      items.forEach(t => {
        const cuando = _formatearCuandoTarea(t.date, t.time);
        const row = document.createElement('div');
        row.className = 'tarea-item';
        row.innerHTML =
          '<div style="flex:1;min-width:0;">' +
            '<div style="font-size:14px;color:var(--text);overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">' + _escapeHtml(t.description) + '</div>' +
            (cuando ? '<div style="font-size:12px;color:var(--text-muted);margin-top:2px;">' + _escapeHtml(cuando) + '</div>' : '') +
          '</div>' +
          '<button class="tarea-btn tarea-edit" title="Editar" style="color:#60a5fa;">' +
            '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>' +
          '</button>' +
          '<button class="tarea-btn tarea-done" title="Completar" style="color:#22c55e;">' +
            '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>' +
          '</button>' +
          '<button class="tarea-btn tarea-del" title="Eliminar" style="color:#ef4444;">' +
            '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6m3 0V4a2 2 0 012-2h4a2 2 0 012 2v2"/></svg>' +
          '</button>';
        row.querySelector('.tarea-edit').addEventListener('click', () => abrirEdicion(t));
        row.querySelector('.tarea-done').addEventListener('click', () => {
          const confirmar = window._mostrarConfirmacion;
          const accion = async () => {
            const r = await window.pywebview.api.tareas_complete(t.id);
            recargarTareas();
            if (window.mostrarToast) {
              const ok = r && r.ok;
              window.mostrarToast(
                ok ? '"' + t.description + '"' : (r && r.error) || 'No se pudo completar',
                ok ? 'success' : 'error',
                ok ? 'Tarea completada' : 'Error'
              );
            }
          };
          if (confirmar) {
            confirmar('¿Completar esta tarea?', '"' + t.description + '"', accion,
              { okText: 'Completar', okColor: '#16a34a' });
          } else {
            accion();
          }
        });
        row.querySelector('.tarea-del').addEventListener('click', () => {
          const confirmar = window._mostrarConfirmacion;
          const accion = async () => {
            const r = await window.pywebview.api.tareas_delete(t.id);
            recargarTareas();
            if (window.mostrarToast) {
              const ok = r && r.ok;
              window.mostrarToast(
                ok ? '"' + t.description + '"' : (r && r.error) || 'No se pudo eliminar',
                ok ? 'success' : 'error',
                ok ? 'Tarea eliminada' : 'Error'
              );
            }
          };
          if (confirmar) {
            confirmar('¿Eliminar esta tarea?', '"' + t.description + '" se eliminará de forma permanente.', accion,
              { okText: 'Eliminar', okColor: '#dc2626' });
          } else {
            accion();
          }
        });
        cont.appendChild(row);
      });
    } catch (e) {
      cont.innerHTML = '<div style="font-size:13px;color:var(--text-muted);">Error al cargar tareas.</div>';
    }
  }
  // Exponer para que el backend pueda refrescar la lista tras comandos de voz
  window.recargarTareas = recargarTareas;

  // Estado de edición: null = creando, o el id de la tarea en edición
  let _tareaEditandoId = null;

  function _resetFormularioTarea() {
    _tareaEditandoId = null;
    const desc = document.getElementById('tareaDesc');
    const fecha = document.getElementById('tareaFecha');
    const hora = document.getElementById('tareaHora');
    const titulo = document.getElementById('tareaFormTitulo');
    const btnCancelar = document.getElementById('btnCancelarEdicion');
    const btnAgregar = document.getElementById('btnAgregarTarea');
    if (desc) desc.value = '';
    if (fecha) fecha.value = '';
    if (hora) hora.value = '';
    if (titulo) titulo.style.display = 'none';
    if (btnCancelar) btnCancelar.style.display = 'none';
    if (btnAgregar) btnAgregar.textContent = 'Agregar tarea';
  }

  function abrirEdicion(t) {
    _tareaEditandoId = t.id;
    const desc = document.getElementById('tareaDesc');
    const fecha = document.getElementById('tareaFecha');
    const hora = document.getElementById('tareaHora');
    const titulo = document.getElementById('tareaFormTitulo');
    const btnCancelar = document.getElementById('btnCancelarEdicion');
    const btnAgregar = document.getElementById('btnAgregarTarea');
    if (desc) desc.value = t.description || '';
    if (fecha) fecha.value = t.date || '';
    if (hora) hora.value = t.time || '';
    if (titulo) { titulo.textContent = 'Editando tarea'; titulo.style.display = 'block'; }
    if (btnCancelar) btnCancelar.style.display = 'inline-block';
    if (btnAgregar) btnAgregar.textContent = 'Guardar cambios';
    // Cambiar a la pestaña de formulario sin resetear
    document.querySelectorAll('.tareas-tab').forEach(tb => tb.classList.toggle('activa', tb.dataset.tab === 'crear'));
    document.querySelectorAll('.tareas-panel').forEach(p => p.classList.toggle('activa', p.dataset.panel === 'crear'));
    if (desc) desc.focus();
  }
  window.abrirEdicion = abrirEdicion;

  if (btnTareas && tareasOverlay) {
    btnTareas.addEventListener('click', () => {
      tareasOverlay.classList.remove('hidden');
      _resetFormularioTarea();
      activarTab('crear');
    });
  }

  const btnCancelarEdicion = document.getElementById('btnCancelarEdicion');
  if (btnCancelarEdicion) {
    btnCancelarEdicion.addEventListener('click', () => {
      _resetFormularioTarea();
      activarTab('lista');
    });
  }

  const btnAgregarTarea = document.getElementById('btnAgregarTarea');
  if (btnAgregarTarea) {
    btnAgregarTarea.addEventListener('click', async () => {
      const desc = document.getElementById('tareaDesc');
      const fecha = document.getElementById('tareaFecha');
      const hora = document.getElementById('tareaHora');
      const msg = document.getElementById('tareasMsg');
      const texto = (desc.value || '').trim();
      if (!texto) {
        if (window.mostrarToast) {
          window.mostrarToast('Escribe una descripción para la tarea.', 'error', 'Falta la descripción');
        }
        if (desc) desc.focus();
        return;
      }
      if (!fecha.value) {
        if (window.mostrarToast) {
          window.mostrarToast('Debes elegir una fecha para la tarea.', 'error', 'La fecha es obligatoria');
        }
        if (fecha) fecha.focus();
        return;
      }
      if (!window.pywebview || !window.pywebview.api) return;
      try {
        let r;
        const editando = _tareaEditandoId !== null;
        if (editando) {
          r = await window.pywebview.api.tareas_update(_tareaEditandoId, texto, fecha.value, hora.value || '');
        } else {
          r = await window.pywebview.api.tareas_add(texto, fecha.value, hora.value || '');
        }
        if (r && r.ok) {
          _resetFormularioTarea();
          activarTab('lista');
          if (window.mostrarToast) {
            window.mostrarToast('"' + texto + '"', 'success', editando ? 'Tarea actualizada' : 'Tarea agregada');
          }
        } else if (msg) {
          msg.style.color = '#ef4444'; msg.textContent = (r && r.error) || 'No se pudo guardar.';
        }
      } catch (e) {
        if (msg) { msg.style.color = '#ef4444'; msg.textContent = 'Error al guardar.'; }
      }
    });
  }

  // Enter en el campo de descripción agrega la tarea
  const tareaDescInput = document.getElementById('tareaDesc');
  if (tareaDescInput) {
    tareaDescInput.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); if (btnAgregarTarea) btnAgregarTarea.click(); }
    });
  }
});

// ============ Recordatorios / Alarmas (crear, listar, editar, eliminar) ============
document.addEventListener('DOMContentLoaded', () => {
  const recOverlay = document.getElementById('recordatoriosOverlay');
  const btnRec = document.getElementById('btnRecordatoriosSidebar');
  const btnAlarma = document.getElementById('btnAlarmaSidebar');

  // Modo actual del panel: 'reminder' (recordatorios) o 'alarm' (alarmas).
  let _recModo = 'reminder';

  // Ajusta títulos, etiquetas y campos visibles según el modo.
  function _aplicarModo(modo) {
    _recModo = (modo === 'alarm') ? 'alarm' : 'reminder';
    const esAlarma = _recModo === 'alarm';
    const tipo = document.getElementById('recTipo');
    if (tipo) tipo.value = _recModo;
    const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
    setText('recPanelTitulo', esAlarma ? 'Alarmas' : 'Recordatorios');
    setText('recTabListaLabel', esAlarma ? 'Mis alarmas' : 'Mis recordatorios');
    setText('recDescLabel', esAlarma ? 'Nombre de la alarma' : '¿Qué debo recordarte?');
    const desc = document.getElementById('recDesc');
    if (desc) desc.placeholder = esAlarma ? 'Ej: despertar, salir al gimnasio...' : 'Ej: tomarme la pastilla';
    // El campo de acción es OPCIONAL y está disponible en ambos modos.
    const accionGrupo = document.getElementById('recAccionGrupo');
    if (accionGrupo) accionGrupo.style.display = 'block';
    const accionLabel = document.getElementById('recAccionLabel');
    if (accionLabel) {
      accionLabel.innerHTML = (esAlarma
        ? '¿Qué debe hacer CYRA al sonar?'
        : '¿Qué debe hacer CYRA al recordártelo?') +
        ' <span style="font-size:11px;color:var(--text-muted);">(opcional)</span>';
    }
    const accionTa = document.getElementById('recAccion');
    if (accionTa) {
      accionTa.placeholder = esAlarma
        ? 'Ej: dime la hora y léeme las noticias de deportes, abre Spotify...'
        : 'Ej: abre WhatsApp, léeme mi correo, pon música relajante... (déjalo vacío si solo quieres el aviso)';
    }
    const btnAgregar = document.getElementById('btnAgregarRec');
    if (btnAgregar && _recEditandoId === null) btnAgregar.textContent = esAlarma ? 'Crear alarma' : 'Crear recordatorio';
    // Opciones de repetición según el modo:
    // - Alarma: solo "Una vez" o "Se repite" (elige días).
    // - Recordatorio: Una vez / Cada día / Cada semana / Días específicos.
    const rep = document.getElementById('recRepetir');
    if (rep) {
      if (esAlarma) {
        rep.innerHTML =
          '<option value="none">Una vez</option>' +
          '<option value="weekdays">Se repite (elige días)</option>';
      } else {
        rep.innerHTML =
          '<option value="none">Una vez</option>' +
          '<option value="daily">Cada día</option>' +
          '<option value="weekly">Cada semana</option>' +
          '<option value="weekdays">Días específicos…</option>';
      }
      rep.value = 'none';
    }
    _actualizarVisibilidadDias();
  }

  function _escapeHtmlR(str) {
    return String(str || '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[c]);
  }

  function _formatearCuandoRec(iso) {
    // iso = 'YYYY-MM-DDTHH:MM:SS' -> 'Mañana · 5 de julio · 10:00 am'
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return iso;
      const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
      const soloFecha = new Date(d); soloFecha.setHours(0, 0, 0, 0);
      const diff = Math.round((soloFecha - hoy) / 86400000);
      const fechaLarga = d.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' });
      let h = d.getHours();
      const min = String(d.getMinutes()).padStart(2, '0');
      const suf = h < 12 ? 'am' : 'pm';
      h = h % 12; if (h === 0) h = 12;
      const horaTxt = (min === '00' ? h : h + ':' + min) + ' ' + suf;
      let etiqueta = '';
      if (diff === 0) etiqueta = 'Hoy';
      else if (diff === 1) etiqueta = 'Mañana';
      else if (diff >= 2 && diff <= 7) etiqueta = 'Próximo';
      const partes = [];
      if (etiqueta) partes.push(etiqueta);
      partes.push(fechaLarga);
      partes.push(horaTxt);
      return partes.join(' · ');
    } catch (e) { return iso; }
  }

  function _recTabActivar(nombre) {
    document.querySelectorAll('.rec-tab').forEach(t => {
      t.classList.toggle('activa', t.dataset.rectab === nombre);
    });
    document.querySelectorAll('.rec-panel').forEach(p => {
      p.classList.toggle('activa', p.dataset.recpanel === nombre);
    });
    if (nombre === 'lista') recargarRecordatorios();
  }
  document.querySelectorAll('.rec-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      if (tab.dataset.rectab === 'crear') _resetFormularioRec();
      _recTabActivar(tab.dataset.rectab);
    });
  });

  async function recargarRecordatorios() {
    const cont = document.getElementById('recLista');
    if (!cont || !window.pywebview || !window.pywebview.api) return;
    const esAlarma = _recModo === 'alarm';
    try {
      const res = await window.pywebview.api.recordatorios_list(_recModo);
      if (!res || !res.ok) { cont.innerHTML = '<div style="font-size:13px;color:var(--text-muted);">No se pudieron cargar.</div>'; return; }
      const items = res.recordatorios || [];
      if (!items.length) {
        cont.innerHTML = '<div style="font-size:13px;color:var(--text-muted);">' +
          (esAlarma ? 'No tienes alarmas guardadas.' : 'No tienes recordatorios pendientes.') + '</div>';
        return;
      }
      cont.innerHTML = '';
      items.forEach(r => {
        const cuando = _formatearCuandoRec(r.trigger_at);
        const esAlarma = r.kind === 'alarm';
        const activa = r.enabled !== false;
        const iconoColor = !activa ? 'var(--text-muted)' : (esAlarma ? '#f87171' : '#f59e0b');
        let repTxt = '';
        if (r.recurrence === 'daily') repTxt = ' · cada día';
        else if (r.recurrence === 'weekly') repTxt = ' · cada semana';
        else if (r.recurrence === 'weekdays' && Array.isArray(r.weekdays) && r.weekdays.length) {
          const _nd = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
          repTxt = ' · ' + r.weekdays.slice().sort((a, b) => a - b).map(d => _nd[d]).join(', ');
        }
        // Icono SVG (sin emojis): reloj de alarma o campana según el tipo.
        const svgAlarma = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2"/><path d="M5 3 2 6"/><path d="m22 6-3-3"/><path d="M6.38 18.7 4 21"/><path d="M17.64 18.67 20 21"/></svg>';
        const svgCampana = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>';
        const row = document.createElement('div');
        row.className = 'tarea-item' + (activa ? '' : ' rec-desactivada');
        const accionTxt = r.action_prompt ? r.action_prompt : '';
        const accionPrefijo = esAlarma ? 'Al sonar: ' : 'Al recordar: ';
        // Interruptor de activación (solo para alarmas, estilo teléfono).
        const toggleHtml = esAlarma
          ? '<label class="rec-switch" title="' + (activa ? 'Desactivar' : 'Activar') + '">' +
              '<input type="checkbox" class="rec-toggle"' + (activa ? ' checked' : '') + ' />' +
              '<span class="rec-switch-slider"></span>' +
            '</label>'
          : '';
        row.innerHTML =
          '<div style="flex:1;min-width:0;opacity:' + (activa ? '1' : '0.5') + ';">' +
            '<div style="font-size:14px;color:var(--text);overflow-wrap:anywhere;display:flex;align-items:center;gap:6px;">' +
              '<span style="color:' + iconoColor + ';flex-shrink:0;display:inline-flex;">' + (esAlarma ? svgAlarma : svgCampana) + '</span>' +
              '<span style="overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">' + _escapeHtmlR(r.message) + '</span></div>' +
            '<div style="font-size:12px;color:var(--text-muted);margin-top:2px;">' + _escapeHtmlR(cuando + repTxt) + (activa ? '' : ' · desactivada') + '</div>' +
            (accionTxt ? '<div style="font-size:11px;color:var(--text-muted);margin-top:3px;font-style:italic;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;">' + accionPrefijo + _escapeHtmlR(accionTxt) + '</div>' : '') +
          '</div>' +
          toggleHtml +
          '<button class="tarea-btn rec-edit" title="Editar" style="color:#60a5fa;">' +
            '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>' +
          '</button>' +
          '<button class="tarea-btn rec-del" title="Eliminar" style="color:#ef4444;">' +
            '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6m3 0V4a2 2 0 012-2h4a2 2 0 012 2v2"/></svg>' +
          '</button>';
        // Interruptor: activar/desactivar sin borrar.
        const toggleEl = row.querySelector('.rec-toggle');
        if (toggleEl) {
          toggleEl.addEventListener('change', async () => {
            const rr = await window.pywebview.api.recordatorios_toggle(r.id, toggleEl.checked);
            if (window.mostrarToast) {
              const ok = rr && rr.ok;
              window.mostrarToast(
                toggleEl.checked ? 'Alarma activada' : 'Alarma desactivada',
                ok ? 'success' : 'error',
                ok ? ('"' + r.message + '"') : 'Error');
            }
            recargarRecordatorios();
          });
        }
        row.querySelector('.rec-edit').addEventListener('click', () => _abrirEdicionRec(r));
        row.querySelector('.rec-del').addEventListener('click', () => {
          const confirmar = window._mostrarConfirmacion;
          const palabra = esAlarma ? 'alarma' : 'recordatorio';
          const accion = async () => {
            const rr = await window.pywebview.api.recordatorios_delete(r.id);
            recargarRecordatorios();
            if (window.mostrarToast) {
              const ok = rr && rr.ok;
              window.mostrarToast(ok ? '"' + r.message + '"' : (rr && rr.error) || 'No se pudo eliminar',
                ok ? 'success' : 'error', ok ? (esAlarma ? 'Alarma eliminada' : 'Recordatorio eliminado') : 'Error');
            }
          };
          if (confirmar) {
            confirmar('¿Eliminar esta ' + palabra + '?', '"' + r.message + '" se eliminará de forma permanente.', accion,
              { okText: 'Eliminar', okColor: '#dc2626' });
          } else { accion(); }
        });
        cont.appendChild(row);
      });
    } catch (e) {
      cont.innerHTML = '<div style="font-size:13px;color:var(--text-muted);">Error al cargar recordatorios.</div>';
    }
  }
  window.recargarRecordatorios = recargarRecordatorios;

  let _recEditandoId = null;
  let _recDiasSel = []; // días de la semana seleccionados (0=lunes..6=domingo)

  // Muestra/oculta el selector de días según la opción de repetición.
  function _actualizarVisibilidadDias() {
    const rep = document.getElementById('recRepetir');
    const grupo = document.getElementById('recDiasGrupo');
    if (grupo) grupo.style.display = (rep && rep.value === 'weekdays') ? 'block' : 'none';
  }

  function _pintarDiasSel() {
    document.querySelectorAll('#recDiasSelector .dia-chip').forEach(chip => {
      const d = parseInt(chip.dataset.dia, 10);
      chip.classList.toggle('activo', _recDiasSel.includes(d));
    });
  }

  const recRepetirSel = document.getElementById('recRepetir');
  if (recRepetirSel) recRepetirSel.addEventListener('change', _actualizarVisibilidadDias);

  document.querySelectorAll('#recDiasSelector .dia-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      const d = parseInt(chip.dataset.dia, 10);
      const i = _recDiasSel.indexOf(d);
      if (i >= 0) _recDiasSel.splice(i, 1); else _recDiasSel.push(d);
      _recDiasSel.sort();
      _pintarDiasSel();
    });
  });
  const _atajoEntre = document.getElementById('recDiasEntreSemana');
  const _atajoFinde = document.getElementById('recDiasFinde');
  const _atajoTodos = document.getElementById('recDiasTodos');
  if (_atajoEntre) _atajoEntre.addEventListener('click', () => { _recDiasSel = [0,1,2,3,4]; _pintarDiasSel(); });
  if (_atajoFinde) _atajoFinde.addEventListener('click', () => { _recDiasSel = [5,6]; _pintarDiasSel(); });
  if (_atajoTodos) _atajoTodos.addEventListener('click', () => { _recDiasSel = [0,1,2,3,4,5,6]; _pintarDiasSel(); });

  function _resetFormularioRec() {
    _recEditandoId = null;
    _recDiasSel = [];
    const desc = document.getElementById('recDesc');
    const fecha = document.getElementById('recFecha');
    const hora = document.getElementById('recHora');
    const rep = document.getElementById('recRepetir');
    const accion = document.getElementById('recAccion');
    const titulo = document.getElementById('recFormTitulo');
    const btnCancelar = document.getElementById('btnCancelarRec');
    const btnAgregar = document.getElementById('btnAgregarRec');
    if (desc) desc.value = '';
    if (fecha) fecha.value = '';
    if (hora) hora.value = '';
    if (rep) rep.value = 'none';
    if (accion) accion.value = '';
    if (titulo) titulo.style.display = 'none';
    if (btnCancelar) btnCancelar.style.display = 'none';
    if (btnAgregar) btnAgregar.textContent = (_recModo === 'alarm') ? 'Crear alarma' : 'Crear recordatorio';
    _pintarDiasSel();
    _actualizarVisibilidadDias();
    if (window._sincronizarTriggersRec) window._sincronizarTriggersRec();
  }

  function _abrirEdicionRec(r) {
    _recEditandoId = r.id;
    // La edición hereda el modo del elemento.
    _aplicarModo(r.kind === 'alarm' ? 'alarm' : 'reminder');
    const desc = document.getElementById('recDesc');
    const fecha = document.getElementById('recFecha');
    const hora = document.getElementById('recHora');
    const rep = document.getElementById('recRepetir');
    const accion = document.getElementById('recAccion');
    const titulo = document.getElementById('recFormTitulo');
    const btnCancelar = document.getElementById('btnCancelarRec');
    const btnAgregar = document.getElementById('btnAgregarRec');
    if (desc) desc.value = r.message || '';
    if (accion) accion.value = r.action_prompt || '';
    // Separar el ISO en fecha y hora para los inputs
    try {
      const d = new Date(r.trigger_at);
      if (!isNaN(d.getTime())) {
        const yyyy = d.getFullYear();
        const mm = String(d.getMonth() + 1).padStart(2, '0');
        const dd = String(d.getDate()).padStart(2, '0');
        const hh = String(d.getHours()).padStart(2, '0');
        const mi = String(d.getMinutes()).padStart(2, '0');
        if (fecha) fecha.value = `${yyyy}-${mm}-${dd}`;
        if (hora) hora.value = `${hh}:${mi}`;
      }
    } catch (e) {}
    if (rep) rep.value = r.recurrence || 'none';
    _recDiasSel = Array.isArray(r.weekdays) ? r.weekdays.slice() : [];
    _pintarDiasSel();
    _actualizarVisibilidadDias();
    if (window._sincronizarTriggersRec) window._sincronizarTriggersRec();
    if (titulo) { titulo.textContent = (r.kind === 'alarm' ? 'Editando alarma' : 'Editando recordatorio'); titulo.style.display = 'block'; }
    if (btnCancelar) btnCancelar.style.display = 'inline-block';
    if (btnAgregar) btnAgregar.textContent = 'Guardar cambios';
    document.querySelectorAll('.rec-tab').forEach(tb => tb.classList.toggle('activa', tb.dataset.rectab === 'crear'));
    document.querySelectorAll('.rec-panel').forEach(p => p.classList.toggle('activa', p.dataset.recpanel === 'crear'));
    if (desc) desc.focus();
  }

  // Abre el panel en modo recordatorio.
  if (btnRec && recOverlay) {
    btnRec.addEventListener('click', () => {
      recOverlay.classList.remove('hidden');
      _aplicarModo('reminder');
      _resetFormularioRec();
      _recTabActivar('crear');
    });
  }
  // Abre el panel en modo alarma.
  if (btnAlarma && recOverlay) {
    btnAlarma.addEventListener('click', () => {
      recOverlay.classList.remove('hidden');
      _aplicarModo('alarm');
      _resetFormularioRec();
      _recTabActivar('crear');
    });
  }

  // Al cerrar el modal de recordatorios (X, click fuera, ESC), ocultar también los pickers.
  const _cerrarRecBtn = recOverlay ? recOverlay.querySelector('[data-close="recordatoriosOverlay"]') : null;
  function _ocultarPickers() {
    const c = document.getElementById('recCalendario');
    const r = document.getElementById('recReloj');
    if (c) c.classList.add('hidden');
    if (r) r.classList.add('hidden');
  }
  if (_cerrarRecBtn) _cerrarRecBtn.addEventListener('click', _ocultarPickers);
  if (recOverlay) recOverlay.addEventListener('click', e => { if (e.target === recOverlay) _ocultarPickers(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') _ocultarPickers(); });

  const btnCancelarRec = document.getElementById('btnCancelarRec');
  if (btnCancelarRec) {
    btnCancelarRec.addEventListener('click', () => {
      _resetFormularioRec();
      _recTabActivar('lista');
    });
  }

  const btnAgregarRec = document.getElementById('btnAgregarRec');
  if (btnAgregarRec) {
    btnAgregarRec.addEventListener('click', async () => {
      const desc = document.getElementById('recDesc');
      const fecha = document.getElementById('recFecha');
      const hora = document.getElementById('recHora');
      const tipo = document.getElementById('recTipo');
      const rep = document.getElementById('recRepetir');
      const accion = document.getElementById('recAccion');
      const esAlarma = _recModo === 'alarm';
      const texto = (desc.value || '').trim();
      if (!texto) {
        if (window.mostrarToast) window.mostrarToast(
          esAlarma ? 'Ponle un nombre a la alarma.' : 'Escribe qué debo recordarte.',
          'error', 'Falta la descripción');
        if (desc) desc.focus();
        return;
      }
      if (!fecha.value || !hora.value) {
        if (window.mostrarToast) window.mostrarToast('Elige la fecha y la hora.', 'error', 'Faltan datos');
        if (!fecha.value && fecha) fecha.focus(); else if (hora) hora.focus();
        return;
      }
      if (!window.pywebview || !window.pywebview.api) return;
      const triggerAt = fecha.value + 'T' + hora.value + ':00';
      // Salvaguarda: no permitir programar en el pasado.
      const dtSel = new Date(triggerAt);
      if (!isNaN(dtSel.getTime()) && dtSel.getTime() < Date.now()) {
        if (window.mostrarToast) window.mostrarToast('Ese momento ya pasó. Elige una fecha y hora futuras.', 'error', 'Momento no válido');
        return;
      }
      const kind = esAlarma ? 'alarm' : 'reminder';
      // El prompt de acción es opcional y aplica tanto a alarmas como recordatorios.
      const actionPrompt = accion ? (accion.value || '').trim() : '';
      // Días de la semana solo si la repetición es 'weekdays'.
      const recurrencia = rep.value;
      const dias = recurrencia === 'weekdays' ? _recDiasSel.slice() : [];
      if (recurrencia === 'weekdays' && dias.length === 0) {
        if (window.mostrarToast) window.mostrarToast('Selecciona al menos un día de la semana.', 'error', 'Faltan días');
        return;
      }
      try {
        let r;
        const editando = _recEditandoId !== null;
        if (editando) {
          r = await window.pywebview.api.recordatorios_update(_recEditandoId, texto, triggerAt, recurrencia, kind, actionPrompt, dias);
        } else {
          r = await window.pywebview.api.recordatorios_add(texto, triggerAt, kind, recurrencia, actionPrompt, dias);
        }
        if (r && r.ok) {
          _resetFormularioRec();
          _recTabActivar('lista');
          if (window.mostrarToast) {
            const titulo = editando
              ? (esAlarma ? 'Alarma actualizada' : 'Recordatorio actualizado')
              : (esAlarma ? 'Alarma creada' : 'Recordatorio creado');
            window.mostrarToast('"' + texto + '"', 'success', titulo);
          }
        } else if (window.mostrarToast) {
          window.mostrarToast((r && r.error) || 'No se pudo guardar.', 'error', 'Error');
        }
      } catch (e) {
        if (window.mostrarToast) window.mostrarToast('Error al guardar.', 'error', 'Error');
      }
    });
  }

  const recDescInput = document.getElementById('recDesc');
  if (recDescInput) {
    recDescInput.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); if (btnAgregarRec) btnAgregarRec.click(); }
    });
  }

  // ══════════════ Selector de FECHA (calendario profesional) ══════════════
  const _MESES_CAL = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
    'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  const fechaTrigger = document.getElementById('recFechaTrigger');
  const fechaTextoEl = document.getElementById('recFechaTexto');
  const calPop = document.getElementById('recCalendario');
  const inputFecha = document.getElementById('recFecha');
  let _calMes = new Date().getMonth();
  let _calAnio = new Date().getFullYear();
  let _fechaSel = null; // Date seleccionada

  // Mover los popups a <body> para escapar del overflow:hidden y del backdrop-filter
  // del panel (que rompen position:fixed y recortan el contenido).
  const _calPopInit = document.getElementById('recCalendario');
  const _relojPopInit = document.getElementById('recReloj');
  if (_calPopInit && _calPopInit.parentElement !== document.body) document.body.appendChild(_calPopInit);
  if (_relojPopInit && _relojPopInit.parentElement !== document.body) document.body.appendChild(_relojPopInit);

  // Posiciona un popup (position:fixed) justo debajo de su trigger, sin salirse de la pantalla.
  function _posicionarPopup(trigger, pop) {
    const r = trigger.getBoundingClientRect();
    pop.style.visibility = 'hidden';
    pop.classList.remove('hidden');
    const pw = pop.offsetWidth;
    const ph = pop.offsetHeight;
    let left = r.left;
    let top = r.bottom + 6;
    if (left + pw > window.innerWidth - 8) left = window.innerWidth - pw - 8;
    if (left < 8) left = 8;
    // Si no cabe abajo, mostrar arriba del trigger.
    if (top + ph > window.innerHeight - 8) {
      top = r.top - ph - 6;
      if (top < 8) top = 8;
    }
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
    pop.style.visibility = 'visible';
  }

  function _fmtFechaTexto(d) {
    return `${d.getDate()} de ${_MESES_CAL[d.getMonth()]} de ${d.getFullYear()}`;
  }
  function _isoFecha(d) {
    const mm = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    return `${d.getFullYear()}-${mm}-${dd}`;
  }

  function _renderCalendario() {
    const titulo = document.getElementById('calTitulo');
    const grid = document.getElementById('calGrid');
    if (!titulo || !grid) return;
    titulo.textContent = `${_MESES_CAL[_calMes]} ${_calAnio}`;
    grid.innerHTML = '';
    // getDay(): 0=domingo. Queremos semana empezando en Lunes.
    const primerDia = new Date(_calAnio, _calMes, 1);
    let offset = (primerDia.getDay() + 6) % 7; // lunes=0
    const diasEnMes = new Date(_calAnio, _calMes + 1, 0).getDate();
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    for (let i = 0; i < offset; i++) {
      const v = document.createElement('div');
      v.className = 'cal-celda vacia';
      grid.appendChild(v);
    }
    for (let dia = 1; dia <= diasEnMes; dia++) {
      const celda = document.createElement('button');
      celda.type = 'button';
      celda.className = 'cal-celda';
      celda.textContent = dia;
      const fechaCelda = new Date(_calAnio, _calMes, dia);
      if (fechaCelda.getTime() === hoy.getTime()) celda.classList.add('hoy');
      if (_fechaSel && fechaCelda.getTime() === new Date(_fechaSel).setHours(0, 0, 0, 0)) {
        celda.classList.add('seleccionado');
      }
      // Deshabilitar días anteriores a hoy (no se puede programar en el pasado).
      const esPasado = fechaCelda.getTime() < hoy.getTime();
      if (esPasado) {
        celda.classList.add('deshabilitado');
        celda.disabled = true;
      } else {
        celda.addEventListener('click', () => {
          _fechaSel = fechaCelda;
          if (inputFecha) inputFecha.value = _isoFecha(fechaCelda);
          if (fechaTextoEl) {
            fechaTextoEl.textContent = _fmtFechaTexto(fechaCelda);
            fechaTextoEl.classList.add('tiene-valor');
          }
          // Si ya había una hora elegida y ahora la fecha es hoy, revalidar.
          calPop.classList.add('hidden');
        });
      }
      grid.appendChild(celda);
    }
  }

  if (fechaTrigger && calPop) {
    fechaTrigger.addEventListener('click', (e) => {
      e.stopPropagation();
      if (document.getElementById('recReloj')) document.getElementById('recReloj').classList.add('hidden');
      const abierto = !calPop.classList.contains('hidden');
      if (abierto) { calPop.classList.add('hidden'); return; }
      // Sincronizar el mes mostrado con la fecha seleccionada (o el input)
      if (inputFecha && inputFecha.value) {
        const d = new Date(inputFecha.value + 'T00:00:00');
        if (!isNaN(d.getTime())) { _fechaSel = d; _calMes = d.getMonth(); _calAnio = d.getFullYear(); }
      }
      _renderCalendario();
      _posicionarPopup(fechaTrigger, calPop);
    });
    document.getElementById('calPrev').addEventListener('click', (e) => {
      e.stopPropagation();
      _calMes--; if (_calMes < 0) { _calMes = 11; _calAnio--; }
      _renderCalendario();
    });
    document.getElementById('calNext').addEventListener('click', (e) => {
      e.stopPropagation();
      _calMes++; if (_calMes > 11) { _calMes = 0; _calAnio++; }
      _renderCalendario();
    });
    document.getElementById('calHoy').addEventListener('click', (e) => {
      e.stopPropagation();
      const hoy = new Date();
      _fechaSel = hoy; _calMes = hoy.getMonth(); _calAnio = hoy.getFullYear();
      if (inputFecha) inputFecha.value = _isoFecha(hoy);
      if (fechaTextoEl) { fechaTextoEl.textContent = _fmtFechaTexto(hoy); fechaTextoEl.classList.add('tiene-valor'); }
      calPop.classList.add('hidden');
    });
    calPop.addEventListener('click', e => e.stopPropagation());
  }

  // ══════════════ Selector de HORA (reloj profesional) ══════════════
  const horaTrigger = document.getElementById('recHoraTrigger');
  const horaTextoEl = document.getElementById('recHoraTexto');
  const relojPop = document.getElementById('recReloj');
  const inputHora = document.getElementById('recHora');
  const relojEsfera = document.getElementById('relojEsfera');
  const relojManecilla = document.getElementById('relojManecilla');
  const relojHHel = document.getElementById('relojHH');
  const relojMMel = document.getElementById('relojMM');
  let _relojHora = 12;      // 1..12
  let _relojMin = 0;        // 0..59
  let _relojAMPM = 'AM';
  let _relojModo = 'hora';  // 'hora' | 'min'

  function _pintarDisplay() {
    if (relojHHel) relojHHel.textContent = String(_relojHora).padStart(2, '0');
    if (relojMMel) relojMMel.textContent = String(_relojMin).padStart(2, '0');
    if (relojHHel) relojHHel.classList.toggle('activo', _relojModo === 'hora');
    if (relojMMel) relojMMel.classList.toggle('activo', _relojModo === 'min');
    const amBtn = document.getElementById('relojAM');
    const pmBtn = document.getElementById('relojPM');
    if (amBtn) amBtn.classList.toggle('activo', _relojAMPM === 'AM');
    if (pmBtn) pmBtn.classList.toggle('activo', _relojAMPM === 'PM');
    // Si la fecha es hoy y ya es de tarde (PM), deshabilitar AM (está en el pasado).
    const lim = _limitesSiHoy();
    if (amBtn) amBtn.classList.toggle('deshabilitado', !!(lim && lim.h >= 12));
  }

  const relojMinGrid = document.getElementById('relojMinGrid');

  function _renderReloj() {
    const lim = _limitesSiHoy();

    if (_relojModo === 'hora') {
      // Modo HORA: rueda con las 12 horas.
      if (relojPop) relojPop.classList.remove('modo-min');
      if (relojEsfera) relojEsfera.style.display = '';
      if (relojMinGrid) relojMinGrid.classList.remove('activa');
      if (!relojEsfera) return;
      relojEsfera.querySelectorAll('.reloj-punto').forEach(p => p.remove());
      const radioBase = 78, centro = 100;
      for (let val = 1; val <= 12; val++) {
        const ang = ((val % 12) / 12) * 2 * Math.PI - Math.PI / 2;
        const x = centro + radioBase * Math.cos(ang);
        const y = centro + radioBase * Math.sin(ang);
        const punto = document.createElement('div');
        punto.className = 'reloj-punto';
        punto.style.left = x + 'px';
        punto.style.top = y + 'px';
        punto.textContent = val;
        if (val === _relojHora) punto.classList.add('activo');
        if (lim && _to24h(val, _relojAMPM) < lim.h) punto.classList.add('deshabilitado');
        punto.addEventListener('click', (e) => {
          e.stopPropagation();
          _relojHora = val; _relojModo = 'min';
          _pintarDisplay(); _renderReloj();
          _posicionarPopup(horaTrigger, relojPop);
        });
        relojEsfera.appendChild(punto);
      }
      _actualizarManecilla();
    } else {
      // Modo MINUTOS: cuadrícula con números normales 00–59.
      if (relojPop) relojPop.classList.add('modo-min');
      if (relojEsfera) relojEsfera.style.display = 'none';
      if (!relojMinGrid) return;
      relojMinGrid.classList.add('activa');
      relojMinGrid.innerHTML = '';
      const h24 = _to24h(_relojHora, _relojAMPM);
      for (let m = 0; m < 60; m++) {
        const celda = document.createElement('button');
        celda.type = 'button';
        celda.className = 'reloj-min-celda';
        celda.textContent = String(m).padStart(2, '0');
        if (m === _relojMin) celda.classList.add('activo');
        if (lim && (h24 < lim.h || (h24 === lim.h && m < lim.m))) celda.classList.add('deshabilitado');
        celda.addEventListener('click', (e) => {
          e.stopPropagation();
          _relojMin = m;
          _pintarDisplay(); _renderReloj();
        });
        relojMinGrid.appendChild(celda);
      }
    }
  }

  function _actualizarManecilla() {
    if (!relojManecilla) return;
    const deg = (_relojHora % 12) * 30;   // solo aplica al modo hora
    relojManecilla.style.transform = `translate(-50%, -100%) rotate(${deg}deg)`;
  }

  function _to24h(h12, ampm) {
    let h = h12 % 12;
    if (ampm === 'PM') h += 12;
    return h;
  }

  // ¿La fecha elegida es HOY? (para no permitir horas pasadas ese día)
  function _fechaElegidaEsHoy() {
    if (!inputHora) return false;
    let fechaStr = inputHora.dataset ? null : null;
    const inpF = document.getElementById('recFecha');
    if (!inpF || !inpF.value) return false;
    const d = new Date(inpF.value + 'T00:00:00');
    if (isNaN(d.getTime())) return false;
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    return d.getTime() === hoy.getTime();
  }

  // Minutos mínimos permitidos para la hora actualmente seleccionada (si es hoy).
  function _limitesSiHoy() {
    if (!_fechaElegidaEsHoy()) return null;
    const ahora = new Date();
    return { h: ahora.getHours(), m: ahora.getMinutes() };
  }

  if (horaTrigger && relojPop) {
    horaTrigger.addEventListener('click', (e) => {
      e.stopPropagation();
      if (calPop) calPop.classList.add('hidden');
      const abierto = !relojPop.classList.contains('hidden');
      if (abierto) { relojPop.classList.add('hidden'); return; }
      // Sincronizar con valor previo del input (HH:MM 24h) o, si no hay, con la HORA ACTUAL.
      if (inputHora && inputHora.value) {
        const [hh, mm] = inputHora.value.split(':').map(Number);
        _relojAMPM = hh < 12 ? 'AM' : 'PM';
        _relojHora = (hh % 12) || 12;
        _relojMin = mm || 0;
      } else {
        const ahora = new Date();
        const h = ahora.getHours();
        _relojAMPM = h < 12 ? 'AM' : 'PM';
        _relojHora = (h % 12) || 12;
        _relojMin = ahora.getMinutes();
      }
      _relojModo = 'hora';
      _pintarDisplay();
      _renderReloj();
      _posicionarPopup(horaTrigger, relojPop);
    });
    relojHHel.addEventListener('click', (e) => { e.stopPropagation(); _relojModo = 'hora'; _pintarDisplay(); _renderReloj(); _posicionarPopup(horaTrigger, relojPop); });
    relojMMel.addEventListener('click', (e) => { e.stopPropagation(); _relojModo = 'min'; _pintarDisplay(); _renderReloj(); _posicionarPopup(horaTrigger, relojPop); });
    document.getElementById('relojAM').addEventListener('click', (e) => { e.stopPropagation(); _relojAMPM = 'AM'; _pintarDisplay(); });
    document.getElementById('relojPM').addEventListener('click', (e) => { e.stopPropagation(); _relojAMPM = 'PM'; _pintarDisplay(); });
    document.getElementById('relojConfirmar').addEventListener('click', (e) => {
      e.stopPropagation();
      const h24 = _to24h(_relojHora, _relojAMPM);
      // Validación: no permitir una hora en el pasado si la fecha elegida es hoy.
      const lim = _limitesSiHoy();
      if (lim && (h24 < lim.h || (h24 === lim.h && _relojMin < lim.m))) {
        if (window.mostrarToast) {
          window.mostrarToast('Esa hora ya pasó hoy. Elige una hora futura.', 'error', 'Hora no válida');
        }
        return;
      }
      const val = `${String(h24).padStart(2, '0')}:${String(_relojMin).padStart(2, '0')}`;
      if (inputHora) inputHora.value = val;
      if (horaTextoEl) {
        const suf = _relojAMPM.toLowerCase();
        horaTextoEl.textContent = `${_relojHora}:${String(_relojMin).padStart(2, '0')} ${suf}`;
        horaTextoEl.classList.add('tiene-valor');
      }
      relojPop.classList.add('hidden');
    });
    // Al cambiar AM/PM, re-renderizar para actualizar qué valores están deshabilitados.
    document.getElementById('relojAM').addEventListener('click', () => _renderReloj());
    document.getElementById('relojPM').addEventListener('click', () => _renderReloj());
    relojPop.addEventListener('click', e => e.stopPropagation());
  }

  // Cerrar los popups al hacer clic fuera
  document.addEventListener('click', () => {
    if (calPop) calPop.classList.add('hidden');
    if (relojPop) relojPop.classList.add('hidden');
  });

  // Reflejar en los triggers los valores al abrir edición / reset
  function _sincronizarTriggersRec() {
    if (inputFecha && inputFecha.value && fechaTextoEl) {
      const d = new Date(inputFecha.value + 'T00:00:00');
      if (!isNaN(d.getTime())) { fechaTextoEl.textContent = _fmtFechaTexto(d); fechaTextoEl.classList.add('tiene-valor'); }
    } else if (fechaTextoEl) {
      fechaTextoEl.textContent = 'Elegir fecha'; fechaTextoEl.classList.remove('tiene-valor');
    }
    if (inputHora && inputHora.value && horaTextoEl) {
      const [hh, mm] = inputHora.value.split(':').map(Number);
      const ampm = hh < 12 ? 'am' : 'pm';
      const h12 = (hh % 12) || 12;
      horaTextoEl.textContent = `${h12}:${String(mm).padStart(2, '0')} ${ampm}`;
      horaTextoEl.classList.add('tiene-valor');
    } else if (horaTextoEl) {
      horaTextoEl.textContent = 'Elegir hora'; horaTextoEl.classList.remove('tiene-valor');
    }
  }
  window._sincronizarTriggersRec = _sincronizarTriggersRec;
});

// ============ Panel de Clima (visual, con animaciones y recomendaciones) ============
document.addEventListener('DOMContentLoaded', () => {
  const btnClima = document.getElementById('btnClimaSidebar');
  const climaOverlay = document.getElementById('climaOverlay');

  function _escHtmlC(s) {
    return String(s || '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // Iconos SVG animados según el tipo de clima.
  function _iconoClima(anim, esDia, size) {
    const s = size || 84;
    const sol = '<circle class="wx-sol" cx="32" cy="32" r="12" fill="#fbbf24"/>' +
      '<g class="wx-sol" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round">' +
      '<line x1="32" y1="6" x2="32" y2="14"/><line x1="32" y1="50" x2="32" y2="58"/>' +
      '<line x1="6" y1="32" x2="14" y2="32"/><line x1="50" y1="32" x2="58" y2="32"/>' +
      '<line x1="13" y1="13" x2="19" y2="19"/><line x1="45" y1="45" x2="51" y2="51"/>' +
      '<line x1="13" y1="51" x2="19" y2="45"/><line x1="45" y1="19" x2="51" y2="13"/></g>';
    const luna = '<path class="wx-nube" d="M40 32a14 14 0 1 1-14-16 11 11 0 0 0 14 16z" fill="#e2e8f0"/>';
    const nube = '<path class="wx-nube" d="M20 44h26a11 11 0 0 0 1-22 15 15 0 0 0-28 5 9 9 0 0 0 1 17z" fill="#cbd5e1"/>';
    const nubeGris = '<path class="wx-nube" d="M20 44h26a11 11 0 0 0 1-22 15 15 0 0 0-28 5 9 9 0 0 0 1 17z" fill="#94a3b8"/>';
    const gotas = '<g stroke="#60a5fa" stroke-width="3" stroke-linecap="round">' +
      '<line class="wx-gota" x1="22" y1="50" x2="20" y2="58"/>' +
      '<line class="wx-gota g2" x1="32" y1="50" x2="30" y2="58"/>' +
      '<line class="wx-gota g3" x1="42" y1="50" x2="40" y2="58"/></g>';
    const rayo = '<polygon class="wx-rayo" points="32,48 26,58 31,58 28,64 38,52 33,52 36,48" fill="#fbbf24"/>';
    const copos = '<g fill="#e2e8f0"><circle class="wx-copo" cx="22" cy="54" r="2.5"/>' +
      '<circle class="wx-copo c2" cx="32" cy="54" r="2.5"/><circle class="wx-copo c3" cx="42" cy="54" r="2.5"/></g>';
    let inner = '';
    switch (anim) {
      case 'soleado': inner = esDia ? sol : luna; break;
      case 'nube-sol': inner = (esDia ? sol.replace(/cx="32" cy="32" r="12"/, 'cx="24" cy="24" r="9"') : luna) + nube; break;
      case 'nublado': inner = nubeGris; break;
      case 'lluvia': inner = nube + gotas; break;
      case 'lluvia-fuerte': inner = nubeGris + gotas; break;
      case 'tormenta': inner = nubeGris + rayo; break;
      case 'nieve': inner = nube + copos; break;
      case 'niebla': inner = nubeGris + '<g stroke="#cbd5e1" stroke-width="2.5" stroke-linecap="round" class="wx-nube"><line x1="16" y1="50" x2="44" y2="50"/><line x1="20" y1="56" x2="48" y2="56"/></g>'; break;
      default: inner = nube;
    }
    return '<svg viewBox="0 0 64 64" width="' + s + '" height="' + s + '">' + inner + '</svg>';
  }

  function _svgIcono() {
    return '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.663 17h4.673M12 3v1M3.34 7l.7.7M20.66 7l-.7.7M2 12h1M21 12h1M12 8a4 4 0 0 0-4 4c0 1.5 1 2.5 1 3.5h6c0-1 1-2 1-3.5a4 4 0 0 0-4-4z"/></svg>';
  }

  function _renderClima(d) {
    const cont = document.getElementById('climaContenido');
    if (!cont) return;
    if (!d || !d.ok) {
      cont.innerHTML = '<div class="clima-cargando">' + _escHtmlC((d && d.error) || 'No se pudo obtener el clima.') +
        '</div><button class="clima-btn-recalcular" id="btnRecalcularClima">' +
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 0 1 9-9 9 9 0 0 1 6.7 3H21"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9 9 0 0 1-6.7-3H3"/><path d="M3 21v-5h5"/></svg>' +
        'Recalcular mi ubicación</button>';
      _wireRecalcular();
      return;
    }
    const cielo = 'cielo-' + (d.anim || 'nube-sol') + (d.es_dia ? '' : ' noche');
    const metrica = (label, val) => '<div class="clima-metrica"><div class="clima-metrica-label">' + label +
      '</div><div class="clima-metrica-valor">' + val + '</div></div>';
    const recs = (d.recomendaciones || []).map(r =>
      '<div class="clima-rec">' + _svgIcono() + '<span>' + _escHtmlC(r) + '</span></div>').join('');
    const dias = (d.pronostico || []).map(p =>
      '<div class="clima-dia"><div class="clima-dia-nombre">' + _escHtmlC(p.dia) + '</div>' +
      '<div class="clima-dia-icono">' + _iconoClima(p.anim, true, 30) + '</div>' +
      '<div class="clima-dia-temps"><span class="clima-dia-max">' + p.max + '°</span> ' +
      '<span class="clima-dia-min">' + p.min + '°</span></div>' +
      (p.prob_lluvia != null ? '<div class="clima-dia-lluvia">' + p.prob_lluvia + '%</div>' : '') +
      '</div>').join('');

    cont.innerHTML =
      '<div class="clima-grid">' +
        // ── Columna izquierda: clima actual + métricas ──
        '<div class="clima-col-izq">' +
          '<div class="clima-hero ' + cielo + '">' +
            '<div class="clima-hero-top"><div><div class="clima-ciudad">' + _escHtmlC(d.ciudad) + '</div>' +
            '<div class="clima-actualizado">Actualizado ' + _escHtmlC(d.actualizado || '') + '</div></div></div>' +
            '<div class="clima-icono-anim">' + _iconoClima(d.anim, d.es_dia, 84) + '</div>' +
            '<div class="clima-temp-grande">' + (d.temp != null ? d.temp + '°' : '--') + '</div>' +
            '<div class="clima-cond-texto">' + _escHtmlC(d.condicion) + '</div>' +
            (d.sensacion != null ? '<div class="clima-sensacion">Sensación térmica ' + d.sensacion + '°</div>' : '') +
          '</div>' +
          '<div class="clima-metricas">' +
            metrica('Humedad', (d.humedad != null ? d.humedad + '%' : '--')) +
            metrica('Viento', (d.viento != null ? d.viento + ' km/h' : '--')) +
            metrica('UV', (d.uv != null ? d.uv : '--')) +
            metrica('Lluvia', (d.prob_lluvia != null ? d.prob_lluvia + '%' : '--')) +
          '</div>' +
          '<button class="clima-btn-recalcular" id="btnRecalcularClima">' +
            '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 0 1 9-9 9 9 0 0 1 6.7 3H21"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9 9 0 0 1-6.7-3H3"/><path d="M3 21v-5h5"/></svg>' +
            'Recalcular mi ubicación</button>' +
        '</div>' +
        // ── Columna derecha: próximos días + recomendaciones ──
        '<div class="clima-col-der">' +
          (dias ? '<div class="clima-pronostico-titulo">Próximos días</div><div class="clima-dias">' + dias + '</div>' : '') +
          (recs ? '<div class="clima-recs"><div class="clima-recs-titulo">Recomendaciones</div>' + recs + '</div>' : '') +
        '</div>' +
      '</div>';
    _wireRecalcular();
  }

  function _wireRecalcular() {
    const btn = document.getElementById('btnRecalcularClima');
    if (!btn) return;
    btn.addEventListener('click', async () => {
      btn.classList.add('girando');
      // Intentar GPS del navegador para máxima precisión.
      let lat = '', lon = '';
      try {
        if (navigator.geolocation) {
          const pos = await new Promise((res, rej) =>
            navigator.geolocation.getCurrentPosition(res, rej, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }));
          lat = String(pos.coords.latitude); lon = String(pos.coords.longitude);
        }
      } catch (e) { /* sin GPS, usa IP/config */ }
      try {
        const r = (lat && lon)
          ? await window.pywebview.api.clima_recalcular_ubicacion(lat, lon)
          : await window.pywebview.api.clima_get(true);
        _renderClima(r);
      } catch (e) {
        if (window.mostrarToast) window.mostrarToast('No se pudo actualizar el clima.', 'error', 'Error');
      }
      btn.classList.remove('girando');
    });
  }

  async function _cargarClima() {
    const cont = document.getElementById('climaContenido');
    if (cont) cont.innerHTML = '<div class="clima-cargando">Cargando clima…</div>';
    if (!window.pywebview || !window.pywebview.api) return;
    try {
      const r = await window.pywebview.api.clima_get(false);
      _renderClima(r);
    } catch (e) {
      _renderClima({ ok: false, error: 'Error al cargar el clima.' });
    }
  }

  if (btnClima && climaOverlay) {
    btnClima.addEventListener('click', () => {
      climaOverlay.classList.remove('hidden');
      _cargarClima();
    });
  }
});

// ============ Noticias — Mapa mundial (monitor global) ============
document.addEventListener('DOMContentLoaded', () => {
  const btnNoticias = document.getElementById('btnNoticiasSidebar');
  const btnSalirMapa = document.getElementById('btnSalirMapa');
  const mapaCont = document.getElementById('mapaMundial');
  let _mapa = null;
  let _relojTimer = null;

  // Estado del panel de noticias
  let _paisActual = { code: '', name: '' };
  let _categoriaActual = 'general';
  let _noticias = [];
  let _indiceNoticia = 0;
  let _briefingCategory = 'personalizado';
  let _briefingRequest = 0;
  let _briefingSpeech = '';

  function _setBriefingView(showMap) {
    const briefing = document.getElementById('newsBriefingView');
    const mapView = document.getElementById('newsMapView');
    if (briefing) briefing.classList.toggle('hidden', Boolean(showMap));
    if (mapView) mapView.classList.toggle('hidden', !showMap);
    if (showMap) {
      window.setTimeout(() => {
        _initMapa();
        if (_mapa && _mapa.updateSize) { try { _mapa.updateSize(); } catch (_) {} }
      }, 60);
    }
  }

  function _openNewsLink(link) {
    if (!link) return;
    if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.open_url_in_browser === 'function') {
      window.pywebview.api.open_url_in_browser(link);
    } else {
      window.open(link, '_blank', 'noopener,noreferrer');
    }
  }

  function _briefingLoading() {
    const lead = document.getElementById('newsLeadStory');
    const feed = document.getElementById('newsIntelligenceFeed');
    const title = document.getElementById('newsRadarTitle');
    const copy = document.getElementById('newsRadarCopy');
    const updated = document.getElementById('newsUpdatedAt');
    if (lead) lead.innerHTML = '<div class="cyra-news-skeleton">Analizando señales informativas…</div>';
    if (feed) feed.innerHTML = '';
    if (title) title.textContent = 'Preparando briefing';
    if (copy) copy.textContent = 'CYRA está comparando actualidad, intereses y diversidad de fuentes.';
    if (updated) updated.textContent = 'SINCRONIZANDO';
  }

  function _briefingError(message) {
    const lead = document.getElementById('newsLeadStory');
    const feed = document.getElementById('newsIntelligenceFeed');
    const title = document.getElementById('newsRadarTitle');
    const copy = document.getElementById('newsRadarCopy');
    const updated = document.getElementById('newsUpdatedAt');
    if (lead) lead.innerHTML = '<div class="cyra-news-empty"><b>No fue posible cargar el briefing.</b><span>' + _escapeHtmlN(message) + '</span><button type="button" id="btnNewsRetryInline">Reintentar</button></div>';
    if (feed) feed.innerHTML = '';
    if (title) title.textContent = 'Señal no disponible';
    if (copy) copy.textContent = 'Compruebe la conexión a Internet y pulse Actualizar señales.';
    if (updated) updated.textContent = 'SIN CONEXIÓN';
    ['newsMetricStories', 'newsMetricSources', 'newsMetricCustom'].forEach(id => {
      const element = document.getElementById(id); if (element) element.textContent = '0';
    });
    document.getElementById('btnNewsRetryInline')?.addEventListener('click', () => _loadBriefing(true));
  }

  function _renderBriefing(briefing) {
    const news = Array.isArray(briefing && briefing.news) ? briefing.news : [];
    if (!news.length) {
      _briefingError(briefing && briefing.cached
        ? 'No hay noticias guardadas para esta categoría.'
        : 'No se recibieron noticias recientes. Puede volver a intentarlo en unos minutos.');
      return;
    }
    _briefingSpeech = String(briefing.speech || '');
    const top = news[0];
    const lead = document.getElementById('newsLeadStory');
    const feed = document.getElementById('newsIntelligenceFeed');
    const updated = document.getElementById('newsUpdatedAt');
    const title = document.getElementById('newsRadarTitle');
    const copy = document.getElementById('newsRadarCopy');
    if (lead) {
      lead.innerHTML = '<div class="cyra-news-lead-meta"><span class="cyra-news-priority">' + _escapeHtmlN(top.priority || 'ALTA') + '</span><span class="cyra-news-source">' + _escapeHtmlN(top.source || 'Fuente no indicada') + '</span></div>' +
        '<h3>' + _escapeHtmlN(top.title) + '</h3>' +
        '<p class="cyra-news-lead-reason">Seleccionada por ' + _escapeHtmlN(top.reason || 'actualidad e impacto informativo') + '.</p>' +
        '<div class="cyra-news-lead-actions"><button type="button" id="btnNewsLeadOpen">Abrir noticia</button><button type="button" id="btnNewsLeadRead">Escuchar titular</button></div>';
      document.getElementById('btnNewsLeadOpen')?.addEventListener('click', () => _openNewsLink(top.link));
      document.getElementById('btnNewsLeadRead')?.addEventListener('click', () => {
        if (window.pywebview?.api?.read_message_aloud) window.pywebview.api.read_message_aloud(top.title || '');
      });
    }
    if (feed) {
      feed.innerHTML = news.slice(1).map((item, index) => '<article class="cyra-news-item" data-news-index="' + (index + 1) + '">' +
        '<span class="cyra-news-score">' + Math.round(Number(item.relevance) || 0) + '</span><div class="cyra-news-item-copy"><small>' +
        _escapeHtmlN(item.source || 'Fuente no indicada') + ' · ' + _escapeHtmlN(item.priority || 'MEDIA') + '</small><b>' +
        _escapeHtmlN(item.title) + '</b></div><span class="cyra-news-item-arrow">›</span></article>').join('');
      feed.querySelectorAll('[data-news-index]').forEach(card => card.addEventListener('click', () => {
        const item = news[Number(card.dataset.newsIndex)];
        if (item) _openNewsLink(item.link);
      }));
    }
    const date = briefing.generated_at ? new Date(briefing.generated_at) : new Date();
    if (updated) updated.textContent = (briefing.cached ? 'COPIA GUARDADA · ' : 'ACTUALIZADO · ') + (Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString('es-AR', {hour:'2-digit', minute:'2-digit'}));
    if (title) title.textContent = news.length + ' señales priorizadas';
    if (copy) copy.textContent = briefing.cached
      ? 'Se muestra la última copia disponible mientras se recupera la conexión.'
      : 'Fuentes contrastadas y ordenadas según sus intereses y actualidad.';
    const metrics = {
      newsMetricStories: news.length,
      newsMetricSources: briefing.source_count || 0,
      newsMetricCustom: briefing.custom_source_count || 0,
    };
    Object.entries(metrics).forEach(([id, value]) => { const element = document.getElementById(id); if (element) element.textContent = String(value); });
  }

  async function _loadBriefing(force) {
    const requestId = ++_briefingRequest;
    _briefingLoading();
    if (!window.pywebview || !window.pywebview.api || typeof window.pywebview.api.noticias_briefing !== 'function') {
      _briefingError('El servicio de noticias todavía no está disponible. Cierre y vuelva a abrir CYRA.');
      return;
    }
    try {
      const timeout = new Promise((_, reject) => window.setTimeout(() => reject(new Error('La consulta tardó demasiado.')), 22000));
      const result = await Promise.race([
        window.pywebview.api.noticias_briefing('', _briefingCategory, force ? 24 : 18),
        timeout,
      ]);
      if (requestId !== _briefingRequest) return;
      if (!result || !result.ok) throw new Error((result && result.error) || 'El servicio no devolvió información.');
      _renderBriefing(result.briefing || {});
    } catch (error) {
      if (requestId === _briefingRequest) _briefingError(error.message || 'Error de conexión.');
    }
  }

  function _actualizarReloj() {
    const el = document.getElementById('mapaReloj');
    if (!el) return;
    const ahora = new Date();
    const hh = String(ahora.getHours()).padStart(2, '0');
    const mm = String(ahora.getMinutes()).padStart(2, '0');
    const ss = String(ahora.getSeconds()).padStart(2, '0');
    el.textContent = hh + ':' + mm + ':' + ss;
  }

  function _escapeHtmlN(str) {
    return String(str || '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[c]);
  }

  // Nombres de países en español por código ISO-2.
  // El mapa de jsvectormap trae los nombres en inglés; esta tabla los traduce.
  const _NOMBRES_PAIS_ES = {
    AF: 'Afganistán', AL: 'Albania', DZ: 'Argelia', AD: 'Andorra', AO: 'Angola',
    AG: 'Antigua y Barbuda', AR: 'Argentina', AM: 'Armenia', AU: 'Australia',
    AT: 'Austria', AZ: 'Azerbaiyán', BS: 'Bahamas', BH: 'Baréin', BD: 'Bangladés',
    BB: 'Barbados', BY: 'Bielorrusia', BE: 'Bélgica', BZ: 'Belice', BJ: 'Benín',
    BT: 'Bután', BO: 'Bolivia', BA: 'Bosnia y Herzegovina', BW: 'Botsuana',
    BR: 'Brasil', BN: 'Brunéi', BG: 'Bulgaria', BF: 'Burkina Faso', BI: 'Burundi',
    KH: 'Camboya', CM: 'Camerún', CA: 'Canadá', CV: 'Cabo Verde',
    CF: 'República Centroafricana', TD: 'Chad', CL: 'Chile', CN: 'China',
    CO: 'Colombia', KM: 'Comoras', CG: 'Congo', CD: 'República Democrática del Congo',
    CR: 'Costa Rica', CI: 'Costa de Marfil', HR: 'Croacia', CU: 'Cuba',
    CY: 'Chipre', CZ: 'Chequia', DK: 'Dinamarca', DJ: 'Yibuti', DM: 'Dominica',
    DO: 'República Dominicana', EC: 'Ecuador', EG: 'Egipto', SV: 'El Salvador',
    GQ: 'Guinea Ecuatorial', ER: 'Eritrea', EE: 'Estonia', ET: 'Etiopía',
    FJ: 'Fiyi', FI: 'Finlandia', FR: 'Francia', GA: 'Gabón', GM: 'Gambia',
    GE: 'Georgia', DE: 'Alemania', GH: 'Ghana', GR: 'Grecia', GL: 'Groenlandia',
    GD: 'Granada', GT: 'Guatemala', GN: 'Guinea', GW: 'Guinea-Bisáu',
    GY: 'Guyana', HT: 'Haití', HN: 'Honduras', HU: 'Hungría', IS: 'Islandia',
    IN: 'India', ID: 'Indonesia', IR: 'Irán', IQ: 'Irak', IE: 'Irlanda',
    IL: 'Israel', IT: 'Italia', JM: 'Jamaica', JP: 'Japón', JO: 'Jordania',
    KZ: 'Kazajistán', KE: 'Kenia', KI: 'Kiribati', KP: 'Corea del Norte',
    KR: 'Corea del Sur', KW: 'Kuwait', KG: 'Kirguistán', LA: 'Laos',
    LV: 'Letonia', LB: 'Líbano', LS: 'Lesoto', LR: 'Liberia', LY: 'Libia',
    LI: 'Liechtenstein', LT: 'Lituania', LU: 'Luxemburgo', MK: 'Macedonia del Norte',
    MG: 'Madagascar', MW: 'Malaui', MY: 'Malasia', MV: 'Maldivas', ML: 'Malí',
    MT: 'Malta', MH: 'Islas Marshall', MR: 'Mauritania', MU: 'Mauricio',
    MX: 'México', FM: 'Micronesia', MD: 'Moldavia', MC: 'Mónaco', MN: 'Mongolia',
    ME: 'Montenegro', MA: 'Marruecos', MZ: 'Mozambique', MM: 'Birmania',
    NA: 'Namibia', NR: 'Nauru', NP: 'Nepal', NL: 'Países Bajos',
    NZ: 'Nueva Zelanda', NI: 'Nicaragua', NE: 'Níger', NG: 'Nigeria',
    NO: 'Noruega', OM: 'Omán', PK: 'Pakistán', PW: 'Palaos', PA: 'Panamá',
    PG: 'Papúa Nueva Guinea', PY: 'Paraguay', PE: 'Perú', PH: 'Filipinas',
    PL: 'Polonia', PT: 'Portugal', QA: 'Catar', RO: 'Rumanía', RU: 'Rusia',
    RW: 'Ruanda', KN: 'San Cristóbal y Nieves', LC: 'Santa Lucía',
    VC: 'San Vicente y las Granadinas', WS: 'Samoa', SM: 'San Marino',
    ST: 'Santo Tomé y Príncipe', SA: 'Arabia Saudita', SN: 'Senegal',
    RS: 'Serbia', SC: 'Seychelles', SL: 'Sierra Leona', SG: 'Singapur',
    SK: 'Eslovaquia', SI: 'Eslovenia', SB: 'Islas Salomón', SO: 'Somalia',
    ZA: 'Sudáfrica', SS: 'Sudán del Sur', ES: 'España', LK: 'Sri Lanka',
    SD: 'Sudán', SR: 'Surinam', SZ: 'Esuatini', SE: 'Suecia', CH: 'Suiza',
    SY: 'Siria', TW: 'Taiwán', TJ: 'Tayikistán', TZ: 'Tanzania',
    TH: 'Tailandia', TL: 'Timor Oriental', TG: 'Togo', TO: 'Tonga',
    TT: 'Trinidad y Tobago', TN: 'Túnez', TR: 'Turquía', TM: 'Turkmenistán',
    TV: 'Tuvalu', UG: 'Uganda', UA: 'Ucrania', AE: 'Emiratos Árabes Unidos',
    GB: 'Reino Unido', US: 'Estados Unidos', UY: 'Uruguay', UZ: 'Uzbekistán',
    VU: 'Vanuatu', VA: 'Ciudad del Vaticano', VE: 'Venezuela', VN: 'Vietnam',
    YE: 'Yemen', ZM: 'Zambia', ZW: 'Zimbabue',
    PS: 'Palestina', EH: 'Sáhara Occidental', XK: 'Kosovo', GF: 'Guayana Francesa',
    NC: 'Nueva Caledonia', PR: 'Puerto Rico',
  };

  // Resolver el nombre del país a partir del código ISO, probando varias rutas
  function _nombrePais(code) {
    // Prioridad: nuestra tabla en español
    const cc = (code || '').toUpperCase();
    if (_NOMBRES_PAIS_ES[cc]) return _NOMBRES_PAIS_ES[cc];
    try {
      if (_mapa) {
        // jsvectormap moderno: _mapa.regions[code].config.name
        if (_mapa.regions && _mapa.regions[code]) {
          const reg = _mapa.regions[code];
          if (reg.config && reg.config.name) return reg.config.name;
          if (reg.element && reg.element.config && reg.element.config.name) return reg.element.config.name;
        }
        // Datos crudos del mapa: _mapa.mapData.paths[code].name
        if (_mapa.mapData && _mapa.mapData.paths && _mapa.mapData.paths[code]) {
          const p = _mapa.mapData.paths[code];
          if (p.name) return p.name;
        }
        // jsvectormap expone los mapas en _mapa._mapData o en jsVectorMap.maps
        if (_mapa._mapData && _mapa._mapData.paths && _mapa._mapData.paths[code]) {
          const p2 = _mapa._mapData.paths[code];
          if (p2.name) return p2.name;
        }
      }
      if (typeof jsVectorMap !== 'undefined' && jsVectorMap.maps && jsVectorMap.maps.world) {
        const paths = jsVectorMap.maps.world.paths;
        if (paths && paths[code] && paths[code].name) return paths[code].name;
      }
    } catch (e) {}
    return code;
  }

  // Centroides del territorio PRINCIPAL de cada país (lat, lng) + escala de zoom sugerida.
  // Se usa para enfocar correctamente países con territorios dispersos (USA, Francia,
  // Rusia, etc.) donde el "bounding box" del mapa daría un zoom incorrecto.
  // scale: multiplicador de zoom (mayor = más cerca). Países pequeños => scale alto.
  const _CENTROIDES_PAIS = {
    US: { lat: 39.5, lng: -98.5, scale: 3 },
    CA: { lat: 56.1, lng: -106.3, scale: 2.5 },
    MX: { lat: 23.6, lng: -102.5, scale: 4 },
    BR: { lat: -10.8, lng: -52.9, scale: 3 },
    AR: { lat: -38.4, lng: -63.6, scale: 3 },
    CL: { lat: -35.7, lng: -71.5, scale: 3.5 },
    CO: { lat: 4.6, lng: -74.3, scale: 4.5 },
    PE: { lat: -9.2, lng: -75.0, scale: 4 },
    VE: { lat: 6.4, lng: -66.6, scale: 4.5 },
    EC: { lat: -1.8, lng: -78.2, scale: 6 },
    BO: { lat: -16.3, lng: -63.6, scale: 4.5 },
    PY: { lat: -23.4, lng: -58.4, scale: 5 },
    UY: { lat: -32.5, lng: -55.8, scale: 6 },
    GB: { lat: 54.0, lng: -2.5, scale: 6 },
    IE: { lat: 53.4, lng: -8.0, scale: 6.5 },
    FR: { lat: 46.6, lng: 2.4, scale: 5.5 },
    ES: { lat: 40.2, lng: -3.7, scale: 5.5 },
    PT: { lat: 39.5, lng: -8.0, scale: 6.5 },
    IT: { lat: 42.5, lng: 12.6, scale: 5.5 },
    DE: { lat: 51.2, lng: 10.4, scale: 6 },
    NL: { lat: 52.2, lng: 5.3, scale: 8 },
    BE: { lat: 50.5, lng: 4.5, scale: 8 },
    CH: { lat: 46.8, lng: 8.2, scale: 8 },
    AT: { lat: 47.5, lng: 14.5, scale: 7 },
    PL: { lat: 51.9, lng: 19.1, scale: 6 },
    SE: { lat: 62.2, lng: 15.3, scale: 4 },
    NO: { lat: 64.0, lng: 12.0, scale: 4 },
    FI: { lat: 64.5, lng: 26.0, scale: 4.5 },
    DK: { lat: 56.0, lng: 9.5, scale: 7.5 },
    GR: { lat: 39.1, lng: 22.9, scale: 6 },
    RO: { lat: 45.9, lng: 25.0, scale: 6 },
    UA: { lat: 48.4, lng: 31.2, scale: 5 },
    RU: { lat: 61.5, lng: 90.0, scale: 2 },
    TR: { lat: 39.0, lng: 35.2, scale: 4.5 },
    CN: { lat: 35.9, lng: 104.2, scale: 3 },
    JP: { lat: 36.2, lng: 138.3, scale: 4.5 },
    KR: { lat: 36.5, lng: 127.9, scale: 7 },
    IN: { lat: 22.6, lng: 79.0, scale: 3.5 },
    ID: { lat: -2.5, lng: 118.0, scale: 3.5 },
    AU: { lat: -25.3, lng: 133.8, scale: 3 },
    NZ: { lat: -41.0, lng: 172.8, scale: 4.5 },
    ZA: { lat: -28.5, lng: 24.7, scale: 4.5 },
    EG: { lat: 26.8, lng: 30.8, scale: 5 },
    NG: { lat: 9.1, lng: 8.7, scale: 5 },
    MA: { lat: 31.8, lng: -7.1, scale: 5 },
    DZ: { lat: 28.0, lng: 2.6, scale: 4 },
    SA: { lat: 23.9, lng: 45.1, scale: 4 },
    AE: { lat: 24.0, lng: 54.0, scale: 8 },
    IL: { lat: 31.5, lng: 34.9, scale: 8 },
    IR: { lat: 32.4, lng: 53.7, scale: 4 },
    PK: { lat: 30.4, lng: 69.3, scale: 4 },
    TH: { lat: 15.9, lng: 100.9, scale: 4.5 },
    VN: { lat: 16.0, lng: 107.8, scale: 4.5 },
    PH: { lat: 12.9, lng: 121.8, scale: 4.5 },
    MY: { lat: 4.2, lng: 109.5, scale: 4.5 },
    CU: { lat: 21.5, lng: -79.5, scale: 7 },
    CR: { lat: 9.7, lng: -83.8, scale: 8 },
    PA: { lat: 8.5, lng: -80.8, scale: 7 },
    GT: { lat: 15.8, lng: -90.2, scale: 7 },
    DO: { lat: 18.7, lng: -70.2, scale: 8 },
  };

  // Agrandar / centrar el país seleccionado en el mapa
  // Desplaza el enfoque hacia la izquierda para compensar el panel de noticias (380px)
  function _enfocarPais(code) {
    if (!_mapa || typeof _mapa.setFocus !== 'function') return;

    const cc = (code || '').toUpperCase();
    const centro = _CENTROIDES_PAIS[cc];

    // 1) Si tenemos un centroide del territorio principal, enfocar por coordenadas.
    //    Esto evita el problema del "bounding box" enorme de países con territorios
    //    dispersos (USA con Alaska/Hawái, Francia, Rusia, etc.) que hacía que el zoom
    //    fuera raro o que el centro cayera en el lugar equivocado.
    if (centro) {
      try {
        _mapa.setFocus({ coords: [centro.lat, centro.lng], scale: centro.scale || 4, animate: true });
        return;
      } catch (e) {}
    }

    // 2) Fallback: enfoque por región (bounding box) limitando la escala.
    try {
      _mapa.setFocus({ regions: [cc], animate: true });
    } catch (e) {
      try { _mapa.setFocus({ region: cc, animate: true }); } catch (e2) {}
    }
  }

  // Obtener el nodo SVG <path> de una región del mapa
  function _pathDeRegion(code) {
    try {
      const reg = _mapa && _mapa.regions ? _mapa.regions[code] : null;
      if (reg) {
        if (reg.shape && reg.shape.node) return reg.shape.node;
        if (reg.element && reg.element.shape && reg.element.shape.node) return reg.element.shape.node;
        if (reg.element && reg.element.node) return reg.element.node;
      }
    } catch (e) {}
    try { return mapaCont.querySelector('path[data-code="' + code + '"]'); } catch (e) { return null; }
  }

  let _badgeCode = null;
  let _pathResaltado = null;
  let _badgeRAF = null;

  // Resaltar (iluminar) el país seleccionado con clase CSS (ligero, no traba)
  function _resaltarPais(code) {
    _quitarResaltado();
    const path = _pathDeRegion(code);
    if (path && path.classList) {
      path.classList.add('pais-activo');
      _pathResaltado = path;
    }
  }
  function _quitarResaltado() {
    if (_pathResaltado && _pathResaltado.classList) {
      _pathResaltado.classList.remove('pais-activo');
    }
    _pathResaltado = null;
  }

  // Mostrar etiqueta flotante con la bandera ENCIMA del país (estilo HUD)
  function _mostrarBadgePais(code, nombre) {
    const badge = document.getElementById('paisFlagBadge');
    if (!badge) return;
    _badgeCode = code;
    const cc = (code || '').toLowerCase();
    badge.innerHTML =
      '<div class="pais-badge-flag"><img src="https://flagcdn.com/w160/' + cc + '.png" alt="" onerror="this.style.display=\'none\'"></div>' +
      '<div class="pais-badge-nombre">' + _escapeHtmlN(nombre || code) + '</div>' +
      '<div class="pais-badge-linea"></div>';
    badge.classList.add('visible');
    // Posicionar y mantener pegada al país de forma continua (zoom + arrastre)
    _posicionarBadge();
    _seguirBadge();
  }

  // Convertir el centroide geográfico del país a píxeles dentro de #mapaZona.
  // Usa la proyección del propio mapa (coordsToPoint) -> coordenadas correctas
  // incluso para países con territorios dispersos (USA, Francia, Rusia...).
  function _puntoCentroPais(code) {
    try {
      const cc = (code || '').toUpperCase();
      const centro = _CENTROIDES_PAIS[cc];
      const svg = mapaCont ? mapaCont.querySelector('svg') : null;
      const zona = document.getElementById('mapaZona');
      if (centro && svg && zona && _mapa && typeof _mapa.coordsToPoint === 'function') {
        const point = _mapa.coordsToPoint(centro.lat, centro.lng);
        if (point && typeof svg.createSVGPoint === 'function') {
          const sp = svg.createSVGPoint();
          sp.x = point.x;
          sp.y = point.y;
          const ctm = svg.getScreenCTM();
          if (ctm) {
            const screen = sp.matrixTransform(ctm);
            const z = zona.getBoundingClientRect();
            return { x: screen.x - z.left, y: screen.y - z.top };
          }
        }
      }
    } catch (e) {}
    return null;
  }

  function _posicionarBadge() {
    const badge = document.getElementById('paisFlagBadge');
    if (!badge || !_badgeCode || !badge.classList.contains('visible')) return;
    const zona = document.getElementById('mapaZona');
    if (!zona) return;

    // 1) Método preciso: proyección del centroide del país
    const pt = _puntoCentroPais(_badgeCode);
    if (pt) {
      badge.style.left = pt.x + 'px';
      badge.style.top = Math.max(pt.y, 70) + 'px';
      return;
    }

    // 2) Fallback: centro del bounding box del path (puede fallar en países dispersos)
    const path = _pathDeRegion(_badgeCode);
    if (!path) return;
    try {
      const r = path.getBoundingClientRect();
      const z = zona.getBoundingClientRect();
      const cx = (r.left + r.width / 2) - z.left;
      const cy = (r.top + r.height / 2) - z.top;
      badge.style.left = cx + 'px';
      badge.style.top = Math.max(cy, 70) + 'px';
    } catch (e) {}
  }

  // Mantener la bandera pegada al país de forma continua, mientras esté visible.
  // Usa requestAnimationFrame para que siga al país al hacer zoom Y al arrastrar.
  function _seguirBadge() {
    if (_badgeRAF) cancelAnimationFrame(_badgeRAF);
    const loop = () => {
      const badge = document.getElementById('paisFlagBadge');
      if (!badge || !_badgeCode || !badge.classList.contains('visible')) {
        _badgeRAF = null;
        return;
      }
      _posicionarBadge();
      _badgeRAF = requestAnimationFrame(loop);
    };
    _badgeRAF = requestAnimationFrame(loop);
  }

  function _ocultarBadgePais() {
    const badge = document.getElementById('paisFlagBadge');
    if (badge) { badge.classList.remove('visible'); badge.innerHTML = ''; }
    _badgeCode = null;
    if (_badgeRAF) { cancelAnimationFrame(_badgeRAF); _badgeRAF = null; }
  }

  // Volver a la vista mundial completa
  function _resetFoco() {
    if (!_mapa || typeof _mapa.setFocus !== 'function') return;
    try {
      _mapa.setFocus({ scale: 1, x: 0.5, y: 0.5, animate: true });
    } catch (e) {}
  }

  function _renderNoticia() {
    const card = document.getElementById('noticiasCard');
    const contador = document.getElementById('noticiasContador');
    const prev = document.getElementById('noticiasPrev');
    const next = document.getElementById('noticiasNext');
    if (!card) return;

    if (!_noticias.length) {
      const pais = (_paisActual && _paisActual.name) ? _paisActual.name : 'este país';
      card.innerHTML = '<div class="noticias-estado">No hay noticias disponibles en la actualidad para ' + _escapeHtmlN(pais) + '.</div>';
      if (contador) contador.textContent = '0 / 0';
      if (prev) prev.disabled = true;
      if (next) next.disabled = true;
      return;
    }

    const n = _noticias[_indiceNoticia];
    const fuente = n.source ? '<span class="noticias-card-fuente">' + _escapeHtmlN(n.source) + '</span>' : '';
    const fecha = n.date ? '<div class="noticias-card-fecha">' + _escapeHtmlN(n.date) + '</div>' : '';
    const imgHtml = n._image
      ? '<div class="noticias-card-img"><img src="' + _escapeHtmlN(n._image) + '" alt="" onerror="this.parentElement.style.display=\'none\'"/></div>'
      : '<div class="noticias-card-img noticias-card-img--loading"><div class="noticias-img-placeholder"></div></div>';
    card.innerHTML =
      imgHtml +
      '<div class="noticias-card-cuerpo">' +
        fuente +
        '<div class="noticias-card-titulo">' + _escapeHtmlN(n.title) + '</div>' +
        fecha +
        '<a class="noticias-card-link" id="noticiasAbrir">' +
          'Leer noticia' +
          '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>' +
        '</a>' +
      '</div>';
    const abrir = document.getElementById('noticiasAbrir');
    if (abrir) {
      abrir.addEventListener('click', () => {
        if (window.pywebview && window.pywebview.api && window.pywebview.api.open_url_in_browser) {
          window.pywebview.api.open_url_in_browser(n.link);
        }
      });
    }
    if (contador) contador.textContent = (_indiceNoticia + 1) + ' / ' + _noticias.length;
    if (prev) prev.disabled = false;
    if (next) next.disabled = false;

    // Carga lazy de imagen si aún no se tiene
    if (!n._image && !n._imgLoading) {
      n._imgLoading = true;
      _fetchImageLazy(_indiceNoticia);
    }
  }

  async function _fetchImageLazy(idx) {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.noticias_get_image) return;
    const n = _noticias[idx];
    if (!n || n._image) return;
    try {
      const r = await window.pywebview.api.noticias_get_image(n.link);
      if (r && r.image) {
        n._image = r.image;
        // Si seguimos viendo esta misma noticia, actualizar la imagen en vivo
        if (_indiceNoticia === idx) {
          const imgCont = document.querySelector('.noticias-card-img');
          if (imgCont) {
            imgCont.classList.remove('noticias-card-img--loading');
            imgCont.innerHTML = '<img src="' + _escapeHtmlN(r.image) + '" alt="" onerror="this.parentElement.style.display=\'none\'"/>';
          }
        }
      } else {
        n._image = '';
        // Quitar placeholder si no hay imagen
        if (_indiceNoticia === idx) {
          const imgCont = document.querySelector('.noticias-card-img');
          if (imgCont) imgCont.style.display = 'none';
        }
      }
    } catch(e) {
      n._image = '';
    }
  }

  async function _cargarNoticias() {
    const card = document.getElementById('noticiasCard');
    if (card) card.innerHTML = '<div class="noticias-estado">Cargando noticias…</div>';
    _noticias = [];
    _indiceNoticia = 0;
    if (!window.pywebview || !window.pywebview.api) return;
    try {
      const r = await window.pywebview.api.noticias_get(_paisActual.code, _categoriaActual, 15);
      if (r && r.ok) {
        _noticias = r.noticias || [];
      } else if (card) {
        card.innerHTML = '<div class="noticias-estado">No se pudieron cargar las noticias.</div>';
        return;
      }
    } catch (e) {
      if (card) card.innerHTML = '<div class="noticias-estado">Error al cargar noticias.</div>';
      return;
    }
    _renderNoticia();
  }

  function _abrirPanelNoticias(code, name) {
    _paisActual = { code: code, name: name };
    _categoriaActual = 'general';
    const panel = document.getElementById('noticiasPanel');
    const nombre = document.getElementById('noticiasPaisNombre');
    if (nombre) nombre.textContent = name || code;
    // Resetear pestaña activa a "Actualidad"
    document.querySelectorAll('.noticias-tab').forEach(t => {
      t.classList.toggle('activa', t.dataset.cat === 'general');
    });
    if (panel) panel.classList.add('abierto');

    // Contraer el mapa para que deje espacio al panel y el país se centre en la zona visible (izquierda)
    const mapaEl = document.getElementById('mapaMundial');
    if (mapaEl) {
      mapaEl.style.right = '380px';
    }
    // Actualizar tamaño del mapa y re-enfocar el país en el espacio visible
    setTimeout(() => {
      if (_mapa && _mapa.updateSize) { try { _mapa.updateSize(); } catch (e) {} }
      _enfocarPais(code);
      // Reposicionar el badge tras el nuevo enfoque
      setTimeout(() => { _posicionarBadge(); _seguirBadge(); }, 50);
    }, 80);

    _cargarNoticias();
  }

  function _cerrarPanelNoticias() {
    const panel = document.getElementById('noticiasPanel');
    if (panel) panel.classList.remove('abierto');
    _quitarResaltado();
    _ocultarBadgePais();

    // Restaurar el mapa a ancho completo
    const mapaEl = document.getElementById('mapaMundial');
    if (mapaEl) {
      mapaEl.style.right = '0';
    }
    setTimeout(() => {
      if (_mapa && _mapa.updateSize) { try { _mapa.updateSize(); } catch (e) {} }
      _resetFoco();
    }, 80);
  }

  function _initMapa() {
    if (_mapa || !mapaCont || typeof jsVectorMap === 'undefined') return;
    try {
      _mapa = new jsVectorMap({
        selector: '#mapaMundial',
        map: 'world',
        zoomButtons: true,
        zoomOnScroll: true,
        zoomMax: 12,
        zoomMin: 1,
        backgroundColor: 'transparent',
        showTooltip: true,
        regionStyle: {
          initial: { fill: 'rgba(30, 90, 120, 0.45)', stroke: 'rgba(56,189,248,0.55)', 'stroke-width': 0.7 },
          hover: { fill: '#22d3ee', 'fill-opacity': 1 },
          selected: { fill: '#0ea5b7' },
        },
        onRegionClick(event, code) {
          const nombre = _nombrePais(code);
          _abrirPanelNoticias(code, nombre);
          // Iluminar el país y mostrar su bandera flotante encima
          // (el enfoque se hace dentro de _abrirPanelNoticias tras redimensionar el mapa)
          _resaltarPais(code);
          _mostrarBadgePais(code, nombre);
        },
        onRegionTooltipShow(event, tooltip, code) {
          // Mostrar el nombre del país en español en el tooltip al pasar el ratón
          try { tooltip.text(_nombrePais(code)); } catch (e) {}
        },
        onViewportChange() {
          _posicionarBadge();
        },
      });

      // Asegurar que la rueda del mouse y los botones + / - funcionen fluido en WebView2
      const el = document.getElementById('mapaMundial');
      if (el) {
        el.addEventListener('wheel', (e) => {
          e.preventDefault();
          if (!_mapa) return;
          const delta = e.deltaY < 0 ? 1.3 : 0.75;
          const currScale = _mapa.scale || 1;
          const newScale = Math.max(1, Math.min(12, currScale * delta));
          if (_mapa.setScale) {
            try { _mapa.setScale(newScale, e.clientX, e.clientY, true); } catch (err) {}
          }
        }, { passive: false });

        setTimeout(() => {
          const zIn = el.querySelector('.jvm-zoomin');
          const zOut = el.querySelector('.jvm-zoomout');
          if (zIn) {
            zIn.addEventListener('click', (e) => {
              e.preventDefault();
              e.stopPropagation();
              if (_mapa && _mapa.setScale) {
                try { _mapa.setScale(Math.min(12, (_mapa.scale || 1) * 1.5)); } catch (err) {}
              }
            });
          }
          if (zOut) {
            zOut.addEventListener('click', (e) => {
              e.preventDefault();
              e.stopPropagation();
              if (_mapa && _mapa.setScale) {
                try { _mapa.setScale(Math.max(1, (_mapa.scale || 1) / 1.5)); } catch (err) {}
              }
            });
          }
        }, 300);
      }
    } catch (e) {
      if (mapaCont) mapaCont.innerHTML =
        '<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#7dd3fc;font-size:13px;text-align:center;padding:20px;">No se pudo cargar el mapa.<br>Verifica tu conexión a internet.</div>';
    }
  }

  function entrarMapa() {
    document.body.classList.remove('modo-chat');
    document.body.classList.add('modo-mapa');
    _setBriefingView(false);
    _loadBriefing(false);
    _actualizarReloj();
    if (_relojTimer) clearInterval(_relojTimer);
    _relojTimer = setInterval(_actualizarReloj, 1000);
  }

  function salirMapa() {
    document.body.classList.remove('modo-mapa');
    _cerrarPanelNoticias();
    if (_relojTimer) { clearInterval(_relojTimer); _relojTimer = null; }
  }

  if (btnNoticias) btnNoticias.addEventListener('click', entrarMapa);
  if (btnSalirMapa) btnSalirMapa.addEventListener('click', salirMapa);

  document.getElementById('btnNewsExit')?.addEventListener('click', salirMapa);
  document.getElementById('btnNewsOpenMap')?.addEventListener('click', () => _setBriefingView(true));
  document.getElementById('btnNewsBackBrief')?.addEventListener('click', () => _setBriefingView(false));
  document.getElementById('btnNewsSources')?.addEventListener('click', () => document.getElementById('newsSourcesOverlay')?.classList.remove('hidden'));
  document.getElementById('btnNewsRefresh')?.addEventListener('click', () => _loadBriefing(true));
  document.getElementById('btnNewsReadBriefing')?.addEventListener('click', () => {
    if (!_briefingSpeech) return;
    if (window.pywebview?.api?.read_message_aloud) window.pywebview.api.read_message_aloud(_briefingSpeech);
  });

  // Tabs del Briefing de Noticias: Para usted / Actualidad / Tecnología / Economía / Deportes.
  // Cambia la categoría del briefing y recarga el contenido. La pestaña "personalizado"
  // mezcla general + tecnologia + finanzas (definido en obtener_briefing).
  const _BRIEFING_TAB_MAP = {
    personalizado: 'personalizado',
    general: 'general',
    tecnologia: 'tecnologia',
    finanzas: 'finanzas',
    deportes: 'deportes',
  };
  document.querySelectorAll('#newsBriefingTabs [data-news-category]').forEach((tab) => {
    tab.addEventListener('click', (ev) => {
      ev.preventDefault();
      const cat = String(tab.dataset.newsCategory || '').toLowerCase();
      if (!_BRIEFING_TAB_MAP[cat]) return;
      _briefingCategory = cat;
      document.querySelectorAll('#newsBriefingTabs [data-news-category]').forEach((other) => {
        other.classList.toggle('is-active', other === tab);
      });
      _loadBriefing(true);
    });
  });

  // Tabs del panel lateral del país (Explorar mundo): Actualidad / Deportes / Finanzas / Tecnología.
  // Cambia la categoría y recarga las noticias del país seleccionado.
  const _PAIS_TAB_MAP = {
    general: 'general',
    deportes: 'deportes',
    finanzas: 'finanzas',
    tecnologia: 'tecnologia',
  };
  document.querySelectorAll('#noticiasTabs [data-cat]').forEach((tab) => {
    tab.addEventListener('click', (ev) => {
      ev.preventDefault();
      const cat = String(tab.dataset.cat || '').toLowerCase();
      if (!_PAIS_TAB_MAP[cat]) return;
      _categoriaActual = cat;
      document.querySelectorAll('#noticiasTabs [data-cat]').forEach((other) => {
        other.classList.toggle('activa', other === tab);
      });
      _cargarNoticias();
    });
  });

  // Botón para cerrar el panel lateral de noticias del país.
  document.getElementById('noticiasCerrar')?.addEventListener('click', _cerrarPanelNoticias);

  // Paginación del carrusel: anterior / siguiente.
  document.getElementById('noticiasPrev')?.addEventListener('click', () => {
    if (!_noticias.length) return;
    _indiceNoticia = (_indiceNoticia - 1 + _noticias.length) % _noticias.length;
    _renderNoticia();
  });
  document.getElementById('noticiasNext')?.addEventListener('click', () => {
    if (!_noticias.length) return;
    _indiceNoticia = (_indiceNoticia + 1) % _noticias.length;
    _renderNoticia();
  });

  // ----- Archivo visual: imágenes generadas localmente -----
  const galleryButton = document.getElementById('btnGeneratedImagesSidebar');
  const galleryOverlay = document.getElementById('generatedImagesOverlay');
  const galleryGrid = document.getElementById('generatedImagesGrid');
  const galleryStatus = document.getElementById('generatedImagesStatus');
  const galleryStoragePath = document.getElementById('generatedImagesStoragePath');
  const galleryPreview = document.getElementById('generatedImagePreview');
  const galleryVideoPreview = document.getElementById('generatedVideoPreview');
  const galleryPreviewEmpty = document.getElementById('generatedImagePreviewEmpty');
  const galleryDetails = document.getElementById('generatedImageDetails');
  let selectedGeneratedImage = null;
  let generatedGalleryKind = 'image';

  const formatImageDate = value => {
    try { return new Intl.DateTimeFormat('es-AR', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)); }
    catch (_) { return ''; }
  };

  async function selectGeneratedImage(item, card) {
    selectedGeneratedImage = item;
    galleryGrid?.querySelectorAll('.cyra-gallery-card').forEach(node => node.classList.remove('is-selected'));
    card?.classList.add('is-selected');
    if (galleryPreview) {
      galleryPreview.hidden = true;
      galleryPreview.removeAttribute('src');
    }
    if (galleryVideoPreview) {
      galleryVideoPreview.pause();
      galleryVideoPreview.hidden = true;
      galleryVideoPreview.removeAttribute('src');
      galleryVideoPreview.load();
    }
    if (item.kind === 'video' && galleryVideoPreview) {
      galleryVideoPreview.src = item.url;
      galleryVideoPreview.hidden = false;
      galleryVideoPreview.load();
    } else if (galleryPreview) {
      // Mostrar miniatura inmediatamente como placeholder
      galleryPreview.src = item.url;
      galleryPreview.alt = `Imagen generada ${item.name}`;
      galleryPreview.hidden = false;
      // Cargar imagen completa en alta resolución si hay API disponible
      try {
        const api = window.pywebview?.api;
        if (item.kind !== 'video' && api?.generated_image_load_full) {
          const fullRes = await api.generated_image_load_full(item.path);
          if (fullRes?.ok && fullRes.url) {
            galleryPreview.src = fullRes.url;
          }
        }
      } catch (_) { /* mantener miniatura si falla */ }
    }
    if (galleryPreviewEmpty) galleryPreviewEmpty.hidden = true;
    if (galleryDetails) galleryDetails.hidden = false;
    const name = document.getElementById('generatedImageName');
    const meta = document.getElementById('generatedImageMeta');
    const prompt = document.getElementById('generatedImagePrompt');
    if (name) name.textContent = item.name;
    if (meta) meta.textContent = `${item.kind === 'video' ? 'REEL' : 'IMAGEN'} · ${item.source} · ${formatImageDate(item.modified_at)} · ${item.size_label}`;
    if (prompt) {
      prompt.value = item.prompt || '';
      prompt.placeholder = item.prompt ? '' : `Este ${item.kind === 'video' ? 'Reel' : 'archivo'} no contiene un prompt recuperable.`;
    }
  }

  async function loadGeneratedImages() {
    if (!galleryGrid || !galleryStatus) return;
    galleryStatus.textContent = 'Actualizando archivo visual…';
    galleryGrid.innerHTML = '';
    selectedGeneratedImage = null;
    if (galleryPreview) { galleryPreview.hidden = true; galleryPreview.removeAttribute('src'); }
    if (galleryVideoPreview) { galleryVideoPreview.pause(); galleryVideoPreview.hidden = true; galleryVideoPreview.removeAttribute('src'); galleryVideoPreview.load(); }
    if (galleryPreviewEmpty) galleryPreviewEmpty.hidden = false;
    if (galleryDetails) galleryDetails.hidden = true;
    try {
      const api = window.pywebview?.api;
      if (generatedGalleryKind === 'video' && !api?.generated_videos_list) throw new Error('La biblioteca de Reels todavía no está disponible en esta versión.');
      if (generatedGalleryKind !== 'video' && !api?.generated_images_list) throw new Error('La biblioteca de imágenes todavía no está disponible en esta versión.');
      const result = generatedGalleryKind === 'video'
        ? await api.generated_videos_list(120)
        : await api.generated_images_list(120);
      if (!result?.ok) throw new Error(result?.error || 'No se pudo leer el archivo visual.');
      const images = generatedGalleryKind === 'video'
        ? (Array.isArray(result.videos) ? result.videos : [])
        : (Array.isArray(result.images) ? result.images : []);
      if (galleryStoragePath) {
        galleryStoragePath.textContent = `${generatedGalleryKind === 'video' ? 'NUEVOS REELS' : 'NUEVAS IMÁGENES'} → ${result.storage_dir || 'ComfyUI-Shared\\output'}`;
        galleryStoragePath.title = result.storage_dir || '';
      }
      const mediaName = generatedGalleryKind === 'video' ? 'Reel' : 'imagen';
      galleryStatus.textContent = images.length
        ? `${images.length} ${mediaName}${images.length === 1 ? '' : generatedGalleryKind === 'video' ? 's' : 'es'} · ${(result.sources || []).join(' · ')}`
        : `Todavía no hay ${generatedGalleryKind === 'video' ? 'Reels' : 'imágenes'} generados. Podés crear el primero desde el prompt superior.`;
      images.forEach((item, index) => {
        const wrapper = document.createElement('div');
        wrapper.className = 'cyra-gallery-card-wrap';
        const card = document.createElement('button');
        card.type = 'button';
        card.className = 'cyra-gallery-card';
        card.innerHTML = item.kind === 'video'
          ? `<video muted playsinline preload="metadata"></video><i class="cyra-gallery-video-badge">REEL</i><span><strong></strong><small></small><em class="cyra-gallery-card-prompt"></em></span>`
          : `<img alt="" loading="lazy"><span><strong></strong><small></small><em class="cyra-gallery-card-prompt"></em></span>`;
        const img = card.querySelector('img,video');
        const title = card.querySelector('strong');
        const date = card.querySelector('small');
        const prompt = card.querySelector('.cyra-gallery-card-prompt');
        img.src = item.url;
        if (item.kind !== 'video') img.alt = item.name;
        title.textContent = item.name;
        date.textContent = formatImageDate(item.modified_at);
        prompt.textContent = item.prompt || 'Prompt no disponible';
        prompt.title = item.prompt || 'Esta imagen no contiene prompt recuperable';
        card.addEventListener('click', () => selectGeneratedImage(item, card));
        const removeButton = document.createElement('button');
        removeButton.type = 'button';
        removeButton.className = 'cyra-gallery-card-remove';
        removeButton.textContent = '×';
        removeButton.title = `Eliminar ${item.kind === 'video' ? 'Reel' : 'imagen'}`;
        removeButton.setAttribute('aria-label', `Eliminar ${item.name}`);
        removeButton.addEventListener('click', async event => {
          event.stopPropagation();
          await deleteGeneratedImage(item);
        });
        wrapper.append(card, removeButton);
        galleryGrid.appendChild(wrapper);
        if (index === 0) selectGeneratedImage(item, card);
      });
    } catch (error) {
      galleryStatus.textContent = `No se pudo cargar el visor: ${error.message || error}`;
    }
  }

  document.querySelectorAll('[data-gallery-kind]').forEach(button => {
    button.addEventListener('click', async () => {
      generatedGalleryKind = button.getAttribute('data-gallery-kind') === 'video' ? 'video' : 'image';
      document.querySelectorAll('[data-gallery-kind]').forEach(tab => {
        const active = tab === button;
        tab.classList.toggle('is-active', active);
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
      });
      document.querySelectorAll('[data-gallery-create]').forEach(panel => {
        panel.hidden = panel.getAttribute('data-gallery-create') !== generatedGalleryKind;
      });
      const emptyStrong = galleryPreviewEmpty?.querySelector('strong');
      const emptyText = galleryPreviewEmpty?.querySelector('p');
      if (emptyStrong) emptyStrong.textContent = generatedGalleryKind === 'video' ? 'Selecciona un Reel' : 'Selecciona una imagen';
      if (emptyText) emptyText.textContent = 'Aquí podrás verlo en detalle y abrir su ubicación original.';
      await loadGeneratedImages();
    });
  });

  galleryButton?.addEventListener('click', loadGeneratedImages);
  document.getElementById('btnRefreshGeneratedImages')?.addEventListener('click', loadGeneratedImages);
  document.getElementById('btnOpenGeneratedStorage')?.addEventListener('click', async () => {
    const result = await window.pywebview?.api?.generated_images_storage_open?.();
    if (!result?.ok && window.mostrarToast) window.mostrarToast(result?.error || 'No se pudo abrir la carpeta', 'error', 'Imágenes');
  });
  document.getElementById('btnChooseGeneratedStorage')?.addEventListener('click', async () => {
    const result = await window.pywebview?.api?.generated_images_storage_choose?.();
    if (result?.cancelled) return;
    if (!result?.ok) {
      if (window.mostrarToast) window.mostrarToast(result?.error || 'No se pudo cambiar la carpeta', 'error', 'Imágenes');
      return;
    }
    if (window.mostrarToast) window.mostrarToast('Carpeta de almacenamiento actualizada', 'success', 'Imágenes');
    await loadGeneratedImages();
  });
  document.getElementById('btnCopyGeneratedPrompt')?.addEventListener('click', async () => {
    const prompt = selectedGeneratedImage?.prompt || '';
    if (!prompt) {
      if (window.mostrarToast) window.mostrarToast('Esta imagen no contiene un prompt recuperable', 'info', 'Imágenes');
      return;
    }
    try {
      await navigator.clipboard.writeText(prompt);
    } catch (_) {
      const field = document.getElementById('generatedImagePrompt');
      field?.focus();
      field?.select();
      document.execCommand('copy');
    }
    if (window.mostrarToast) window.mostrarToast('Prompt copiado', 'success', 'Imágenes');
  });
  document.getElementById('btnOpenGeneratedImage')?.addEventListener('click', async () => {
    if (selectedGeneratedImage && window.pywebview?.api?.generated_media_open) {
      await window.pywebview.api.generated_media_open(selectedGeneratedImage.path);
    } else if (selectedGeneratedImage && window.pywebview?.api?.generated_image_open) {
      await window.pywebview.api.generated_image_open(selectedGeneratedImage.path);
    }
  });
  document.getElementById('btnOpenGeneratedFolder')?.addEventListener('click', async () => {
    if (selectedGeneratedImage && window.pywebview?.api?.generated_media_reveal) {
      await window.pywebview.api.generated_media_reveal(selectedGeneratedImage.path);
    } else if (selectedGeneratedImage && window.pywebview?.api?.generated_image_reveal) {
      await window.pywebview.api.generated_image_reveal(selectedGeneratedImage.path);
    }
  });
  async function deleteGeneratedImage(item) {
    if (!item) return false;
    const api = window.pywebview?.api;
    if (!api?.generated_media_delete && !api?.generated_image_delete) return false;
    const confirmed = window.confirm(`¿Mover "${item.name}" a la papelera recuperable de CYRA?`);
    if (!confirmed) return false;
    const result = api.generated_media_delete
      ? await api.generated_media_delete(item.path)
      : await api.generated_image_delete(item.path);
    if (!result?.ok) {
      if (galleryStatus) galleryStatus.textContent = result?.error || 'No se pudo eliminar la imagen.';
      if (window.mostrarToast) window.mostrarToast(result?.error || 'No se pudo eliminar la imagen', 'error', 'Imágenes');
      return false;
    }
    if (galleryStatus) galleryStatus.textContent = 'Imagen movida a la papelera recuperable de CYRA.';
    if (window.mostrarToast) window.mostrarToast('Imagen eliminada del widget; podés recuperarla desde la papelera de CYRA', 'success', 'Imágenes');
    await loadGeneratedImages();
    return true;
  }
document.getElementById('btnDeleteGeneratedImage')?.addEventListener('click', async () => {
    await deleteGeneratedImage(selectedGeneratedImage);
  });

  // ----- Creación de imágenes desde el archivo visual -----
  const createPrompt = document.getElementById('generatedImageCreatePrompt');
  const createSize = document.getElementById('generatedImageCreateSize');
  const createWidth = document.getElementById('generatedImageCreateWidth');
  const createHeight = document.getElementById('generatedImageCreateHeight');
  const createStatus = document.getElementById('generatedImageCreateStatus');
  const createButton = document.getElementById('btnGeneratedImageCreate');
  const attachButton = document.getElementById('btnGeneratedImageAttach');
  const attachName = document.getElementById('generatedImageAttachName');
  const attachThumb = document.getElementById('generatedImageAttachThumb');
  const clearReferenceButton = document.getElementById('btnGeneratedImageClearReference');
  let attachedReference = null;
  const SIZE_PRESETS = { '1:1': [768, 768], '4:3': [768, 576], '3:4': [576, 768], '16:9': [768, 432], '9:16': [432, 768] };

  const showCreateStatus = (text, tone = 'info') => {
    if (!createStatus) return;
    createStatus.textContent = text;
    createStatus.dataset.tone = tone;
  };

  function syncCreateSizeFields() {
    const custom = createSize?.value === 'custom';
    document.querySelectorAll('.cyra-gallery-size-px, .cyra-gallery-size-x').forEach(el => { el.hidden = !custom; });
  }

  async function refreshComfyCreateStatus() {
    try {
      const api = window.pywebview?.api;
      if (!api?.comfyui_status) return;
      const state = await api.comfyui_status();
      if (state?.ok && state?.api_online) {
        showCreateStatus(`ComfyUI local listo · ${state.model_count || 0} modelos${state.device ? ' · ' + state.device : ''}`, 'ok');
      } else {
        showCreateStatus('ComfyUI local está cerrado. Pídele a CYRA que lo inicie o abrí el motor.', 'warn');
      }
    } catch (_) { /* sin estado disponible */ }
  }

  async function generateImageFromPanel() {
    const prompt = (createPrompt?.value || '').trim();
    if (!prompt) {
      showCreateStatus('Escribí el prompt de la imagen que querés crear.', 'warn');
      createPrompt?.focus();
      return;
    }
    const api = window.pywebview?.api;
    if (!api?.generated_image_create) {
      showCreateStatus('La creación de imágenes no está disponible en esta versión.', 'warn');
      return;
    }
    let width;
    let height;
    if (createSize?.value === 'custom') {
      width = parseInt(createWidth?.value || '0', 10);
      height = parseInt(createHeight?.value || '0', 10);
      if (!width || !height || width < 256 || height < 256) {
        showCreateStatus('Tamaño personalizado inválido: mínimo 256 píxeles por lado.', 'warn');
        return;
      }
    } else {
      [width, height] = SIZE_PRESETS[createSize?.value] || SIZE_PRESETS['1:1'];
    }
    createButton.disabled = true;
    showCreateStatus('Generando con ComfyUI local… puede tardar un minuto.', 'busy');
    try {
      const result = await api.generated_image_create({
        prompt,
        aspect_ratio: createSize?.value === 'custom' ? '1:1' : (createSize?.value || '1:1'),
        width,
        height,
        count: 1,
        wait: true,
        template: attachedReference ? 'cyra_reference' : 'cyra_brand',
        reference_image: attachedReference?.reference || '',
      });
      if (!result?.ok) {
        showCreateStatus(result?.error || 'ComfyUI no pudo crear la imagen.', 'error');
        return;
      }
      const files = Array.isArray(result.files) ? result.files : [];
      showCreateStatus(files.length ? `Imagen creada: ${files[0]}` : 'Imagen creada en el archivo visual de ComfyUI.', 'ok');
      createPrompt.value = '';
      await loadGeneratedImages();
    } catch (error) {
      showCreateStatus(`Error al generar: ${error.message || error}`, 'error');
    } finally {
      createButton.disabled = false;
    }
  }

  createSize?.addEventListener('change', syncCreateSizeFields);
  createButton?.addEventListener('click', generateImageFromPanel);
  attachButton?.addEventListener('click', async () => {
    try {
      const api = window.pywebview?.api;
      if (!api?.generated_image_pick_reference) {
        showCreateStatus('Anexar imágenes no está disponible en esta versión.', 'warn');
        return;
      }
      const result = await api.generated_image_pick_reference();
      if (result?.cancelled) return;
      if (!result?.ok) {
        showCreateStatus(result?.error || 'No se pudo anexar la imagen.', 'error');
        return;
      }
      attachedReference = result;
      if (attachName) { attachName.textContent = result.name || ''; attachName.hidden = false; }
      if (attachThumb) { attachThumb.src = result.thumbnail || ''; attachThumb.hidden = false; }
      if (clearReferenceButton) clearReferenceButton.hidden = false;
      showCreateStatus(`Referencia anexada: ${result.name} — la nueva imagen respetará su estilo.`, 'ok');
    } catch (error) {
      showCreateStatus(`Error al anexar: ${error.message || error}`, 'error');
    }
  });
  clearReferenceButton?.addEventListener('click', () => {
    attachedReference = null;
    if (attachName) { attachName.hidden = true; attachName.textContent = ''; }
    if (attachThumb) { attachThumb.hidden = true; attachThumb.removeAttribute('src'); }
    if (clearReferenceButton) clearReferenceButton.hidden = true;
    showCreateStatus('Referencia quitada: la imagen se generará sin base previa.', 'info');
  });
  if (galleryButton) galleryButton.addEventListener('click', refreshComfyCreateStatus);
  syncCreateSizeFields();

  // ----- Creación de Reels desde el mismo archivo multimedia -----
  const reelPrompt = document.getElementById('generatedReelCreatePrompt');
  const reelDuration = document.getElementById('generatedReelDuration');
  const reelUseVoice = document.getElementById('generatedReelUseCyraVoice');
  const reelNarration = document.getElementById('generatedReelNarration');
  const reelStatus = document.getElementById('generatedReelCreateStatus');
  const reelCreateButton = document.getElementById('btnGeneratedReelCreate');
  const reelAttachButton = document.getElementById('btnGeneratedReelAttach');
  const reelAttachThumb = document.getElementById('generatedReelAttachThumb');
  const reelAttachName = document.getElementById('generatedReelAttachName');
  const reelClearReference = document.getElementById('btnGeneratedReelClearReference');
  let attachedReelReference = null;

  const showReelStatus = (text, tone = 'info') => {
    if (!reelStatus) return;
    reelStatus.textContent = text;
    reelStatus.dataset.tone = tone;
  };

  function syncReelVoiceOptions() {
    const enabled = Boolean(reelUseVoice?.checked);
    if (reelNarration) reelNarration.disabled = !enabled;
    const seconds = Number(reelDuration?.value || 5);
    const hint = document.getElementById('generatedReelVoiceHint');
    if (hint) hint.textContent = `Para ${seconds} segundos: hasta ${Math.max(8, Math.round(seconds * 3))} palabras.`;
  }

  async function pickReelReference() {
    const api = window.pywebview?.api;
    if (!api?.generated_image_pick_reference) {
      showReelStatus('El selector de imagen inicial no está disponible.', 'warn');
      return;
    }
    const result = await api.generated_image_pick_reference();
    if (result?.cancelled) return;
    if (!result?.ok) {
      showReelStatus(result?.error || 'No se pudo anexar la imagen inicial.', 'error');
      return;
    }
    attachedReelReference = result;
    if (reelAttachThumb) { reelAttachThumb.src = result.thumbnail || ''; reelAttachThumb.hidden = false; }
    if (reelAttachName) { reelAttachName.textContent = result.name || ''; reelAttachName.hidden = false; }
    if (reelClearReference) reelClearReference.hidden = false;
    showReelStatus(`Imagen inicial: ${result.name}.`, 'ok');
  }

  async function generateReelFromGallery() {
    const prompt = (reelPrompt?.value || '').trim();
    if (prompt.length < 8) {
      showReelStatus('Describí la escena del Reel con un poco más de detalle.', 'warn');
      reelPrompt?.focus();
      return;
    }
    const api = window.pywebview?.api;
    if (!api?.generated_reel_create) {
      showReelStatus('La creación directa de Reels no está disponible en esta versión.', 'warn');
      return;
    }
    reelCreateButton.disabled = true;
    showReelStatus('CYRA está generando el Reel con ComfyUI. Puede tardar varios minutos…', 'busy');
    try {
      const result = await api.generated_reel_create({
        prompt,
        duration_seconds: Number(reelDuration?.value || 5),
        reference_image: attachedReelReference?.reference || attachedReelReference?.path || '',
        use_cyra_voice: Boolean(reelUseVoice?.checked),
        narration_text: (reelNarration?.value || '').trim(),
        create_draft: true,
        wait: true,
      });
      if (!result?.ok) {
        const missing = Array.isArray(result?.missing) ? ` Faltan: ${result.missing.join(', ')}.` : '';
        showReelStatus(`${result?.error || 'ComfyUI no pudo crear el Reel.'}${missing}`, 'error');
        return;
      }
      showReelStatus('Reel creado, guardado en el archivo y añadido a borradores de Instagram.', 'ok');
      generatedGalleryKind = 'video';
      document.querySelector('[data-gallery-kind="video"]')?.click();
    } catch (error) {
      showReelStatus(`Error al generar: ${error.message || error}`, 'error');
    } finally {
      reelCreateButton.disabled = false;
    }
  }

  reelDuration?.addEventListener('change', syncReelVoiceOptions);
  reelUseVoice?.addEventListener('change', syncReelVoiceOptions);
  reelAttachButton?.addEventListener('click', pickReelReference);
  reelClearReference?.addEventListener('click', () => {
    attachedReelReference = null;
    if (reelAttachThumb) { reelAttachThumb.hidden = true; reelAttachThumb.removeAttribute('src'); }
    if (reelAttachName) { reelAttachName.hidden = true; reelAttachName.textContent = ''; }
    if (reelClearReference) reelClearReference.hidden = true;
    showReelStatus('Imagen inicial quitada.', 'info');
  });
  reelCreateButton?.addEventListener('click', generateReelFromGallery);
  syncReelVoiceOptions();
  // ============ Instagram Manager (CYRA & Hermes Agent) ============
  const igOverlay = document.getElementById('instagramOverlay');
  const igBtnSidebar = document.getElementById('btnInstagramSidebar');
  const igGrid = document.getElementById('instagramDraftsGrid');
  const igStatusMsg = document.getElementById('instagramStatusMsg');
  const igPreviewEmpty = document.getElementById('instagramPreviewEmpty');
  const igPreviewContent = document.getElementById('instagramPreviewContent');
  const igPreviewImg = document.getElementById('igPreviewImg');
  const igPreviewVideo = document.getElementById('igPreviewVideo');
  const igPreviewBadge = document.getElementById('igPreviewBadge');
  const igPreviewTag = document.getElementById('igPreviewTag');
  const igPreviewHermes = document.getElementById('igPreviewHermes');
  const igPreviewDate = document.getElementById('igPreviewDate');
  const igPreviewCaption = document.getElementById('igPreviewCaption');
  const igPreviewErrorBox = document.getElementById('igPreviewErrorBox');
  const btnIgApprove = document.getElementById('btnIgApprove');
  const btnIgReject = document.getElementById('btnIgReject');
  const btnIgPublish = document.getElementById('btnIgPublish');
  const btnIgGenComfy = document.getElementById('btnIgGenerateComfyUI');
  const igVisualPrompt = document.getElementById('igVisualPrompt');
  const igReferencePanel = document.getElementById('igReferencePanel');
  const igReferenceGrid = document.getElementById('igReferenceGrid');
  const igPostImageHistory = document.getElementById('igPostImageHistory');
  const btnIgOpenCyraGallery = document.getElementById('btnIgOpenCyraGallery');
  const igCyraGalleryPanel = document.getElementById('igCyraGalleryPanel');
  const igCyraGalleryGrid = document.getElementById('igCyraGalleryGrid');
  const btnIgCreateNow = document.getElementById('btnIgCreateNow');
  const btnIgCreateReel = document.getElementById('btnIgCreateReel');
  const igReelDuration = document.getElementById('igReelDuration');
  const igUseCyraVoice = document.getElementById('igUseCyraVoice');
  const igReelNarration = document.getElementById('igReelNarration');
  const igReelVoiceHint = document.getElementById('igReelVoiceHint');
  const igTemplateActionText = document.getElementById('igTemplateActionText');

  let currentIgPosts = [];
  let selectedIgPost = null;
  let currentIgFilter = 'today';
  let currentIgTemplate = 'cyra_brand';
  let selectedIgReference = '';

  function igPostId() {
    return selectedIgPost?.post_id || (selectedIgPost?.record_type === 'post' ? selectedIgPost.id : '');
  }

  async function ensureIgDraft() {
    const existing = igPostId();
    if (existing) return existing;
    if (!selectedIgPost || selectedIgPost.record_type !== 'plan' || !window.pywebview?.api?.instagram_prepare_plan_item) return '';
    if (igStatusMsg) igStatusMsg.textContent = 'Preparando borrador para la pieza seleccionada…';
    const result = await window.pywebview.api.instagram_prepare_plan_item(selectedIgPost.id);
    if (!result?.ok || !result.post_id) {
      if (window.mostrarToast) window.mostrarToast(result?.error || 'No se pudo preparar el borrador', 'error', 'Instagram');
      return '';
    }
    selectedIgPost.post_id = result.post_id;
    selectedIgPost.status = 'draft';
    if (btnIgGenComfy) btnIgGenComfy.disabled = false;
    if (btnIgReject) btnIgReject.disabled = false;
    if (btnIgPublish) btnIgPublish.disabled = false;
    if (igStatusMsg) igStatusMsg.textContent = 'Borrador preparado. Ya podés elegir o crear una imagen.';
    return result.post_id;
  }

  function formatIgDate(isoStr) {
    if (!isoStr) return '';
    try {
      const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(isoStr);
      const value = new Date(dateOnly ? `${isoStr}T12:00:00` : isoStr);
      return new Intl.DateTimeFormat('es-AR', dateOnly ? { dateStyle: 'medium' } : { dateStyle: 'medium', timeStyle: 'short' }).format(value);
    } catch (_) { return isoStr; }
  }

  const DEFAULT_IG_PLACEHOLDER = "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='400' height='400' viewBox='0 0 24 24' fill='none' stroke='%23f56040' stroke-width='1.5'><rect x='2' y='2' width='20' height='20' rx='5'/><path d='M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z'/><line x1='17.5' y1='6.5' x2='17.51' y2='6.5'/></svg>";

  async function resolveIgMediaSrc(mediaUrl) {
    if (!mediaUrl) return DEFAULT_IG_PLACEHOLDER;
    if (mediaUrl.startsWith('http://') || mediaUrl.startsWith('https://') || mediaUrl.startsWith('data:')) {
      return mediaUrl;
    }
    try {
      const api = window.pywebview?.api;
      if (api?.generated_image_load_full) {
        const res = await api.generated_image_load_full(mediaUrl);
        if (res?.ok && res.url) return res.url;
      }
    } catch (_) {}
    return DEFAULT_IG_PLACEHOLDER;
  }

  function isIgVideo(mediaUrl) {
    return /\.(mp4|mov|m4v|webm)(?:[?#].*)?$/i.test(String(mediaUrl || ''));
  }

  async function showIgPreviewMedia(mediaUrl) {
    const video = isIgVideo(mediaUrl);
    if (igPreviewVideo) {
      igPreviewVideo.pause();
      igPreviewVideo.removeAttribute('src');
      igPreviewVideo.hidden = !video;
    }
    if (igPreviewImg) igPreviewImg.hidden = video;
    if (video) {
      const result = await window.pywebview?.api?.generated_media_get_url?.(mediaUrl);
      if (result?.ok && igPreviewVideo) {
        igPreviewVideo.src = result.url;
        igPreviewVideo.load();
      }
      return result?.url || '';
    }
    const src = await resolveIgMediaSrc(mediaUrl);
    if (igPreviewImg) igPreviewImg.src = src || '';
    return src;
  }

  async function loadIgReferenceImages() {
    if (!igReferenceGrid || !window.pywebview?.api?.instagram_reference_images) return;
    igReferenceGrid.innerHTML = '<span>Cargando referencias…</span>';
    const result = await window.pywebview.api.instagram_reference_images(24);
    const images = result?.images || [];
    igReferenceGrid.innerHTML = '';
    if (!images.length) {
      igReferenceGrid.innerHTML = '<span>No hay imágenes de referencia disponibles.</span>';
      selectedIgReference = '';
      return;
    }
    if (!selectedIgReference || !images.some(item => item.path === selectedIgReference)) {
      selectedIgReference = images[0].path;
    }
    images.forEach(item => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `cyra-ig-reference${item.path === selectedIgReference ? ' is-selected' : ''}`;
      button.title = item.brand ? `Referencia oficial · ${item.name}` : item.name;
      button.innerHTML = `<img src="${item.url}" alt="${item.name}"><small>${item.brand ? 'CYRA' : 'Galería'}</small>`;
      button.addEventListener('click', () => {
        selectedIgReference = item.path;
        igReferenceGrid.querySelectorAll('.cyra-ig-reference').forEach(node => node.classList.remove('is-selected'));
        button.classList.add('is-selected');
        if (igTemplateActionText) igTemplateActionText.textContent = `Referencia seleccionada: ${item.name}. CYRA la integrará en la imagen final.`;
        if (btnIgCreateNow) btnIgCreateNow.textContent = 'Crear ahora con esta referencia';
      });
      igReferenceGrid.appendChild(button);
    });
  }

  async function loadIgPostImages(postId) {
    if (!igPostImageHistory) return;
    igPostImageHistory.innerHTML = '<span>Cargando imágenes…</span>';
    if (!postId || !window.pywebview?.api?.instagram_post_images) {
      igPostImageHistory.innerHTML = '<span>Prepará el borrador para comenzar a generar.</span>';
      return;
    }
    const result = await window.pywebview.api.instagram_post_images(postId, 20);
    const images = result?.images || [];
    igPostImageHistory.innerHTML = '';
    if (!images.length) {
      igPostImageHistory.innerHTML = '<span>Todavía no se generaron imágenes.</span>';
      return;
    }
    for (const item of images) {
      const src = await resolveIgMediaSrc(item.path);
      const wrapper = document.createElement('div');
      wrapper.className = 'cyra-ig-history-item';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `cyra-ig-history-image${item.selected ? ' is-selected' : ''}`;
      button.title = item.selected ? 'Imagen actual de la publicación' : 'Usar esta imagen';
      const historyLabel = item.template === 'cyra_faceid' ? 'FaceID' : (item.template === 'cyra_reference' ? 'Referencia' : 'CYRA');
      button.innerHTML = `<img src="${src}" alt="${item.name}"><small>${historyLabel}</small>`;
      button.addEventListener('click', async () => {
        const selected = await window.pywebview.api.instagram_select_post_image(postId, item.path);
        if (!selected?.ok) {
          if (window.mostrarToast) window.mostrarToast(selected?.error || 'No se pudo seleccionar la imagen', 'error', 'Instagram');
          return;
        }
        if (selectedIgPost) selectedIgPost.media_url = item.path;
        if (igPreviewImg) igPreviewImg.src = src;
        await loadIgPostImages(postId);
      });
      const removeButton = document.createElement('button');
      removeButton.type = 'button';
      removeButton.className = 'cyra-ig-history-remove';
      removeButton.title = 'Quitar de esta publicación';
      removeButton.setAttribute('aria-label', `Quitar ${item.name} de esta publicación`);
      removeButton.textContent = '×';
      removeButton.addEventListener('click', async event => {
        event.stopPropagation();
        if (!window.pywebview?.api?.instagram_remove_post_image) return;
        const removed = await window.pywebview.api.instagram_remove_post_image(postId, item.path);
        if (!removed?.ok) {
          if (window.mostrarToast) window.mostrarToast(removed?.error || 'No se pudo quitar la imagen', 'error', 'Instagram');
          return;
        }
        if (selectedIgPost) selectedIgPost.media_url = removed.media_url || '';
        const replacementSrc = await resolveIgMediaSrc(removed.media_url || '');
        if (igPreviewImg) {
          igPreviewImg.src = replacementSrc || '';
          igPreviewImg.hidden = !replacementSrc;
        }
        if (window.mostrarToast) window.mostrarToast('Imagen quitada de esta publicación', 'success', 'Instagram');
        await loadIgPostImages(postId);
      });
      wrapper.append(button, removeButton);
      igPostImageHistory.appendChild(wrapper);
    }
  }

  async function loadIgCyraGallery() {
    if (!igCyraGalleryGrid || !window.pywebview?.api?.instagram_reference_images) return;
    igCyraGalleryGrid.innerHTML = '<span>Cargando galería…</span>';
    const result = await window.pywebview.api.instagram_reference_images(60);
    const images = result?.images || [];
    igCyraGalleryGrid.innerHTML = '';
    if (!images.length) {
      igCyraGalleryGrid.innerHTML = '<span>Todavía no hay imágenes creadas por CYRA.</span>';
      return;
    }
    images.forEach(item => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'cyra-ig-gallery-item';
      button.title = `Usar ${item.name} en esta publicación`;
      button.innerHTML = `<img src="${item.url}" alt="${item.name}"><small>${item.brand ? 'Oficial CYRA' : item.name}</small>`;
      button.addEventListener('click', async () => {
        const postId = await ensureIgDraft();
        if (!postId) {
          return;
        }
        const attached = await window.pywebview.api.instagram_attach_generated_image(postId, item.path);
        if (!attached?.ok) {
          if (window.mostrarToast) window.mostrarToast(attached?.error || 'No se pudo asignar la imagen', 'error', 'Instagram');
          return;
        }
        if (selectedIgPost) selectedIgPost.media_url = item.path;
        const src = (await resolveIgMediaSrc(item.path)) || item.url;
        if (igPreviewImg) igPreviewImg.src = src;
        const selectedCardImg = igGrid?.querySelector('.cyra-ig-card.is-selected .cyra-ig-card-img');
        if (selectedCardImg) selectedCardImg.src = src;
        if (window.mostrarToast) window.mostrarToast('Imagen asignada al post', 'success', 'Instagram');
        if (igStatusMsg) igStatusMsg.textContent = 'Imagen seleccionada y agregada a “Imágenes de esta publicación”.';
        igCyraGalleryPanel.hidden = true;
        await loadIgPostImages(postId);
      });
      igCyraGalleryGrid.appendChild(button);
    });
  }

  async function loadInstagramDrafts(view = 'today') {
    currentIgFilter = view;
    if (igStatusMsg) igStatusMsg.textContent = 'Buscando planificación…';
    if (igGrid) igGrid.innerHTML = '<div style="color:#64748b;font-size:12px;padding:12px;">Cargando...</div>';
    selectedIgPost = null;
    if (igPreviewContent) igPreviewContent.hidden = true;
    if (igPreviewEmpty) igPreviewEmpty.hidden = false;

    try {
      const api = window.pywebview?.api;
      if (!api?.instagram_get_schedule) {
        if (igStatusMsg) igStatusMsg.textContent = 'Calendario de Instagram no disponible en la API.';
        return;
      }
      const res = await api.instagram_get_schedule(view, '', 120);
      if (!res?.ok) {
        if (igStatusMsg) igStatusMsg.textContent = res?.error || 'Error al cargar publicaciones.';
        return;
      }
      currentIgPosts = res.items || [];
      if (!currentIgPosts.length) {
        if (igStatusMsg) igStatusMsg.textContent = 'No hay piezas para esta vista.';
        if (igGrid) igGrid.innerHTML = '<div style="color:#64748b;font-size:12px;padding:14px;text-align:center;">No se encontraron elementos en la planificación.</div>';
        return;
      }

      const counts = res.counts || {};
      if (igStatusMsg) igStatusMsg.textContent = `${currentIgPosts.length} pieza${currentIgPosts.length === 1 ? '' : 's'} · Hoy ${counts.today || 0} · Pendientes ${counts.pending || 0} · Realizadas ${counts.completed || 0}`;
      if (igGrid) igGrid.innerHTML = '';

      for (let index = 0; index < currentIgPosts.length; index++) {
        const post = currentIgPosts[index];
        const card = document.createElement('div');
        card.className = 'cyra-ig-card';
        card.dataset.postId = post.id;

        const badgeClass = `cyra-ig-badge--${post.status || 'draft'}`;
        const badgeLabel = {
          'draft': 'Borrador',
          'approved': 'Aprobado',
          'planned': 'Planificado',
          'published': 'Publicado',
          'rejected': 'Rechazado',
          'failed': 'Falló'
        }[post.status] || (post.status ? post.status.toUpperCase() : 'BORRADOR');

        const safeCaption = (typeof _escapeHtml === 'function') ? _escapeHtml(post.caption || post.topic) : (post.caption || post.topic || '');

        card.innerHTML = `
          <img class="cyra-ig-card-img" alt="Miniatura" src="data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='68' height='68' viewBox='0 0 24 24' fill='none' stroke='%23334155' stroke-width='1.5'><rect x='2' y='2' width='20' height='20' rx='5'/></svg>">
          <div class="cyra-ig-card-info">
            <div class="cyra-ig-card-top">
              <span class="cyra-ig-badge ${badgeClass}">${badgeLabel}</span>
              ${post.hermes_used ? '<span class="cyra-ig-hermes-tag">⚡ Hermes</span>' : ''}
            </div>
            <div class="cyra-ig-card-caption">${safeCaption}</div>
            <div class="cyra-ig-card-date">${post.campaign_name || ''} · ${formatIgDate(post.scheduled_date || post.created_at)}</div>
          </div>
        `;

        const cardImg = card.querySelector('.cyra-ig-card-img');
        resolveIgMediaSrc(post.media_url).then(src => {
          if (src && cardImg) cardImg.src = src;
        });

        card.addEventListener('click', () => selectInstagramPost(post, card));
        igGrid.appendChild(card);

        if (index === 0) selectInstagramPost(post, card);
      }
    } catch (e) {
      if (igStatusMsg) igStatusMsg.textContent = 'Error: ' + e.message;
    }
  }

  async function selectInstagramPost(post, cardNode) {
    selectedIgPost = post;
    igGrid?.querySelectorAll('.cyra-ig-card').forEach(n => n.classList.remove('is-selected'));
    cardNode?.classList.add('is-selected');

    if (igPreviewEmpty) igPreviewEmpty.hidden = true;
    if (igPreviewContent) igPreviewContent.hidden = false;

    if (igPreviewBadge) {
      igPreviewBadge.className = `cyra-ig-badge cyra-ig-badge--${post.status || 'draft'}`;
      igPreviewBadge.textContent = {
        'draft': 'Borrador',
        'approved': 'Aprobado',
        'planned': 'Planificado',
        'published': 'Publicado',
        'rejected': 'Rechazado',
        'failed': 'Falló'
      }[post.status] || (post.status ? post.status.toUpperCase() : 'BORRADOR');
    }

    if (igPreviewTag) igPreviewTag.textContent = post.pillar || post.strategy_tag || 'Estrategia general';
    if (igPreviewHermes) igPreviewHermes.hidden = !post.hermes_used;
    if (igPreviewDate) igPreviewDate.textContent = formatIgDate(post.scheduled_date || post.created_at);
    if (igPreviewCaption) igPreviewCaption.value = post.caption || post.topic || '';
    if (igVisualPrompt) igVisualPrompt.value = post.visual_prompt || post.topic || '';
    if (igReelNarration) igReelNarration.value = post.narration_text || post.caption || post.topic || '';

    if (igPreviewErrorBox) {
      if (post.error) {
        igPreviewErrorBox.textContent = `❌ ${post.error}`;
        igPreviewErrorBox.hidden = false;
      } else {
        igPreviewErrorBox.hidden = true;
      }
    }

    if (btnIgApprove) {
      btnIgApprove.textContent = post.record_type === 'plan' && !post.post_id ? 'Preparar borrador' : 'Aprobar';
      btnIgApprove.disabled = (post.status === 'approved' || post.status === 'published');
    }
    if (btnIgReject) {
      btnIgReject.disabled = !post.post_id || post.status === 'rejected' || post.status === 'published';
    }
    if (btnIgPublish) {
      btnIgPublish.disabled = !post.post_id || post.status === 'published';
    }
    if (btnIgGenComfy) {
      btnIgGenComfy.disabled = post.status === 'published';
      // Si ya tiene imagen de ComfyUI, mostramos un label diferente
      const hasLocalImg = post.media_url && !post.media_url.startsWith('http');
      btnIgGenComfy.title = hasLocalImg
        ? 'Regenerar imagen con ComfyUI (la publicación ya tiene una imagen generada)'
        : 'Generar imagen con ComfyUI Desktop local';
    }
    if (btnIgCreateNow) btnIgCreateNow.disabled = post.status === 'published';
    if (btnIgCreateReel) {
      btnIgCreateReel.disabled = post.status === 'published';
      btnIgCreateReel.classList.toggle('is-recommended', String(post.format || post.media_type || '').toLowerCase().includes('reel'));
    }

    await showIgPreviewMedia(post.media_url);
    await loadIgPostImages(post.post_id || (post.record_type === 'post' ? post.id : ''));
  }

  if (igBtnSidebar) {
    igBtnSidebar.addEventListener('click', () => {
      igOverlay?.classList.remove('hidden');
      loadInstagramDrafts(currentIgFilter);
    });
  }

  document.getElementById('btnRefreshInstagramDrafts')?.addEventListener('click', () => {
    loadInstagramDrafts(currentIgFilter);
  });

  document.querySelectorAll('#instagramFilterTabs .cyra-ig-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('#instagramFilterTabs .cyra-ig-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      loadInstagramDrafts(tab.dataset.igView || 'today');
    });
  });

  document.querySelectorAll('#igTemplateTabs [data-ig-template]').forEach(button => {
    button.addEventListener('click', async () => {
      currentIgTemplate = button.dataset.igTemplate || 'cyra_brand';
      document.querySelectorAll('#igTemplateTabs [data-ig-template]').forEach(node => node.classList.toggle('active', node === button));
      const usesReference = currentIgTemplate === 'cyra_reference' || currentIgTemplate === 'cyra_faceid';
      if (igReferencePanel) igReferencePanel.hidden = !usesReference;
      if (usesReference) {
        if (igTemplateActionText) igTemplateActionText.textContent = currentIgTemplate === 'cyra_faceid'
          ? 'Modo conservador: mantiene rostro, ojos y placas; permite cambios moderados de ambiente y encuadre.'
          : 'Seleccioná una referencia y luego creá la imagen final.';
        if (btnIgCreateNow) btnIgCreateNow.textContent = currentIgTemplate === 'cyra_faceid'
          ? 'Crear ahora conservando a CYRA'
          : 'Crear ahora con esta referencia';
        await loadIgReferenceImages();
      } else {
        if (igTemplateActionText) igTemplateActionText.textContent = 'CYRA creará una imagen nueva para esta publicación.';
        if (btnIgCreateNow) btnIgCreateNow.textContent = 'Crear ahora';
      }
    });
  });

  btnIgOpenCyraGallery?.addEventListener('click', async () => {
    if (!(await ensureIgDraft())) return;
    if (igCyraGalleryPanel) {
      igCyraGalleryPanel.hidden = !igCyraGalleryPanel.hidden;
      if (!igCyraGalleryPanel.hidden) await loadIgCyraGallery();
    }
  });

  btnIgApprove?.addEventListener('click', async () => {
    if (!selectedIgPost) return;
    btnIgApprove.disabled = true;
    const isPlan = selectedIgPost.record_type === 'plan' && !selectedIgPost.post_id;
    const res = isPlan
      ? await window.pywebview.api.instagram_prepare_plan_item(selectedIgPost.id)
      : await window.pywebview.api.instagram_review_post(selectedIgPost.post_id || selectedIgPost.id, 'approve');
    if (res?.ok) {
      if (window.mostrarToast) window.mostrarToast(isPlan ? 'Borrador preparado desde el calendario' : 'Publicación aprobada para envío', 'success', 'Instagram');
      await loadInstagramDrafts(currentIgFilter);
    } else {
      if (window.mostrarToast) window.mostrarToast(res?.error || 'Error al aprobar', 'error', 'Instagram');
      btnIgApprove.disabled = false;
    }
  });

  btnIgReject?.addEventListener('click', async () => {
    if (!selectedIgPost || !window.pywebview?.api?.instagram_review_post) return;
    btnIgReject.disabled = true;
    const res = await window.pywebview.api.instagram_review_post(selectedIgPost.post_id || selectedIgPost.id, 'reject');
    if (res?.ok) {
      if (window.mostrarToast) window.mostrarToast('Publicación rechazada', 'success', 'Instagram');
      await loadInstagramDrafts(currentIgFilter);
    } else {
      if (window.mostrarToast) window.mostrarToast(res?.error || 'Error al rechazar', 'error', 'Instagram');
      btnIgReject.disabled = false;
    }
  });

  async function generateInstagramImageNow() {
    if (!selectedIgPost || !window.pywebview?.api?.instagram_generate_image) return;
    const postId = await ensureIgDraft();
    if (!postId) return;
    if (btnIgGenComfy) btnIgGenComfy.disabled = true;
    if (btnIgCreateNow) btnIgCreateNow.disabled = true;
    if (igStatusMsg) igStatusMsg.textContent = '🎨 Generando imagen en ComfyUI Desktop local…';
    if (window.mostrarToast) window.mostrarToast('Generando imagen con ComfyUI...', 'info', 'ComfyUI');

    const prompt = igVisualPrompt?.value?.trim() || selectedIgPost.visual_prompt || selectedIgPost.topic || '';
    const usesReference = currentIgTemplate === 'cyra_reference' || currentIgTemplate === 'cyra_faceid';
    const reference = usesReference ? selectedIgReference : '';
    if (usesReference && !reference) {
      if (window.mostrarToast) window.mostrarToast('Seleccioná una imagen de CYRA como referencia', 'error', 'ComfyUI');
      if (btnIgGenComfy) btnIgGenComfy.disabled = false;
      if (btnIgCreateNow) btnIgCreateNow.disabled = false;
      return;
    }
    const res = await window.pywebview.api.instagram_generate_image(
      postId,
      prompt,
      currentIgTemplate,
      reference
    );
    if (res?.ok) {
      if (window.mostrarToast) window.mostrarToast('¡Imagen generada con ComfyUI!', 'success', 'ComfyUI');
      selectedIgPost.media_url = res.media_url;
      selectedIgPost.media_type = 'IMAGE';
      const src = await showIgPreviewMedia(res.media_url);
      const selectedCardImg = igGrid?.querySelector('.cyra-ig-card.is-selected .cyra-ig-card-img');
      if (selectedCardImg && src) selectedCardImg.src = src;
      await loadIgPostImages(postId);
      if (igStatusMsg) igStatusMsg.textContent = 'Imagen creada, asignada y agregada al historial de esta publicación.';
    } else {
      const errMsg = res?.error || 'Error al generar imagen con ComfyUI';
      if (window.mostrarToast) window.mostrarToast(errMsg, 'error', 'ComfyUI');
      if (igStatusMsg) igStatusMsg.textContent = `Error: ${errMsg}`;
    }
    if (btnIgGenComfy) btnIgGenComfy.disabled = false;
    if (btnIgCreateNow) btnIgCreateNow.disabled = false;
  }

  async function generateInstagramReelNow() {
    if (!selectedIgPost || !window.pywebview?.api?.instagram_generate_reel) return;
    const postId = await ensureIgDraft();
    if (!postId) return;
    const prompt = igVisualPrompt?.value?.trim() || selectedIgPost.visual_prompt || selectedIgPost.topic || '';
    if (prompt.length < 8) {
      if (window.mostrarToast) window.mostrarToast('Describí la escena del Reel con un poco más de detalle', 'error', 'Reels');
      return;
    }
    const duration = Number(igReelDuration?.value || 5);
    const useCyraVoice = Boolean(igUseCyraVoice?.checked);
    const narration = igReelNarration?.value?.trim() || '';
    const narrationWords = narration ? narration.split(/\s+/).filter(Boolean).length : 0;
    const recommendedWords = duration * 3;
    if (useCyraVoice && !narration) {
      if (window.mostrarToast) window.mostrarToast('Escribí el texto que CYRA debe decir', 'error', 'Voz de CYRA');
      return;
    }
    if (useCyraVoice && narrationWords > recommendedWords) {
      if (window.mostrarToast) window.mostrarToast(`La narración tiene ${narrationWords} palabras. Para ${duration} s usá hasta ${recommendedWords} para evitar que se corte.`, 'error', 'Voz de CYRA');
      return;
    }
    const usesReference = currentIgTemplate === 'cyra_reference' || currentIgTemplate === 'cyra_faceid';
    const reference = usesReference ? selectedIgReference : '';
    if (usesReference && !reference) {
      if (window.mostrarToast) window.mostrarToast('Seleccioná una imagen de CYRA como primer fotograma', 'error', 'Reels');
      return;
    }
    if (btnIgCreateReel) btnIgCreateReel.disabled = true;
    if (btnIgCreateNow) btnIgCreateNow.disabled = true;
    if (btnIgGenComfy) btnIgGenComfy.disabled = true;
    if (igStatusMsg) igStatusMsg.textContent = `🎬 CYRA está creando un Reel de ${duration} s. MiniMax H3 puede tardar varios minutos…`;
    if (window.mostrarToast) window.mostrarToast('Reel en proceso. La publicación seguirá como borrador.', 'info', 'ComfyUI · MiniMax H3');
    try {
      const res = await window.pywebview.api.instagram_generate_reel(postId, prompt, duration, reference, narration, useCyraVoice);
      if (res?.ok) {
        selectedIgPost.media_url = res.media_url;
        selectedIgPost.media_type = 'REELS';
        await showIgPreviewMedia(res.media_url);
        if (igPreviewTag) igPreviewTag.textContent = 'REEL · BORRADOR';
        const voiceInfo = res.narration?.voice
          ? ` Voz: ${res.narration.voice}${res.narration.fallback ? ' (respaldo)' : ''}.`
          : '';
        if (igStatusMsg) igStatusMsg.textContent = `Reel creado y asociado a esta publicación.${voiceInfo} Revísalo antes de publicar.`;
        if (window.mostrarToast) window.mostrarToast('¡Reel creado! Quedó guardado como borrador.', 'success', 'Reels');
      } else {
        const errMsg = res?.error || 'No se pudo generar el Reel con ComfyUI';
        if (igStatusMsg) igStatusMsg.textContent = `Error: ${errMsg}`;
        if (window.mostrarToast) window.mostrarToast(errMsg, 'error', 'Reels');
      }
    } catch (error) {
      const errMsg = error?.message || 'La generación del Reel se interrumpió';
      if (igStatusMsg) igStatusMsg.textContent = `Error: ${errMsg}`;
      if (window.mostrarToast) window.mostrarToast(errMsg, 'error', 'Reels');
    } finally {
      if (btnIgCreateReel) btnIgCreateReel.disabled = false;
      if (btnIgCreateNow) btnIgCreateNow.disabled = false;
      if (btnIgGenComfy) btnIgGenComfy.disabled = false;
    }
  }

  btnIgGenComfy?.addEventListener('click', generateInstagramImageNow);
  btnIgCreateNow?.addEventListener('click', generateInstagramImageNow);
  btnIgCreateReel?.addEventListener('click', generateInstagramReelNow);
  igUseCyraVoice?.addEventListener('change', () => {
    if (igReelNarration) igReelNarration.disabled = !igUseCyraVoice.checked;
  });
  igReelDuration?.addEventListener('change', () => {
    const seconds = Number(igReelDuration.value || 5);
    if (igReelVoiceHint) igReelVoiceHint.textContent = `Para ${seconds} segundos se recomiendan hasta ${seconds * 3} palabras.`;
  });

  btnIgPublish?.addEventListener('click', async () => {
    if (!selectedIgPost || !window.pywebview?.api?.instagram_publish_post) return;
    const postId = await ensureIgDraft();
    if (!postId) {
      if (window.mostrarToast) window.mostrarToast('No hay un borrador válido preparado para esta publicación', 'error', 'Instagram');
      return;
    }
    const confirm = window.confirm(`¿Publicar esta pieza inmediatamente en Instagram?`);
    if (!confirm) return;

    btnIgPublish.disabled = true;
    if (igStatusMsg) igStatusMsg.textContent = 'Enviando a Instagram Graph API…';

    const res = await window.pywebview.api.instagram_publish_post(postId);
    if (res?.ok) {
      if (window.mostrarToast) window.mostrarToast('¡Publicado exitosamente en Instagram!', 'success', 'Instagram');
      await loadInstagramDrafts(currentIgFilter);
    } else {
      const errMsg = res?.error || 'Error al publicar';
      if (window.mostrarToast) window.mostrarToast(errMsg, 'error', 'Error de publicación');
      if (igStatusMsg) igStatusMsg.textContent = `Error: ${errMsg}`;
      btnIgPublish.disabled = false;
    }
  });

  const btnIgSaveCaption = document.getElementById('btnIgSaveCaption');
  btnIgSaveCaption?.addEventListener('click', async () => {
    if (!selectedIgPost || !igPreviewCaption) return;
    const newCaption = igPreviewCaption.value.trim();
    if (!newCaption) {
      if (window.mostrarToast) window.mostrarToast('El texto de la publicación no puede estar vacío', 'error', 'Instagram');
      return;
    }
    const targetId = selectedIgPost.id;
    if (!targetId || !window.pywebview?.api?.instagram_update_caption) return;

    btnIgSaveCaption.disabled = true;
    const res = await window.pywebview.api.instagram_update_caption(targetId, newCaption);
    btnIgSaveCaption.disabled = false;

    if (res?.ok) {
      selectedIgPost.caption = newCaption;
      const selectedCardCaption = igGrid?.querySelector(`.cyra-ig-card[data-post-id="${selectedIgPost.id}"] .cyra-ig-card-caption`);
      if (selectedCardCaption) selectedCardCaption.textContent = newCaption;
      if (window.mostrarToast) window.mostrarToast('¡Texto guardado correctamente!', 'success', 'Instagram');
      if (igStatusMsg) igStatusMsg.textContent = 'Texto de la publicación actualizado.';
    } else {
      if (window.mostrarToast) window.mostrarToast(res?.error || 'No se pudo guardar el texto', 'error', 'Instagram');
    }
  });

  const btnIgNewPost = document.getElementById('btnIgNewPost');
  btnIgNewPost?.addEventListener('click', async () => {
    if (!window.pywebview?.api?.instagram_create_post) return;
    btnIgNewPost.disabled = true;
    if (igStatusMsg) igStatusMsg.textContent = 'Creando nueva publicación…';
    const res = await window.pywebview.api.instagram_create_post('Nueva publicación no planificada', '');
    btnIgNewPost.disabled = false;
    if (res?.ok) {
      if (window.mostrarToast) window.mostrarToast('¡Nueva publicación creada! Podés editar su texto e imagen.', 'success', 'Instagram');
      await loadInstagramDrafts(currentIgFilter);
      const newPostId = res.post_id || res.id;
      if (newPostId && igGrid) {
        const newCard = igGrid.querySelector(`.cyra-ig-card[data-post-id="${newPostId}"]`);
        if (newCard) newCard.click();
      }
    } else {
      if (window.mostrarToast) window.mostrarToast(res?.error || 'Error al crear la publicación', 'error', 'Instagram');
    }
  });

  const btnIgDelete = document.getElementById('btnIgDelete');
  btnIgDelete?.addEventListener('click', async () => {
    if (!selectedIgPost || !window.pywebview?.api?.instagram_delete_post) return;
    const confirmDelete = window.confirm('¿Estás seguro de eliminar esta publicación de la planificación?');
    if (!confirmDelete) return;

    btnIgDelete.disabled = true;
    const targetId = selectedIgPost.id || selectedIgPost.post_id;
    const res = await window.pywebview.api.instagram_delete_post(targetId);
    btnIgDelete.disabled = false;

    if (res?.ok) {
      if (window.mostrarToast) window.mostrarToast('Publicación eliminada de la planificación', 'info', 'Instagram');
      selectedIgPost = null;
      if (igPreviewContent) igPreviewContent.hidden = true;
      if (igPreviewEmpty) igPreviewEmpty.hidden = false;
      await loadInstagramDrafts(currentIgFilter);
    } else {
      if (window.mostrarToast) window.mostrarToast(res?.error || 'Error al eliminar la publicación', 'error', 'Instagram');
    }
  });
});
