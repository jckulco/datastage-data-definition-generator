import React, { useEffect, useState } from 'react';
import {
  Button, Dropdown, FileUploaderButton, InlineNotification, InlineLoading, PasswordInput, TextInput,
} from '@carbon/react';
import { api } from '../api.js';

const fill = (tpl, v) => tpl.replace('{host}', v.host || 'localhost').replace('{port}', v.port || '').replace('{db}', v.db || '');

export default function ConnectStep({ config, onConnected }) {
  const presets = config.presets;
  const [preset, setPreset] = useState(presets[0]);
  const [jarPath, setJarPath] = useState('');
  const [driverClass, setDriverClass] = useState('');
  const [detected, setDetected] = useState([]);
  const [host, setHost] = useState('localhost');
  const [port, setPort] = useState(presets[0].port);
  const [db, setDb] = useState('');
  const [url, setUrl] = useState('');
  const [user, setUser] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const custom = !preset.bundled;

  useEffect(() => {
    setPort(preset.port);
    setError('');
  }, [preset]);

  useEffect(() => {
    if (preset.bundled) setUrl(fill(preset.url, { host, port, db }));
  }, [preset, host, port, db]);

  useEffect(() => {
    if (!custom || !jarPath.trim() || !jarPath.trim().endsWith('.jar')) return;
    const t = setTimeout(() => {
      api.inspectDriver(jarPath.trim()).then((r) => {
        setDetected(r.driver_classes);
        if (r.driver_classes.length) setDriverClass(r.driver_classes[0]);
      }).catch(() => setDetected([]));
    }, 400);
    return () => clearTimeout(t);
  }, [jarPath]);

  async function upload(file) {
    setBusy(true); setError('');
    try {
      const r = await api.uploadDriver(file);
      setJarPath(r.path);
      setDetected(r.driver_classes);
      if (r.driver_classes.length) setDriverClass(r.driver_classes[0]);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  async function connect() {
    setBusy(true); setError('');
    try {
      const res = await api.connect(custom
        ? { jar_paths: [jarPath.trim()], url: url.trim(), user, password, driver_class: driverClass || null }
        : { engine: preset.id, url: url.trim(), user, password });
      onConnected({ ...res, url: url.trim() });
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }

  return (
    <>
      <h2 className="step-title">1. Conectar a la fuente de datos</h2>
      <p className="step-help">
        Elige el motor de base de datos e indica los datos de conexión. La contraseña se usa solo para abrir la
        conexión y no se guarda en disco.
      </p>
      <div className="card">
        <div className="row">
          <Dropdown id="engine" titleText="Motor de base de datos" label="Selecciona" items={presets}
            itemToString={(i) => i?.label ?? ''} selectedItem={preset} onChange={({ selectedItem }) => setPreset(selectedItem)} />
          {custom ? (
            <TextInput id="jar" labelText="Ruta del driver JDBC (.jar)" value={jarPath}
              onChange={(e) => setJarPath(e.target.value)} placeholder="/ruta/al/driver.jar"
              helperText={detected.length ? `Clase detectada: ${detected[0]}` : 'Escribe la ruta o sube el archivo'} />
          ) : (
            <div className="driver-note">
              Driver incluido: se descarga de Maven Central la primera vez que te conectas.
            </div>
          )}
        </div>
        {custom && (
          <div className="row">
            <FileUploaderButton buttonLabel="Subir driver .jar" accept={['.jar']} disableLabelChanges
              labelText="Subir driver .jar" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          </div>
        )}
        {custom && detected.length > 1 && (
          <div className="row">
            <Dropdown id="driverClass" titleText="Clase del driver" label="Selecciona" items={detected}
              selectedItem={driverClass} onChange={({ selectedItem }) => setDriverClass(selectedItem)} />
          </div>
        )}
        {preset.bundled && (
          <div className="row">
            <TextInput id="host" labelText="Servidor" value={host} onChange={(e) => setHost(e.target.value)} />
            <TextInput id="port" labelText="Puerto" value={port} onChange={(e) => setPort(e.target.value)} />
            <TextInput id="db" labelText="Base de datos" value={db} onChange={(e) => setDb(e.target.value)} />
          </div>
        )}
        <div className="row">
          <TextInput id="url" labelText="URL JDBC" value={url} onChange={(e) => setUrl(e.target.value)}
            readOnly={!custom}
            helperText={custom ? 'Ej.: jdbc:mysql://host:3306/base' : 'Se arma con los campos de arriba'} />
        </div>
        <div className="row">
          <TextInput id="user" labelText="Usuario" value={user} onChange={(e) => setUser(e.target.value)} autoComplete="off" />
          <PasswordInput id="pwd" labelText="Contraseña" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password" />
        </div>
        {error && <InlineNotification kind="error" title="No se pudo conectar" subtitle={error} lowContrast hideCloseButton />}
        <div className="actions">
          <Button onClick={connect} disabled={busy || !url.trim() || (custom && !jarPath.trim())}>Conectar</Button>
          {busy && <InlineLoading description={custom ? 'Procesando…' : 'Conectando (la primera vez descarga el driver)…'} />}
        </div>
      </div>
    </>
  );
}
