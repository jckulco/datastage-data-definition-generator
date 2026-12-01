import React, { useState } from 'react';
import { Button, InlineLoading, InlineNotification, PasswordInput } from '@carbon/react';
import { api, auth } from './api.js';

/** Pantalla de acceso: solo aparece cuando el servidor tiene APP_ACCESS_TOKEN. */
export default function Login({ onSuccess, expired }) {
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError('');
    auth.set(token.trim());
    try {
      const r = await api.access();
      if (r.authorized) { onSuccess(); return; }
      auth.clear();
      setError('Token incorrecto.');
    } catch (err) {
      auth.clear();
      setError(err.message);
    } finally { setBusy(false); }
  }

  return (
    <div className="app-main" style={{ maxWidth: '32rem', margin: '4rem auto' }}>
      <h2 className="step-title">Acceso</h2>
      <p className="step-help">Este servidor requiere un token de acceso. Pídeselo a quien administra la aplicación.</p>
      <form className="card" onSubmit={submit}>
        {expired && !error && (
          <InlineNotification kind="warning" title="Sesión caducada" subtitle="Vuelve a ingresar el token." lowContrast hideCloseButton />
        )}
        <PasswordInput id="access-token" labelText="Token de acceso" value={token} autoComplete="off"
          onChange={(e) => setToken(e.target.value)} />
        {error && <InlineNotification kind="error" title="No se pudo entrar" subtitle={error} lowContrast hideCloseButton />}
        <div className="actions">
          <Button type="submit" disabled={busy || !token.trim()}>Entrar</Button>
          {busy && <InlineLoading description="Verificando…" />}
        </div>
      </form>
    </div>
  );
}
