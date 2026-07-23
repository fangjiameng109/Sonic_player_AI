// API base URL - auto-detects dev vs production
// In production (Flask serves frontend), use relative paths
// In development (Vite dev server), point to Flask on port 8088
export const API_BASE = window.location.port === '8088' || window.location.port === ''
  ? ''  // Same origin - use relative paths
  : 'http://127.0.0.1:8088';

export function apiUrl(path) {
  return API_BASE + path;
}
