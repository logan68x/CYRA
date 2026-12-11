(function () {
  'use strict';

  const clock = document.getElementById('cyraHudClock');
  const date = document.getElementById('cyraHudDate');
  const sourceState = document.getElementById('esferaEstado');
  const hudState = document.getElementById('cyraHudState');

  const updateClock = () => {
    const now = new Date();
    if (clock) {
      clock.textContent = new Intl.DateTimeFormat('es-AR', {
        hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
      }).format(now);
    }
    if (date) {
      date.textContent = new Intl.DateTimeFormat('es-AR', {
        weekday: 'short', day: '2-digit', month: 'short', year: 'numeric'
      }).format(now).replace(/\./g, '').toUpperCase();
    }
  };

  const mirrorCoreState = () => {
    if (!sourceState || !hudState) return;
    const state = (sourceState.textContent || 'INACTIVO').trim().toUpperCase();
    hudState.textContent = state;
    hudState.dataset.state = state;
  };

  updateClock();
  mirrorCoreState();
  window.setInterval(updateClock, 1000);

  if (sourceState) {
    new MutationObserver(mirrorCoreState).observe(sourceState, {
      childList: true,
      characterData: true,
      subtree: true
    });
  }

  const apiReady = () => Boolean(window.pywebview && window.pywebview.api);

  const withApi = (callback) => {
    if (apiReady()) {
      callback(window.pywebview.api);
      return;
    }
    window.addEventListener('pywebviewready', () => callback(window.pywebview.api), { once: true });
  };

  // Respuesta de voz contextual: espera un instante para evitar activaciones accidentales.
  let voiceTimer = 0;
  let lastVoiceElement = null;
  let lastVoiceAt = 0;

  const speakInterfaceStatus = async (element) => {
    const message = element && element.dataset.cyraVoice;
    if (!message) return;
    const now = Date.now();
    if (element === lastVoiceElement && now - lastVoiceAt < 8000) return;
    lastVoiceElement = element;
    lastVoiceAt = now;

    // La voz contextual pertenece al sistema cognitivo: únicamente se usa el
    // motor nativo de CYRA, que respeta la voz elegida en Configuración.
    if (apiReady() && typeof window.pywebview.api.read_message_aloud === 'function') {
      try {
        await window.pywebview.api.read_message_aloud(message);
        return;
      } catch (_) { /* si falla CYRA, el icono permanece en silencio */ }
    }
  };

  document.querySelectorAll('[data-cyra-voice]').forEach((element) => {
    const scheduleVoice = () => {
      window.clearTimeout(voiceTimer);
      voiceTimer = window.setTimeout(() => speakInterfaceStatus(element), 650);
    };
    const cancelVoice = () => window.clearTimeout(voiceTimer);
    element.addEventListener('pointerenter', scheduleVoice);
    element.addEventListener('pointerleave', cancelVoice);
    element.addEventListener('focus', scheduleVoice);
    element.addEventListener('blur', cancelVoice);
  });

  const setBadge = (id, value) => {
    const badge = document.getElementById(id);
    if (!badge) return;
    const count = Math.max(0, Number(value) || 0);
    badge.textContent = count > 99 ? '99+' : String(count);
    badge.hidden = count === 0;
  };

  const refreshProductivityCounts = async (api) => {
    try {
      const [tasks, reminders, alarms] = await Promise.all([
        api.tareas_list(),
        api.recordatorios_list('reminder'),
        api.recordatorios_list('alarm')
      ]);
      const pendingTasks = tasks && tasks.ok
        ? (tasks.tareas || []).filter((task) => !task.done).length
        : 0;
      setBadge('cyraTaskCount', pendingTasks);
      setBadge('cyraReminderCount', reminders && reminders.ok ? (reminders.recordatorios || []).length : 0);
      setBadge('cyraAlarmCount', alarms && alarms.ok
        ? (alarms.recordatorios || []).filter((alarm) => alarm.enabled !== false).length
        : 0);
    } catch (_) {
      // Los accesos siguen disponibles aunque el contador no pueda actualizarse.
    }
  };

  const weatherKind = (data) => {
    const source = `${data.anim || ''} ${data.condicion || ''}`.toLowerCase();
    if (/torment|rayo|thunder/.test(source)) return 'storm';
    if (/nieve|snow/.test(source)) return 'snow';
    if (/lluv|rain|drizzle/.test(source)) return 'rain';
    if (/soleado|despejado|clear/.test(source)) return 'clear';
    return 'cloudy';
  };

  const renderWeatherPreview = (data) => {
    const glyph = document.getElementById('cyraWeatherGlyph');
    const temp = document.getElementById('cyraWeatherTemp');
    const condition = document.getElementById('cyraWeatherCondition');
    const city = document.getElementById('cyraWeatherCity');
    const humidity = document.getElementById('cyraWeatherHumidity');
    const wind = document.getElementById('cyraWeatherWind');
    if (!data || !data.ok) {
      if (glyph) glyph.dataset.weather = 'cloudy';
      if (condition) condition.textContent = 'DATOS NO DISPONIBLES';
      if (city) city.textContent = 'TOQUE PARA REINTENTAR';
      return;
    }
    if (glyph) glyph.dataset.weather = weatherKind(data);
    if (temp) temp.textContent = data.temp != null ? `${Math.round(data.temp)}°` : '--°';
    if (condition) condition.textContent = String(data.condicion || 'CLIMA ACTUAL').toUpperCase();
    if (city) city.textContent = String(data.ciudad || 'UBICACIÓN ACTUAL').toUpperCase();
    if (humidity) humidity.textContent = `HUM ${data.humedad != null ? Math.round(data.humedad) : '--'}%`;
    if (wind) wind.textContent = `VIE ${data.viento != null ? Math.round(data.viento) : '--'} KM/H`;
  };

  const refreshWeatherPreview = async (api) => {
    try {
      let data = null;
      if (typeof api.clima_get === 'function') data = await api.clima_get(false);
      if ((!data || !data.ok) && typeof api.get_clima_data === 'function') data = await api.get_clima_data();
      renderWeatherPreview(data);
    } catch (_) {
      renderWeatherPreview({ ok: false });
    }
  };

  const setStartupUiState = (state) => {
    const checkbox = document.getElementById('cfgStartWithWindows');
    const status = document.getElementById('cfgStartupStatus');
    if (checkbox) checkbox.checked = Boolean(state && state.enabled);
    if (status) {
      if (state && state.error) {
        status.textContent = `No disponible: ${state.error}`;
        status.style.color = '#f87171';
      } else if (state && state.enabled) {
        status.textContent = 'Activo · CYRA se iniciará con su sesión de Windows';
        status.style.color = '#4ade80';
      } else {
        status.textContent = 'Desactivado · CYRA se abre manualmente';
        status.style.color = '';
      }
    }
  };

  const setupStartupChoice = async (api) => {
    if (typeof api.get_startup_settings !== 'function') return;
    try {
      const state = await api.get_startup_settings();
      setStartupUiState(state);
      if (!state || !state.ok || !state.prompt_required) return;
      const overlay = document.getElementById('startupPromptOverlay');
      if (overlay) window.setTimeout(() => {
        const freeSetup = document.getElementById('freeSetupOverlay');
        if (!freeSetup || freeSetup.classList.contains('hidden')) overlay.classList.remove('hidden');
      }, 2200);
    } catch (_) { /* la configuración general continúa disponible */ }
  };

  const applyStartupChoice = async (enabled) => {
    const overlay = document.getElementById('startupPromptOverlay');
    const status = document.getElementById('startupPromptStatus');
    const enableButton = document.getElementById('btnStartupEnable');
    const laterButton = document.getElementById('btnStartupLater');
    if (!apiReady() || typeof window.pywebview.api.set_start_with_windows !== 'function') return;
    if (enableButton) enableButton.disabled = true;
    if (laterButton) laterButton.disabled = true;
    if (status) status.textContent = enabled ? 'Activando protocolo de inicio…' : 'Guardando preferencia…';
    try {
      const result = await window.pywebview.api.set_start_with_windows(Boolean(enabled), true);
      if (!result || !result.ok) throw new Error((result && result.error) || 'No se pudo guardar la preferencia.');
      setStartupUiState(result);
      if (status) status.textContent = enabled ? 'Inicio automático activado.' : 'Puede activarlo más adelante en Configuración.';
      window.setTimeout(() => overlay && overlay.classList.add('hidden'), 650);
    } catch (error) {
      if (status) {
        status.textContent = error.message || 'No se pudo guardar la preferencia.';
        status.style.color = '#f87171';
      }
      if (enableButton) enableButton.disabled = false;
      if (laterButton) laterButton.disabled = false;
    }
  };

  const startupEnable = document.getElementById('btnStartupEnable');
  const startupLater = document.getElementById('btnStartupLater');
  if (startupEnable) startupEnable.addEventListener('click', () => applyStartupChoice(true));
  if (startupLater) startupLater.addEventListener('click', () => applyStartupChoice(false));

  const setFreeSetupStatus = (state) => {
    const values = {
      freeSetupGemini: [Boolean(state && state.gemini), 'CONFIGURADO', 'PENDIENTE'],
      freeSetupGoogle: [Boolean(state && state.google), 'CONECTADO', state && state.google_credentials ? 'FALTA AUTORIZAR' : 'OPCIONAL'],
      freeSetupTelegram: [Boolean(state && state.telegram), 'CONECTADO', 'OPCIONAL'],
    };
    Object.entries(values).forEach(([id, value]) => {
      const element = document.getElementById(id);
      if (!element) return;
      element.textContent = value[0] ? value[1] : value[2];
      element.classList.toggle('is-ready', value[0]);
    });
  };

  const rememberFreeSetup = async (seen) => {
    if (apiReady() && typeof window.pywebview.api.set_free_setup_seen === 'function') {
      try { await window.pywebview.api.set_free_setup_seen(Boolean(seen)); } catch (_) {}
    }
  };

  const openFreeSetupService = async (service) => {
    const overlay = document.getElementById('freeSetupOverlay');
    if (service === 'gemini') {
      overlay?.classList.add('hidden');
      document.getElementById('configOverlay')?.classList.remove('hidden');
      document.querySelector('.cfg-tab-btn[data-tab="tab-api"]')?.click();
      window.setTimeout(() => document.getElementById('cfgGemini')?.focus(), 180);
      await rememberFreeSetup(true);
      return;
    }
    overlay?.classList.add('hidden');
    if (service === 'google') document.getElementById('btnGoogle')?.click();
    if (service === 'telegram') {
      document.getElementById('telegramOverlay')?.classList.remove('hidden');
      if (typeof window.tgLoadSettings === 'function') window.tgLoadSettings();
    }
    await rememberFreeSetup(true);
  };

  const setupFreeOnboarding = async (api) => {
    if (typeof api.get_free_setup_status !== 'function') return;
    try {
      const state = await api.get_free_setup_status();
      setFreeSetupStatus(state);
      if (!state || !state.ok || !state.is_free || !state.prompt_required) return;
      const overlay = document.getElementById('freeSetupOverlay');
      if (overlay) window.setTimeout(() => overlay.classList.remove('hidden'), 450);
    } catch (_) { /* CYRA puede continuar aunque el asistente no responda */ }
  };

  document.querySelectorAll('[data-free-setup]').forEach(button => button.addEventListener('click', () => openFreeSetupService(button.dataset.freeSetup)));
  document.getElementById('btnFreeSetupGemini')?.addEventListener('click', () => openFreeSetupService('gemini'));
  document.getElementById('btnFreeSetupLater')?.addEventListener('click', () => {
    document.getElementById('freeSetupOverlay')?.classList.add('hidden');
    rememberFreeSetup(false);
  });
  document.getElementById('btnFreeSetupGuide')?.addEventListener('click', async () => {
    const status = document.getElementById('freeSetupStatus');
    if (!apiReady() || typeof window.pywebview.api.open_free_setup_guide !== 'function') return;
    const result = await window.pywebview.api.open_free_setup_guide();
    if (status) status.textContent = result && result.ok ? 'Guía abierta en el navegador.' : ((result && result.error) || 'No se pudo abrir la guía.');
  });
  if (new URLSearchParams(window.location.search).get('cyra_onboarding_preview') === '1') {
    setFreeSetupStatus({ gemini: false, google: false, telegram: false });
    window.setTimeout(() => document.getElementById('freeSetupOverlay')?.classList.remove('hidden'), 120);
  }

  withApi((api) => {
    refreshProductivityCounts(api);
    refreshWeatherPreview(api);
    setupFreeOnboarding(api);
    setupStartupChoice(api);
    window.setInterval(() => refreshProductivityCounts(api), 30000);
  });

  document.querySelectorAll('.cyra-quick-action').forEach((button) => {
    button.addEventListener('click', () => {
      if (apiReady()) window.setTimeout(() => refreshProductivityCounts(window.pywebview.api), 1200);
    });
  });

  ['tareasOverlay', 'recordatoriosOverlay', 'climaOverlay'].forEach((overlayId) => {
    const overlay = document.getElementById(overlayId);
    if (!overlay) return;
    new MutationObserver(() => {
      if (!overlay.classList.contains('hidden') || !apiReady()) return;
      refreshProductivityCounts(window.pywebview.api);
      if (overlayId === 'climaOverlay') refreshWeatherPreview(window.pywebview.api);
    }).observe(overlay, { attributes: true, attributeFilter: ['class'] });
  });

  window.addEventListener('focus', () => {
    if (apiReady()) refreshProductivityCounts(window.pywebview.api);
  });

  window.refreshCyraDashboardWidgets = () => {
    if (!apiReady()) return;
    refreshProductivityCounts(window.pywebview.api);
    refreshWeatherPreview(window.pywebview.api);
  };
})();
