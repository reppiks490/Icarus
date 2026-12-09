/* Native-message mission transport. Tab binding is initiated by the human. */
const NATIVE_HOST = 'com.icarus.operational_arsenal';
const ALLOWED_ACTIONS = new Set(['dom.read', 'dom.fill', 'dom.click', 'dom.verify']);
let port = null;
let binding = null;

function originOf(url) {
  try {
    const value = new URL(url);
    if (value.protocol !== 'https:' && !(value.protocol === 'http:' &&
         ['127.0.0.1', 'localhost'].includes(value.hostname))) return null;
    return value.origin;
  } catch { return null; }
}

async function runCommand(command) {
  if (!binding || command?.origin !== binding.origin ||
      !ALLOWED_ACTIONS.has(command?.action) || !Number.isInteger(binding.tabId) ||
      typeof command.selector !== 'string' || command.selector.length > 300) {
    return { status: 'error', error: 'scope_mismatch' };
  }
  const tab = await chrome.tabs.get(binding.tabId);
  if (originOf(tab.url) !== binding.origin) return { status: 'error', error: 'tab_navigated' };
  await chrome.scripting.executeScript({ target: { tabId: binding.tabId }, files: ['dom-actions.js'] });
  return chrome.tabs.sendMessage(binding.tabId, { type: 'icarus-dom-action', command });
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.type !== 'bind-active') return false;
  (async () => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const origin = originOf(tab?.url);
    if (!tab?.id || !origin) throw new Error('unsupported tab origin');
    if (port) port.disconnect();
    binding = {tabId: tab.id, origin};
    port = chrome.runtime.connectNative(NATIVE_HOST);
    port.onMessage.addListener(async (msg) => {
      if (msg?.type !== 'operation' || typeof msg.operation_id !== 'string') return;
      let result;
      try { result = await runCommand(msg); }
      catch (err) { result = {status: 'error', error: 'browser_operation_failed'}; }
      try { port.postMessage({type: 'result', operation_id: msg.operation_id, result}); } catch {}
    });
    port.onDisconnect.addListener(() => { port = null; });
    port.postMessage({type: 'hello', tab_id: binding.tabId, origin});
    return binding;
  })().then(reply).catch(e => reply({error: String(e.message || e)}));
  return true;
});
