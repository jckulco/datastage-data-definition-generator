import React, { useEffect, useMemo, useState } from 'react';
import {
  Button, Dropdown, InlineLoading, InlineNotification, Search, Tag, DataTable, Table, TableHead, TableRow,
  TableHeader, TableBody, TableCell, TableContainer, TextInput,
} from '@carbon/react';
import { api } from '../api.js';

export default function TableStep({ session, selection, onSelect }) {
  const [schema, setSchema] = useState(session.schemas.includes('public') ? 'public' : session.schemas[0] ?? null);
  const [tables, setTables] = useState([]);
  const [filter, setFilter] = useState('');
  const [table, setTable] = useState(selection?.table ?? null);
  const [detail, setDetail] = useState(null);
  const [chosen, setChosen] = useState(new Set());
  const [name, setName] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setLoading(true); setError('');
    api.tables(session.session_id, schema).then((r) => setTables(r.tables)).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, [schema, session.session_id]);

  useEffect(() => {
    if (!table) return;
    setLoading(true); setError(''); setDetail(null);
    api.columns(session.session_id, schema, table).then((r) => {
      setDetail(r);
      setChosen(new Set(r.columns.map((c) => c.name)));
      setName(table);
    }).catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, [table]); // eslint-disable-line react-hooks/exhaustive-deps

  const visible = useMemo(() => tables.filter((t) => t.name.toLowerCase().includes(filter.toLowerCase())), [tables, filter]);
  const rows = (detail?.columns ?? []).map((c) => ({ ...c, id: c.name }));
  const unverified = rows.filter((r) => chosen.has(r.name) && !r.verified);

  const headers = [
    { key: 'name', header: 'Columna' }, { key: 'source', header: 'Tipo origen' }, { key: 'ds', header: 'Tipo DataStage' },
    { key: 'null', header: 'Nulo' }, { key: 'pk', header: 'PK' },
  ];
  const fmtSource = (c) => `${c.source_type}${c.size > 0 && c.size < 2147483647 ? `(${c.size}${c.scale ? ',' + c.scale : ''})` : ''}`;
  const fmtDs = (c) => c.ds_type + (c.ds_length ? `(${c.ds_length}${c.ds_scale ? ',' + c.ds_scale : ''})` : '');

  return (
    <>
      <h2 className="step-title">2. Elegir tabla y revisar columnas</h2>
      <p className="step-help">
        Conectado a <strong>{session.product}</strong>. Selecciona una tabla, revisa el mapeo de tipos y
        desmarca las columnas que no quieras incluir.
      </p>
      {error && <InlineNotification kind="error" title="Error" subtitle={error} lowContrast onCloseButtonClick={() => setError('')} />}
      <div className="split">
        <div className="card">
          <Dropdown id="schema" titleText="Esquema" label="Selecciona" items={session.schemas}
            selectedItem={schema} onChange={({ selectedItem }) => { setSchema(selectedItem); setTable(null); setDetail(null); }} />
          <div style={{ margin: '1rem 0 .5rem' }}>
            <Search size="md" labelText="Buscar tabla" placeholder="Buscar tabla…" value={filter} onChange={(e) => setFilter(e.target.value)} />
          </div>
          <div className="table-list" role="listbox" aria-label="Tablas">
            {visible.map((t) => (
              <button key={t.name} role="option" aria-selected={t.name === table} aria-current={t.name === table} onClick={() => setTable(t.name)}>
                {t.name} {t.type === 'VIEW' && <Tag size="sm" type="gray">vista</Tag>}
              </button>
            ))}
            {!visible.length && !loading && <p className="muted" style={{ padding: '1rem' }}>Sin tablas en este esquema.</p>}
          </div>
          {loading && <InlineLoading description="Cargando…" style={{ marginTop: '.5rem' }} />}
        </div>

        <div>
          {!detail && !loading && <div className="card muted">Selecciona una tabla de la lista.</div>}
          {detail && (
            <>
              <div className="card">
                <DataTable rows={rows} headers={headers} radio={false}>
                  {({ rows: r, headers: h, getHeaderProps, getRowProps, getTableProps }) => (
                    <TableContainer title={`${schema ? schema + '.' : ''}${table}`} description={`${chosen.size} de ${rows.length} columnas seleccionadas`}>
                      <Table {...getTableProps()} size="sm">
                        <TableHead>
                          <TableRow>
                            <th scope="col" style={{ width: '3rem' }}>
                              <input type="checkbox" aria-label="Seleccionar todas"
                                checked={chosen.size === rows.length}
                                onChange={(e) => setChosen(e.target.checked ? new Set(rows.map((x) => x.name)) : new Set())} />
                            </th>
                            {h.map((hh) => <TableHeader key={hh.key} {...getHeaderProps({ header: hh })}>{hh.header}</TableHeader>)}
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {r.map((row) => {
                            const c = rows.find((x) => x.id === row.id);
                            return (
                              <TableRow key={row.id} {...getRowProps({ row })}>
                                <TableCell>
                                  <input type="checkbox" aria-label={`Incluir ${c.name}`} checked={chosen.has(c.name)}
                                    onChange={(e) => { const n = new Set(chosen); e.target.checked ? n.add(c.name) : n.delete(c.name); setChosen(n); }} />
                                </TableCell>
                                <TableCell>{c.name}</TableCell>
                                <TableCell>{fmtSource(c)}</TableCell>
                                <TableCell>
                                  {fmtDs(c)} {!c.verified && <Tag size="sm" type="warm-gray" title="Tipo no verificado contra la plataforma">sin verificar</Tag>}
                                  {c.warning && <div className="muted">{c.warning}</div>}
                                </TableCell>
                                <TableCell>{c.nullable ? 'Sí' : 'No'}</TableCell>
                                <TableCell>{c.primary_key ? <Tag size="sm" type="blue">PK</Tag> : ''}</TableCell>
                              </TableRow>
                            );
                          })}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                </DataTable>
                {unverified.length > 0 && (
                  <InlineNotification kind="warning" lowContrast hideCloseButton title="Tipos sin verificar"
                    subtitle={`${unverified.length} columna(s) usan tipos que aún no se han probado contra watsonx. Importa primero a un proyecto de pruebas.`} />
                )}
              </div>
              <div className="card">
                <h4 style={{ marginTop: 0 }}>DDL reconstruido</h4>
                <p className="muted">JDBC no expone el DDL original; se reconstruye con los metadatos que reporta el motor.</p>
                <pre className="ddl">{detail.ddl}</pre>
              </div>
              <div className="card">
                <TextInput id="ddname" labelText="Nombre del Data Definition" value={name} onChange={(e) => setName(e.target.value)}
                  helperText="Se reemplazan espacios y caracteres especiales por «_»" />
                <div className="actions">
                  <Button disabled={!chosen.size || !name.trim()}
                    onClick={() => onSelect({ schema, table, name: name.trim(), columns: rows.filter((r) => chosen.has(r.name)).map((r) => r.name) })}>
                    Continuar
                  </Button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
