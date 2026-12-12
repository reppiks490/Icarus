/* Packaged, fixed-verb DOM operations. Never evaluate page-provided code. */
(() => {
  'use strict';
  const MAX = 8192;
  function applyAction(command) {
    const action = command?.action;
    const selector = command?.selector;
    if (!['dom.read', 'dom.fill', 'dom.click', 'dom.verify'].includes(action) ||
        typeof selector !== 'string' || !selector.trim() || selector.length > 300) {
      return { status: 'error', error: 'command_invalid' };
    }
    let element;
    try { element = document.querySelector(selector); }
    catch { return { status: 'error', error: 'selector_invalid' }; }
    if (!element) return { status: 'error', error: 'element_missing' };
    try {
      if (action === 'dom.fill') {
        if (!(element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement)) {
          return { status: 'error', error: 'not_editable' };
        }
        if (element.type === 'password' || element.type === 'file' || element.disabled || element.readOnly ||
            typeof command.value !== 'string' || command.value.length > MAX) {
          return { status: 'error', error: 'fill_refused' };
        }
        element.focus();
        element.value = command.value;
        element.dispatchEvent(new Event('input', { bubbles: true }));
        element.dispatchEvent(new Event('change', { bubbles: true }));
        return { status: 'ok', value: element.value.slice(0, MAX) };
      }
      if (action === 'dom.click') {
        if (!(element instanceof HTMLElement) || element.disabled || element.closest('[aria-disabled="true"]')) {
          return { status: 'error', error: 'click_refused' };
        }
        element.click();
        return { status: 'ok', clicked: true };
      }
      if (action === 'dom.read') {
        if (element instanceof HTMLInputElement && element.type === 'password') {
          return { status: 'error', error: 'secret_read_refused' };
        }
        const text = element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement ? element.value : element.textContent;
        return { status: 'ok', value: (text || '').slice(0, MAX) };
      }
      if (action === 'dom.verify') {
        const text = element.textContent || '';
        if (typeof command.value !== 'string' || command.value.length > MAX) {
          return { status: 'error', error: 'expected_value_invalid' };
        }
        return { status: text.includes(command.value) ? 'ok' : 'error', matched: text.includes(command.value) };
      }
    } catch { return { status: 'error', error: 'dom_operation_failed' }; }
    return { status: 'error', error: 'unsupported_action' };
  }
  // The browser extension invokes this through its isolated-world message channel.
  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message?.type !== 'icarus-dom-action') return false;
    sendResponse(applyAction(message.command));
    return false;
  });
})();
