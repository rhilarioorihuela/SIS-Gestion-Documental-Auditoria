import { ArrowRight, Building2, Plus, Upload, UserPlus } from 'lucide-react';
import { useCallback, useState } from 'react';
import type { Audit, Client, ImportBatch, ImportRow, Member, SecurityEvent, Settings, User } from './api';
import { json } from './api';
import type { PageContext } from './pages';
import { NewAuditDialog, ROLE_LABELS } from './lifecycle';
import { DownloadButton } from './repository';
import { Badge, Field, Form, Heading, Message, Modal, PasswordInput, Remote, Table, displayDate, isChief, list, nullable, value } from './ui';

const REGIONS = [
  'Amazonas', 'Áncash', 'Apurímac', 'Arequipa', 'Ayacucho', 'Cajamarca', 'Callao', 'Cusco', 'Huancavelica', 'Huánuco', 'Ica', 'Junín',
  'La Libertad', 'Lambayeque', 'Lima Metropolitana', 'Lima Provincias', 'Loreto', 'Madre de Dios', 'Moquegua', 'Pasco', 'Piura', 'Puno',
  'San Martín', 'Tacna', 'Tumbes', 'Ucayali',
];

const SUMMARY_LABELS: Record<string, string> = {
  comunicaciones_creadas: 'Comunicaciones creadas', recepciones_creadas: 'Recepciones', vinculos_creados: 'Vínculos respuesta → oficio',
  requerimientos_creados: 'Requerimientos con plazo', emitidas_existentes: 'Emitidas ya registradas', recibidas_existentes: 'Recibidas ya registradas',
  procesamientos: 'Procesamientos', paquetes: 'Paquetes', documentos: 'Documentos', ocurrencias: 'Ocurrencias',
  documentos_bytes_compartidos: 'Registros con bytes compartidos', oficios_conciliados: 'Oficios conciliados', oficios_creados: 'Oficios creados',
  requerimientos: 'Requerimientos creados', numerales: 'Numerales', relaciones: 'Relaciones importadas',
  relaciones_por_numeral: 'Relaciones por numeral', relaciones_a_nivel_oficio: 'Relaciones a nivel de oficio',
  relaciones_pendientes_clasificacion: 'Relaciones pendientes de clasificación', relaciones_pendientes: 'Relaciones pendientes',
  codigos_existentes: 'Códigos ya incorporados', filas_omitidas: 'Filas omitidas por incidencias',
};

export function ChangePassword({ api, forced, onChanged, close }: {
  api: Client; forced?: boolean; onChanged: (token: string, user: User) => void; close?: () => void;
}) {
  return <Form close={close} label="Cambiar contraseña" onSave={async (form) => {
    if (value(form, 'new') !== value(form, 'confirm')) throw new Error('La confirmación no coincide con la nueva contraseña.');
    const result = await api<{ token: string; user: User }>('/auth/password', json('POST', {
      current: String(form.get('current') ?? ''), new: String(form.get('new') ?? ''),
    }));
    onChanged(result.token, result.user);
  }}>
    <div className="password-form">
      <Field label={forced ? 'Contraseña temporal' : 'Contraseña actual'}><PasswordInput name="current" autoComplete="current-password" required /></Field>
      <Field label="Nueva contraseña"><PasswordInput name="new" autoComplete="new-password" required minLength={12} maxLength={128} /></Field>
      <Field label="Confirmar nueva contraseña"><PasswordInput name="confirm" autoComplete="new-password" required minLength={12} maxLength={128} /></Field>
      <div className="password-rules"><strong>Requisitos de la nueva contraseña</strong>
        <ul><li>Mínimo 12 caracteres.</li>
          <li>Al menos tres tipos: minúsculas, mayúsculas, números o símbolos.</li>
          <li>No debe incluir su nombre ni su correo.</li></ul></div>
    </div>
  </Form>;
}

export function AuditsPage({ api, audits, refreshAudits, selectAudit, user }: {
  api: Client; audits: Audit[]; refreshAudits: () => Promise<void>; selectAudit: (id: string) => void; user?: User;
}) {
  const [create, setCreate] = useState(false);
  const close = useCallback(() => setCreate(false), []);
  return <><Heading title="Auditorías de desempeño" subtitle="Cada auditoría tiene su código ADE, su comisión y avanza por etapas."
    actions={<button className="button primary" onClick={() => setCreate(true)}><Plus size={17} />Nueva auditoría</button>} />
    {!audits.length && <Message kind="info" value="Aún no integra ninguna auditoría. Registre una nueva como jefe de comisión o solicite su incorporación." />}
    <div className="audit-cards">{audits.map((audit) => <article className="card audit-card" key={audit.id}>
      <header><span className="audit-icon"><Building2 size={20} /></span><Badge value={audit.stage} /></header>
      <span className="muted">{audit.code} · {audit.period} · {ROLE_LABELS[audit.role || 'admin']}</span><h2>{audit.name}</h2><p>{audit.entity}</p>
      <div className="row-actions">
        {audit.role && <button className="button secondary" onClick={() => selectAudit(audit.id)}>Trabajar en esta auditoría <ArrowRight size={16} /></button>}
        <a className="button secondary" href={`#/ficha/${audit.id}`}>Ficha y etapas</a>
      </div>
    </article>)}</div>
    {create && <NewAuditDialog api={api} user={user} close={close} onCreated={async (audit) => {
      await refreshAudits(); close(); location.hash = `/ficha/${audit.id}`;
    }} />}
  </>;
}

function SecretNotice({ email, secret, close }: { email: string; secret: string; close: () => void }) {
  return <Modal title="Contraseña temporal" close={close}><div className="modal-body">
    <p>Entregue esta contraseña a <strong>{email}</strong> por un canal seguro. Se muestra una sola vez y deberá cambiarse en el primer ingreso.</p>
    <div className="secret-box">{secret}</div>
    <div className="form-actions"><button className="button primary" onClick={close}>Entendido</button></div>
  </div></Modal>;
}

export function UsersPage({ api, currentUser }: { api: Client; currentUser?: User }) {
  const [editing, setEditing] = useState<User | 'new'>();
  const [secret, setSecret] = useState<{ email: string; secret: string }>();
  const [error, setError] = useState('');
  const close = useCallback(() => setEditing(undefined), []);
  return <><Heading title="Usuarios y personas" subtitle="Registro de las personas que integran comisiones y de sus cuentas de acceso."
    actions={<button className="button primary" onClick={() => setEditing('new')}><UserPlus size={17} />Nueva persona</button>} />
    {error && <Message value={error} />}
    <Remote<User[]> api={api} path="/admin/users">{(users, refresh) => <>
      <section className="card"><Table pageSize={15} headings={['Nombres y apellidos', 'Código CGR · carrera', 'Correo', 'Cuenta', 'Estado', 'Último ingreso', 'Acciones']} rows={users.map((user) => [
        <div className="stack-sm"><strong>{user.name}</strong>
          <button className="link-button" onClick={() => setEditing(user)}>Editar datos</button></div>,
        user.cgr_code ? `${user.cgr_code} · ${user.career || '—'}` : <span className="muted">Sin código CGR</span>,
        user.email, user.is_admin ? 'Administración' : 'Usuario',
        <div className="stack-sm"><Badge value={user.active ? 'activa' : 'inactiva'} />{user.must_change_password && <Badge value="pendiente" />}</div>,
        displayDate(user.last_login),
        user.id === currentUser?.id ? <span className="muted">Su cuenta</span> : <div className="row-actions">
          <button className="link-button" onClick={async () => {
            setError('');
            try { await api(`/admin/users/${user.id}`, json('PUT', { name: user.name, is_admin: user.is_admin, active: !user.active })); refresh(); }
            catch (reason) { setError((reason as Error).message); }
          }}>{user.active ? 'Desactivar' : 'Reactivar'}</button>
          <button className="link-button" onClick={async () => {
            setError('');
            try {
              const result = await api<{ temporary_password: string }>(`/admin/users/${user.id}/reset-password`, { method: 'POST' });
              setSecret({ email: user.email, secret: result.temporary_password }); refresh();
            } catch (reason) { setError((reason as Error).message); }
          }}>Restablecer contraseña</button>
          <button className="link-button" onClick={async () => {
            setError('');
            try { await api(`/admin/users/${user.id}`, json('PUT', { name: user.name, is_admin: !user.is_admin, active: user.active })); refresh(); }
            catch (reason) { setError((reason as Error).message); }
          }}>{user.is_admin ? 'Quitar administración' : 'Dar administración'}</button>
        </div>,
      ])} /></section>
      {editing && <Modal title={editing === 'new' ? 'Nueva persona' : `Datos de ${editing.name}`} close={close}>
        <Form close={close} label={editing === 'new' ? 'Crear persona y cuenta' : 'Guardar'} onSave={async (form) => {
          const person = {
            name: value(form, 'name'), cgr_code: nullable(form, 'cgr_code'), career: nullable(form, 'career'),
            birth_date: nullable(form, 'birth_date'), phone: nullable(form, 'phone'),
          };
          if (editing === 'new') {
            const result = await api<{ user: User; temporary_password: string }>('/admin/users', json('POST', {
              ...person, email: value(form, 'email'), is_admin: form.get('is_admin') === 'on',
            }));
            setSecret({ email: result.user.email, secret: result.temporary_password });
          } else await api(`/admin/users/${editing.id}`, json('PUT', person));
          close(); refresh();
        }}>
          {editing === 'new' && <Field label="Correo institucional (usuario de ingreso)"><input name="email" type="email" required maxLength={250} /></Field>}
          <Field label="Nombres y apellidos completos"><input className="uppercase" name="name" required minLength={3} maxLength={150} defaultValue={editing === 'new' ? '' : editing.name} /></Field>
          <div className="form-grid">
            <Field label="Código CGR"><input className="uppercase" name="cgr_code" maxLength={30} defaultValue={editing === 'new' ? '' : editing.cgr_code || ''} /></Field>
            <Field label="Carrera profesional"><input className="uppercase" name="career" maxLength={150} defaultValue={editing === 'new' ? '' : editing.career || ''} /></Field>
            <Field label="Fecha de nacimiento (opcional)"><input name="birth_date" type="date" defaultValue={editing === 'new' ? '' : editing.birth_date || ''} /></Field>
            <Field label="Celular (opcional)"><input name="phone" maxLength={30} defaultValue={editing === 'new' ? '' : editing.phone || ''} /></Field>
          </div>
          <p className="muted">El código CGR y la carrera son obligatorios para integrar una comisión. La fecha de nacimiento y el celular solo los ven la jefatura, la supervisión y la administración.</p>
          {editing === 'new' && <label className="check-field"><input type="checkbox" name="is_admin" /> Cuenta de administración (gestiona personas y auditorías)</label>}
        </Form></Modal>}
    </>}</Remote>
    <Remote<SecurityEvent[]> api={api} path="/admin/security-events?limit=100">{(events) => <section className="card">
      <header className="card-header"><div><h2>Eventos de seguridad</h2><p>Ingresos, bloqueos y cambios de cuentas</p></div></header>
      <Table pageSize={10} headings={['Fecha', 'Evento', 'Cuenta', 'Dirección']} rows={events.map((event) => [
        new Date(event.created).toLocaleString('es-PE', { timeZone: 'America/Lima' }), event.event.replace(/_/g, ' '), event.email || '—', event.ip || '—',
      ])} />
    </section>}</Remote>
    {secret && <SecretNotice {...secret} close={() => setSecret(undefined)} />}
  </>;
}

export function SettingsPage({ api, base }: PageContext) {
  const [notice, setNotice] = useState('');
  return <><Heading title="Configuración" subtitle="Calendario de plazos e integraciones de esta auditoría." />
    {notice && <Message kind="info" value={notice} />}
    <Remote<Settings> api={api} path={`${base}/settings`}>{(settings, refresh) => <>
      <div className="detail-grid">
        <section className="card"><header className="card-header"><div><h2>Calendario de plazos</h2><p>Versión {settings.calendar_version} · America/Lima</p></div>
          <a className="button secondary compact" href="#/feriados">Ver feriados</a></header>
          {isChief(settings.role) ? <Form label="Guardar calendario" onSave={async (form) => {
            await api(`${base}/settings/calendar`, json('PUT', { holidays: list(form, 'holidays'), region: value(form, 'region') || null }));
            setNotice('Calendario actualizado. Los vencimientos de los requerimientos notificados se recalcularon.'); refresh();
          }}>
            <p className="muted">Los feriados nacionales y los días no laborables se registran en la página <a href="#/feriados">Feriados</a> y se aplican a todas las auditorías.</p>
            <Field label="Región de la entidad auditada (aplica sus feriados regionales)"><select name="region" defaultValue={settings.region || ''}>
              <option value="">Sin feriados regionales</option>
              {REGIONS.map((region) => <option key={region} value={region}>{region}</option>)}</select></Field>
            <Field label="Días adicionales solo para esta auditoría (AAAA-MM-DD, uno por línea)"><textarea rows={3} name="holidays" defaultValue={settings.holidays.join('\n')} /></Field>
          </Form> : <div className="modal-body"><p>Región de la entidad: <strong>{settings.region || 'sin feriados regionales'}</strong></p>
            <p>Días adicionales de esta auditoría: {settings.holidays.join(' · ') || 'ninguno'}.</p></div>}
        </section>
        <section className="card detail-card"><h2>Integraciones</h2><dl>
          <div><dt>Almacenamiento activo</dt><dd>Local (volumen del servidor)</dd></div>
          <div><dt>Google Drive</dt><dd>{settings.drive_status === 'sin_configurar' ? 'Sin configurar' : 'Adaptador de lectura pendiente de integración'}</dd></div>
          <div><dt>Lectura de oficios con IA (Claude)</dt><dd>{settings.claude_status === 'configurada' ? 'Configurada' : 'Sin clave'}</dd></div>
          <div><dt>OpenAI</dt><dd>{settings.ai_status === 'deshabilitada' ? 'Deshabilitada' : 'Configurada · sin verificación externa'}</dd></div>
          <div><dt>Inicio de sesión</dt><dd>{settings.auth_mode === 'local' ? 'Cuentas locales administradas' : settings.auth_mode === 'demo' ? 'Demostración' : 'Institucional (OIDC)'}</dd></div>
        </dl></section>
      </div>
      <section className="card"><header className="card-header"><div><h2>Comisión y etapas</h2>
        <p>La comisión, las órdenes de servicio y los entregables de cada etapa se gestionan en la ficha de la auditoría.</p></div>
        <a className="button secondary compact" href="#/ficha">Abrir ficha</a></header></section>
    </>}</Remote>
  </>;
}

function Summary({ counts }: { counts: ImportBatch['counts'] }) {
  const entries = Object.entries(counts).filter(([key, total]) => SUMMARY_LABELS[key] && typeof total === 'number' && total > 0);
  if (!entries.length) return null;
  return <ul className="detail-list">{entries.map(([key, total]) => <li key={key}>{SUMMARY_LABELS[key]}: <strong>{String(total)}</strong></li>)}</ul>;
}

const LINK_KINDS = ['responde', 'complementa', 'solicita_ampliacion', 'concede_ampliacion', 'adjunta', 'reitera', 'referencia'];

export function ImportsPage({ api, base, download }: PageContext) {
  const [upload, setUpload] = useState(false);
  const [batch, setBatch] = useState('');
  const [offset, setOffset] = useState(0);
  const [only, setOnly] = useState('');
  const [edit, setEdit] = useState<ImportRow>();
  const close = useCallback(() => { setUpload(false); setBatch(''); setOffset(0); setOnly(''); setEdit(undefined); }, []);
  return <><Heading title="Importación y migración" subtitle="Revisa registros históricos, valores originales e incidencias antes de confirmar."
    actions={<button className="button primary" onClick={() => setUpload(true)}><Upload size={17} />Previsualizar Excel</button>} />
    <Remote<ImportBatch[]> api={api} path={`${base}/imports`}>{(batches, refresh) => <>
      <section className="card"><Table headings={['Archivo', 'Formato', 'Fecha', 'Filas', 'Bloqueantes', 'Advertencias', 'Estado', 'Acción']} rows={batches.map((entry) => [
        <strong>{entry.filename}</strong>, entry.kind === 'indice' ? 'Índice documental' : 'Correspondencia',
        displayDate(entry.created), entry.counts.filas, entry.counts.incidencias, entry.counts.advertencias ?? '—',
        <Badge value={entry.counts.confirmado ? 'confirmada' : 'pendiente'} />,
        <button className="link-button" onClick={() => setBatch(entry.id)}>Ver conciliación</button>,
      ])} /></section>
      {upload && <Modal title="Previsualizar Excel" close={close}><Form close={close} label="Cargar vista previa" onSave={async (form) => {
        const kind = value(form, 'kind'); form.delete('kind');
        const result = await api<ImportBatch>(`${base}/imports/${kind}`, { method: 'POST', body: form });
        setUpload(false); setBatch(result.id); refresh();
      }}>
        <Field label="Formato"><select name="kind"><option value="correspondencia">Matriz de correspondencia (EP-MC)</option><option value="indice">Índice documental maestro</option></select></Field>
        <Field label="Archivo XLSX"><input name="file" type="file" accept=".xlsx" required /></Field>
        <p className="muted">Importe primero la matriz de correspondencia: así el índice concilia sus requerimientos con los oficios ya registrados. El Excel original no se modifica.</p>
      </Form></Modal>}
      {batch && <Modal title="Vista previa y conciliación" close={close}>
        <Remote<ImportBatch & { rows: ImportRow[]; total: number }> api={api} path={`${base}/imports/${batch}?offset=${offset}${only ? `&only=${only}` : ''}`}>{(preview, update) => <>
          <div className="modal-body"><strong>{preview.filename}</strong>
            <p>{preview.counts.filas} filas · {preview.counts.incidencias} con incidencias bloqueantes · {preview.counts.advertencias ?? 0} con advertencias</p>
            {preview.counts.confirmado ? <Summary counts={preview.counts} /> : <Message kind="info" value={preview.kind === 'indice'
              ? 'Al confirmar se crean procesamientos, paquetes, documentos históricos, requerimientos, numerales y relaciones importadas (sin verificar). Los códigos ya incorporados se omiten.'
              : 'Al confirmar se crean comunicaciones, recepciones, vínculos respuesta → oficio y requerimientos con su plazo. Las comunicaciones ya registradas por código se omiten.'} />}
            <div className="row-actions">
              <DownloadButton download={download} path={`${base}/imports/${batch}/report`} filename="conciliacion.xlsx" label="Descargar incidencias" />
              <select aria-label="Filtrar filas" value={only} onChange={(event) => { setOnly(event.target.value); setOffset(0); }}>
                <option value="">Todas las filas</option><option value="incidencias">Solo bloqueantes</option><option value="advertencias">Solo advertencias</option></select>
            </div></div>
          <Table headings={['Hoja / fila', 'Valores y propuestas', 'Incidencias', 'Acción']} pageSize={10} rows={preview.rows.map((row) => [
            `${row.sheet} / ${row.row}`, <details><summary>Consultar datos</summary><pre>{JSON.stringify({ original: row.values, propuestas: row.proposed }, null, 2)}</pre></details>,
            <div className="stack-sm">{row.issues.map((issue) => <span key={issue} className="badge badge-rose">{issue}</span>)}
              {row.warnings.map((warning) => <span key={warning} className="muted">⚠ {warning}</span>)}{!row.issues.length && !row.warnings.length && '—'}</div>,
            !preview.counts.confirmado && preview.kind === 'correspondencia' && (row.proposed.recibido || row.proposed.emitido) ?
              <button className="link-button" onClick={() => setEdit(row)}>Editar propuesta</button> : '—',
          ])} />
          {edit && <Form label="Guardar propuesta" onSave={async (form) => {
            await api(`${base}/imports/${batch}/rows/${edit.id}`, json('PUT', {
              received: nullable(form, 'received'), channel: value(form, 'channel'), sgd_codes: list(form, 'sgd'),
              link_kind: nullable(form, 'link_kind'), requerimiento: edit.proposed.emitido ? form.get('requerimiento') === 'on' : null,
            }));
            setEdit(undefined); update();
          }}>
            <p className="muted">Fila {edit.row}: las correcciones se guardan como propuesta; los valores originales del Excel se conservan.</p>
            {Boolean(edit.proposed.emitido) && <label className="check-field"><input type="checkbox" name="requerimiento" defaultChecked={Boolean(edit.proposed.requerimiento)} /> Registrar como requerimiento con plazo</label>}
            {Boolean(edit.proposed.recibido) && <>
              <div className="form-grid"><Field label="Recepción efectiva propuesta"><input type="date" name="received" defaultValue={String(edit.proposed.recepcion || '')} /></Field>
                <Field label="Canal propuesto"><input name="channel" maxLength={60} defaultValue={String(edit.proposed.medio || '')} /></Field></div>
              <Field label="Códigos SGD propuestos (pendientes de verificar)"><input name="sgd" defaultValue={Array.isArray(edit.proposed.sgd) ? edit.proposed.sgd.join(', ') : ''} /></Field>
              {edit.proposed.fila_oficio != null && <Field label="Vínculo con el oficio de la fila"><select name="link_kind" defaultValue={String(edit.proposed.vinculo || 'referencia')}>
                {LINK_KINDS.map((kind) => <option key={kind} value={kind}>{kind.replace(/_/g, ' ')}</option>)}</select></Field>}
            </>}
          </Form>}
          {preview.total > 100 && <div className="pagination"><button className="button secondary compact" disabled={offset === 0} onClick={() => setOffset(offset - 100)}>100 filas anteriores</button>
            <span>{offset + 1}–{Math.min(offset + 100, preview.total)} de {preview.total}</span>
            <button className="button secondary compact" disabled={offset + 100 >= preview.total} onClick={() => setOffset(offset + 100)}>100 filas siguientes</button></div>}
          {!preview.counts.confirmado ? <Form label="Confirmar importación" onSave={async () => {
            await api(`${base}/imports/${batch}/confirm`, { method: 'POST' }); update(); refresh();
          }}><p className="muted">Las filas con incidencias bloqueantes se conservan en staging para conciliación y no se incorporan.</p></Form>
            : <div className="modal-body"><Message kind="info" value="Importación confirmada. Revise el resumen y las advertencias." /></div>}
        </>}</Remote>
      </Modal>}
    </>}</Remote>
  </>;
}

