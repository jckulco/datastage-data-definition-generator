import React, { useEffect, useState } from 'react';
import {
  Button, Dropdown, InlineLoading, InlineNotification, PasswordInput, TextInput, CodeSnippet, Accordion,
  AccordionItem,
} from '@carbon/react';
import { api } from '../api.js';

const CONFLICT_LABELS = {
  skip: 'Omitir si ya existe (seguro)', rename: 'Renombrar si ya existe', replace: 'Reemplazar si ya existe',
};
const LS_KEY = 'ddgen.watsonx';

export default function SendStep({ config, session, selection, onBack }) {
  const saved = JSON.parse(localStorage.getItem(LS_KEY) || '{}'); // solo project_id y región; NUNCA la API key
  const [apiKey, setApiKey] = useState('');
  const [projectId, setProjectId] = useState(saved.project_id ?? '');
  const [region, setRegion] = useState(config.regions.find((r) => r.id === (saved.region ?? 'ca-tor')) ?? config.regions[0]);
  const [conflict, setConflict] = useState('skip');
  const [preview, setPreview] = useState(null);
  const [check, setCheck] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const base = { session_id: session.session_id, schema: selection.schema, table: selection.table, name: selection.name, columns: selection.columns };
  const creds = { api_key: apiKey, project_id: projectId.trim(), region: region.id };

  useEffect(() => { api.preview(base).then(setPreview).catch((e) => setError(e.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { localStorage.setItem(LS_KEY, JSON.stringify({ project_id: projectId, region: region.id })); }, [projectId, region]);

  async function run(label, fn) {
    setBusy(label); setError(''); setResult(null);
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  const download = () => run('download', async () => {
    const blob = await api.download(base);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = `${preview?.metadata.name ?? selection.name}.zip`; a.click();
    URL.revokeObjectURL(a.href);
  });
  const test = () => run('test', async () => setCheck(await api.testWatsonx(creds)));
  const send = () => run('send', async () => setResult(await api.importWatsonx({ ...base, ...creds, conflict })));

  const ready = apiKey.length >= 20 && projectId.trim().length === 36;
  const finalName = preview?.metadata.name;
  const exists = check?.existing?.includes(finalName);

  return (
    <>
      <h2 className="step-title">3. Enviar a watsonx</h2>
      <p className="step-help">
        Se importará <strong>{finalName ?? selection.name}</strong> ({selection.columns.length} columnas) al proyecto de
        DataStage. La API key solo se usa durante la importación: no se guarda en disco ni en el navegador.
      </p>

      <div className="card">
        <div className="row">
          <PasswordInput id="key" labelText="API key de IBM Cloud" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
            autoComplete="off" helperText="El usuario dueño de la key debe ser miembro del proyecto (o de su Access Group)." />
          <TextInput id="pid" labelText="Project ID" value={projectId} onChange={(e) => setProjectId(e.target.value)}
            placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
            invalid={projectId.trim().length > 0 && projectId.trim().length !== 36} invalidText="Debe ser un UUID de 36 caracteres"
            helperText="Está en la URL del proyecto: …/projects/<ID>/" />
        </div>
        <div className="row">
          <Dropdown id="region" titleText="Región" label="Selecciona" items={config.regions} itemToString={(i) => i?.label ?? ''}
            selectedItem={region} onChange={({ selectedItem }) => { setRegion(selectedItem); setCheck(null); }}
            helperText="Es la del host del navegador: ca-tor.dai.cloud.ibm.com → Toronto" />
          <Dropdown id="conflict" titleText="Si ya existe uno con ese nombre" label="Selecciona" items={config.conflict_modes}
            itemToString={(i) => CONFLICT_LABELS[i] ?? i} selectedItem={conflict} onChange={({ selectedItem }) => setConflict(selectedItem)} />
        </div>

        {!config.cpdctl_found && (
          <InlineNotification kind="warning" lowContrast hideCloseButton title="cpdctl no encontrado"
            subtitle="Instálalo desde github.com/IBM/cpdctl/releases o define CPDCTL_PATH. Mientras tanto puedes descargar el ZIP." />
        )}
        {error && <InlineNotification kind="error" title="No se pudo completar" subtitle={error} lowContrast onCloseButtonClick={() => setError('')} />}
        {check && !error && (
          <InlineNotification kind="success" lowContrast hideCloseButton title="Conexión correcta"
            subtitle={`${check.existing.length} Data Definition(s) en el proyecto.${exists ? ` Ya existe «${finalName}».` : ''}`} />
        )}
        {result && (
          <InlineNotification kind={result.ok ? 'success' : 'error'} lowContrast hideCloseButton
            title={result.ok ? 'Importación verificada' : 'La importación no se pudo confirmar'} subtitle={result.summary} />
        )}

        <div className="actions">
          <Button kind="secondary" onClick={onBack}>Volver</Button>
          <Button kind="tertiary" onClick={download} disabled={!!busy}>Descargar ZIP</Button>
          <Button kind="tertiary" onClick={test} disabled={!ready || !!busy || !config.cpdctl_found}>Probar conexión</Button>
          <Button onClick={send} disabled={!ready || !!busy || !config.cpdctl_found}>Importar a watsonx</Button>
          {busy && <InlineLoading description={busy === 'send' ? 'Importando…' : busy === 'test' ? 'Comprobando…' : 'Preparando…'} />}
        </div>
      </div>

      <Accordion>
        <AccordionItem title="Vista previa del JSON del Data Definition">
          <CodeSnippet type="multi" feedback="Copiado" wrapText={false} maxCollapsedNumberOfRows={14} maxExpandedNumberOfRows={40}>
            {preview ? JSON.stringify(preview, null, 2) : 'Cargando…'}
          </CodeSnippet>
        </AccordionItem>
        {result?.log && (
          <AccordionItem title="Salida de cpdctl">
            <pre className="log">{result.log}</pre>
          </AccordionItem>
        )}
      </Accordion>
    </>
  );
}
