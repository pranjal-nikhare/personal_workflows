// Deployment configuration for the standalone WFO/WFH Attendance frontend.
// You can override these defaults at build/deploy time via window.__MI_CONFIG__,
// or at runtime using the in-app Settings dialog (stored in localStorage).
export function getRuntimeConfig() {
  const globalCfg = window.__MI_CONFIG__ || {};
  const savedBaseUrl = localStorage.getItem('mi_api_base_url');
  const savedApiKey = localStorage.getItem('mi_api_key');

  const rawBaseUrl =
    (savedBaseUrl && savedBaseUrl.trim()) ||
    (globalCfg.apiBaseUrl && String(globalCfg.apiBaseUrl).trim()) ||
    (window.location.pathname.startsWith('/attendance/')
      ? window.location.origin
      : 'http://127.0.0.1:8000');

  return {
    apiBaseUrl: rawBaseUrl.replace(/\/+$/, ''),
    apiKey:
      savedApiKey !== null
        ? savedApiKey.trim()
        : (globalCfg.apiKey ? String(globalCfg.apiKey).trim() : ''),
  };
}
