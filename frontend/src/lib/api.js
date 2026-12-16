const rawBackendUrl = process.env.REACT_APP_BACKEND_URL?.trim();

// Same-origin /api routing keeps protected demo requests behind the server access gate.
export const BACKEND_URL = (rawBackendUrl || '').replace(/\/$/, '');
