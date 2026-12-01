// El token de acceso (solo modo nube) vive únicamente en sessionStorage: se borra al cerrar la pestaña.
// La API key de IBM Cloud NUNCA se guarda en ningún almacenamiento del navegador.
const TOKEN_KEY = 'ddgen.access';

export const auth = {
  get: () => sessionStorage.getItem(TOKEN_KEY) || '',
  set: (t) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

let unauthorizedHandler = () => {};

function authHeaders(extra = {}) {
  const t = auth.get();
  return t ? { ...extra, Authorization: `Bearer ${t}` } : extra;
}

async function errorDetail(res) {
  let detail = `Error ${res.status}`;
  try {
    const data = await res.json();
    detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
  } catch { /* respuesta sin JSON */ }
  return detail;
}

async function request(path, { method = 'GET', body, params, blob } = {}) {
  const url = new URL(path, window.location.origin);
  if (params) Object.entries(params).forEach(([k, v]) => v != null && v !== '' && url.searchParams.set(k, v));
  const res = await fetch(url, {
    method,
    headers: authHeaders(body ? { 'Content-Type': 'application/json' } : {}),
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    if (res.status === 401 && path !== '/api/access') unauthorizedHandler();
    throw new Error(await errorDetail(res));
  }
  return blob ? res.blob() : res.json();
}

export const api = {
  onUnauthorized: (fn) => { unauthorizedHandler = fn; },
  access: () => request('/api/access'),
  config: () => request('/api/config'),
  inspectDriver: (path) => request('/api/driver/inspect', { method: 'POST', body: { path } }),
  uploadDriver: async (file) => {
    const res = await fetch(`/api/driver/upload?filename=${encodeURIComponent(file.name)}`,
      { method: 'POST', body: file, headers: authHeaders() });
    if (!res.ok) {
      if (res.status === 401) unauthorizedHandler();
      throw new Error(await errorDetail(res));
    }
    return res.json();
  },
  connect: (body) => request('/api/connect', { method: 'POST', body }),
  disconnect: (session_id) => request('/api/disconnect', { method: 'POST', body: { session_id } }),
  tables: (session_id, schema) => request('/api/tables', { params: { session_id, schema } }),
  columns: (session_id, schema, table) => request('/api/columns', { params: { session_id, schema, table } }),
  preview: (body) => request('/api/preview', { method: 'POST', body }),
  download: (body) => request('/api/download', { method: 'POST', body, blob: true }),
  testWatsonx: (body) => request('/api/watsonx/test', { method: 'POST', body }),
  importWatsonx: (body) => request('/api/watsonx/import', { method: 'POST', body }),
};
