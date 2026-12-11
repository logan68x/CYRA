/* Scoped Telegram archive. This viewer never selects the desktop conversation
 * or offers a Telegram send action. All remote text is rendered as textContent. */
(() => {
  'use strict';
  let dialog, picker, status, messages, resetButton, confirmation, confirmButton;
  let rows = [], request = 0, resetTarget = null, resetBusy = false, loadedId = null;
  const api = () => window.pywebview && window.pywebview.api;
  const el = (tag, text, parent) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  };
  function build() {
    if (dialog) return;
    dialog = el('dialog', undefined, document.body);
    dialog.className = 'cyra-telegram-history';
    dialog.setAttribute('aria-labelledby', 'telegramHistoryTitle');
    const header = el('header', undefined, dialog);
    el('h2', 'Historial de Telegram', header).id = 'telegramHistoryTitle';
    const close = el('button', 'Cerrar', header);
    close.addEventListener('click', () => dialog.close());
    el('p', 'Cada cuenta, chat e hilo conserva su propio contexto. Esta vista no envía mensajes.', dialog);
    const label = el('label', 'Conversación', dialog);
    picker = el('select', undefined, label);
    picker.setAttribute('aria-label', 'Conversación de Telegram');
    picker.addEventListener('change', loadSelected);
    const actions = el('div', undefined, dialog);
    actions.className = 'telegram-history-actions';
    const refresh = el('button', 'Actualizar', actions);
    refresh.addEventListener('click', refreshList);
    resetButton = el('button', 'Reiniciar contexto seleccionado', actions);
    resetButton.disabled = true;
    resetButton.addEventListener('click', () => {
      if (resetBusy || picker.value !== loadedId) return;
      resetTarget = picker.value;
      confirmation.hidden = false;
      confirmButton.focus();
    });
    confirmation = el('div', undefined, dialog);
    confirmation.className = 'telegram-history-confirm';
    confirmation.hidden = true;
    el('p', '¿Reiniciar solamente esta conversación? Los mensajes anteriores quedarán archivados, pero CYRA no los usará para responder.', confirmation);
    confirmButton = el('button', 'Confirmar reinicio', confirmation);
    confirmButton.addEventListener('click', resetSelected);
    const cancel = el('button', 'Cancelar', confirmation);
    cancel.addEventListener('click', () => { confirmation.hidden = true; resetTarget = null; });
    status = el('p', '', dialog);
    status.setAttribute('role', 'status');
    messages = el('section', undefined, dialog);
    messages.className = 'telegram-history-messages';
    messages.setAttribute('aria-label', 'Mensajes de Telegram');
    dialog.addEventListener('close', () => { request++; resetTarget = null; confirmation.hidden = true; });
  }
  async function refreshList() {
    const ticket = ++request;
    loadedId = null;
    resetButton.disabled = true;
    confirmation.hidden = true;
    status.textContent = 'Cargando conversaciones…';
    messages.replaceChildren();
    try {
      const result = await api().telegram_history_list();
      if (ticket !== request) return;
      if (!result || !result.ok) throw new Error(result && result.error || 'No se pudo cargar el historial.');
      const previous = picker.value;
      rows = result.conversations || [];
      picker.replaceChildren();
      for (const row of rows) {
        const scope = row.scope || {};
        const detail = row.legacy ? 'archivo sin identificar' :
          `cuenta ${scope.account_id} · chat ${scope.conversation_id} · ${scope.thread_id ? 'hilo ' + scope.thread_id : 'sin hilo'}`;
        const option = el('option', `${row.title} · ${detail}`, picker);
        option.value = row.id;
      }
      if (rows.some(row => row.id === previous)) picker.value = previous;
      if (!rows.length) { status.textContent = 'Aún no hay mensajes de Telegram.'; return; }
      await loadSelected();
    } catch (error) {
      if (ticket === request) status.textContent = error.message || 'No se pudo cargar el historial.';
    }
  }
  async function loadSelected() {
    const id = picker.value, ticket = ++request;
    loadedId = null;
    resetTarget = null;
    confirmation.hidden = true;
    resetButton.disabled = true;
    messages.replaceChildren();
    status.textContent = 'Cargando mensajes…';
    try {
      const result = await api().telegram_history_load(id);
      if (ticket !== request || picker.value !== id) return;
      if (!result || !result.ok) throw new Error(result && result.error || 'No se pudo cargar la conversación.');
      const conv = result.conversation;
      loadedId = id;
      resetButton.disabled = !!conv.legacy || resetBusy;
      status.textContent = conv.legacy ? 'Archivo anterior: no se conocen los chats de origen. No se utiliza como contexto del bot.' :
        `Mostrando ${conv.messages.length} de ${conv.total} mensajes. Los marcados como archivados no forman parte del contexto actual.`;
      for (const message of conv.messages) {
        const article = el('article', undefined, messages);
        article.className = message.in_context ? 'is-current' : 'is-archived';
        const author = message.role === 'assistant' ? 'CYRA' :
          `${message.participant_name || 'Participante'}${message.participant_id ? ' [' + message.participant_id + ']' : ' [sin identificar]'}`;
        el('h3', `${author} · ${message.timestamp || ''}${message.in_context ? '' : ' · archivado'}`, article);
        el('p', message.content || '', article);
      }
      if (!conv.messages.length) el('p', 'Sin mensajes guardados.', messages);
    } catch (error) {
      if (ticket === request) status.textContent = error.message || 'No se pudo cargar la conversación.';
    }
  }
  async function resetSelected() {
    const id = resetTarget;
    if (!id || id !== picker.value || id !== loadedId || resetBusy) return;
    resetBusy = true;
    resetButton.disabled = true;
    confirmButton.disabled = true;
    confirmation.hidden = true;
    try {
      const result = await api().telegram_history_reset(id);
      if (!result || !result.ok) throw new Error(result && result.error || 'No se pudo reiniciar el contexto.');
      if (dialog.open && picker.value === id) await loadSelected();
    } catch (error) {
      if (picker.value === id) status.textContent = error.message || 'No se pudo reiniciar el contexto.';
    } finally {
      resetBusy = false;
      confirmButton.disabled = false;
      const selected = rows.find(row => row.id === picker.value);
      resetButton.disabled = !selected || selected.legacy || loadedId !== picker.value;
      resetTarget = null;
    }
  }
  window.cyraTelegramHistory = {
    async open() {
      build();
      if (!dialog.open) dialog.showModal();
      if (!api()) { status.textContent = 'El puente de CYRA todavía no está disponible.'; return; }
      await refreshList();
    },
    async refreshSummary() {
      const subtitle = document.getElementById('telegramChatSub');
      if (!subtitle || !api() || !api().telegram_history_list) return;
      try {
        const result = await api().telegram_history_list();
        if (result && result.ok) subtitle.textContent = `${result.conversations.length} conversaciones / archivos`;
      } catch (_) { subtitle.textContent = 'Historial no disponible'; }
    }
  };
})();
