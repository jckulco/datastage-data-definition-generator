import React, { useEffect, useState } from 'react';
import { Button, InlineNotification, Loading, Theme } from '@carbon/react';
import { api, auth } from './api.js';
import Login from './Login.jsx';
import ConnectStep from './steps/ConnectStep.jsx';
import TableStep from './steps/TableStep.jsx';
import SendStep from './steps/SendStep.jsx';

const STEPS = ['Conectar', 'Elegir tabla', 'Enviar a watsonx'];

export default function App() {
  const [config, setConfig] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [needLogin, setNeedLogin] = useState(false);
  const [expired, setExpired] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [step, setStep] = useState(0);
  const [session, setSession] = useState(null);
  const [selection, setSelection] = useState(null);

  async function boot() {
    setLoadError('');
    try {
      const a = await api.access();                 // público: dice si el servidor pide token
      setAuthRequired(a.auth_required);
      if (a.auth_required && !a.authorized) { auth.clear(); setNeedLogin(true); return; }
      setConfig(await api.config());
      setNeedLogin(false); setExpired(false);
    } catch (e) { setLoadError(e.message); }
  }

  useEffect(() => {
    api.onUnauthorized(() => {                      // 401 a media sesión: token inválido o rotado
      auth.clear(); setConfig(null); setSession(null); setSelection(null); setStep(0);
      setExpired(true); setNeedLogin(true);
    });
    boot();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function disconnect() {
    if (session) await api.disconnect(session.session_id).catch(() => {});
    setSession(null); setSelection(null); setStep(0);
  }

  async function logout() {
    await disconnect();
    auth.clear(); setConfig(null); setExpired(false); setNeedLogin(true);
  }

  if (loadError) return <div className="app-main"><InlineNotification kind="error" title="No se pudo cargar la aplicación" subtitle={loadError} hideCloseButton /></div>;
  if (needLogin) return <Theme theme="white"><Login expired={expired} onSuccess={boot} /></Theme>;
  if (!config) return <Loading withOverlay description="Cargando" />;

  return (
    <Theme theme="white">
      <div className="app-shell">
        <header className="app-header">
          <strong>IBM</strong><span>watsonx · Generador de Data Definitions para DataStage</span>
        </header>
        <div className="app-body">
          <nav className="app-side" aria-label="Pasos">
            <ol style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {STEPS.map((label, i) => {
                const reachable = i === 0 || (i === 1 && session) || (i === 2 && selection);
                return (
                  <li key={label} style={{ marginBottom: '.5rem' }}>
                    <Button kind={i === step ? 'primary' : 'ghost'} size="md" disabled={!reachable} onClick={() => setStep(i)}
                      style={{ width: '100%', justifyContent: 'flex-start' }}>
                      {i + 1}. {label}
                    </Button>
                  </li>
                );
              })}
            </ol>
            {session && (
              <div style={{ marginTop: '2rem' }}>
                <p className="muted" style={{ marginBottom: '.5rem' }}>{session.product}</p>
                <Button kind="danger--tertiary" size="sm" onClick={disconnect}>Desconectar</Button>
              </div>
            )}
            {authRequired && (
              <div style={{ marginTop: '1rem' }}>
                <Button kind="ghost" size="sm" onClick={logout}>Cerrar acceso</Button>
              </div>
            )}
          </nav>
          <main className="app-main">
            {step === 0 && <ConnectStep config={config} onConnected={(s) => { setSession(s); setSelection(null); setStep(1); }} />}
            {step === 1 && session && <TableStep session={session} selection={selection} onSelect={(s) => { setSelection(s); setStep(2); }} />}
            {step === 2 && session && selection && <SendStep config={config} session={session} selection={selection} onBack={() => setStep(1)} />}
          </main>
        </div>
        <footer className="app-footer">
          Creado por Julio César García Hernández ·{' '}
          <a href="https://www.linkedin.com/in/jcgarciahdz/" target="_blank" rel="noopener noreferrer">LinkedIn</a>
        </footer>
      </div>
    </Theme>
  );
}
