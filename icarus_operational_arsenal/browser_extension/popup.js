document.getElementById('bind').addEventListener('click', async () => {
  const status = document.getElementById('state');
  try {
    const result = await chrome.runtime.sendMessage({type: 'bind-active'});
    status.textContent = result.error ? 'Unavailable: ' + result.error : 'Bound to ' + result.origin;
  } catch (err) { status.textContent = 'Binding failed: ' + String(err.message || err); }
});
