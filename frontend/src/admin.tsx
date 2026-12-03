import { ArrowRight, Building2, Plus, Upload } from 'lucide-react';
import { useCallback, useState } from 'react';
import type { Audit, Client, ImportBatch, ImportRow, Member, Settings } from './api';
import { json } from './api';
import type { PageContext } from './pages';
import { DownloadButton } from './repository';
import { Badge, Field, Form, Heading, Message, Modal, Remote, Table, displayDate, list, nullable, value } from './ui';

export function AuditsPage({ api, audits, refreshAudits, selectAudit }: {
  api: Client; audits: Audit[]; refreshAudits: () => Promise<void>; selectAudit: (id: string) => void;
}) {
  const [create, setCreate] = useState(false);
  const close = useCallback(() => setCreate(false), []);
  return <><Heading title="Auditorías" subtitle="Selecciona el espacio de trabajo de tu comisión."
    actions={<button className="button primary" onClick={() => setCreate(true)}><Plus size={17} />Nueva auditoría</button>} />
    <div className="audit-cards">{audits.map((audit) => <article className="card audit-card" key={audit.id}>
      <header><span className="audit-icon"><Building2 size={20} /></span><Badge value={audit.stage} /></header>
      <span className="muted">{audit.code} · {audit.period}</span><h2>{audit.name}</h2><p>{audit.entity}</p>
      <button className="button secondary" onClick={() => selectAudit(audit.id)}>Seleccionar auditoría <ArrowRight size={16} /></button>
    </article>)}</div>
    {create && <Modal title="Nueva auditoría" close={close}><Form close={close} onSave={async (form) => {
      const audit = await api<Audit>('/audits', json('POST', { code: value(form, 'code'), name: value(form, 'name'), entity: value(form, 'entity'), period: value(form, 'period') }));
      await refreshAudits(); close(); selectAudit(audit.id);
    }}>
      <div className="form-grid"><Field label="Código"><input name="code" required maxLength={40} /></Field><Field label="Periodo"><input name="period" required maxLength={60} /></Field></div>
      <Field label="Nombre de la auditoría"><input name="name" required maxLength={250} /></Field>
      <Field label="Entidad auditada"><input name="entity" required maxLength={250} /></Field>
    </Form></Modal>}
  </>;
}

export function SettingsPage({ api, base }: PageContext) {
  const [member, setMember] = useState(false);
  const [notice, setNotice] = useState('');
  const close = useCallback(() => setMember(false), []);
  return <><Heading title="Configuración" subtitle="Calendario, integrantes e integraciones de esta auditoría." />
    {notice && <Message kind="info" value={notice} />}
    <Remote<Settings> api={api} path={`${base}/settings`}>{(settings, refresh) => <>
      <div className="detail-grid">
        <section className="card"><header className="card-header"><div><h2>Calendario de plazos</h2><p>Versión {settings.calendar_version} · America/Lima</p></div></header>
          {settings.role === 'jefe' ? <Form label="Guardar calendario" onSave={async (form) => {
            await api(`${base}/settings/calendar`, json('PUT', { holidays: list(form, 'holidays') }));
            setNotice('Calendario actualizado para los cargos que se registren a partir de ahora.'); refresh();
          }}>
            <Field label="Feriados (AAAA-MM-DD, uno por línea)"><textarea rows={4} name="holidays" defaultValue={settings.holidays.join('\n')} /></Field>
          </Form> : <div className="modal-body">{settings.holidays.join(' · ') || 'Sin feriados configurados.'}</div>}
        </section>
        <section className="card detail-card"><h2>Integraciones</h2><dl>
          <div><dt>Almacenamiento activo</dt><dd>Local · demostración</dd></div>
          <div><dt>Google Drive</dt><dd>{settings.drive_status === 'sin_configurar' ? 'Sin configurar' : 'Adaptador de lectura pendiente de integración'}</dd></div>
          <div><dt>OpenAI</dt><dd>{settings.ai_status === 'deshabilitada' ? 'Deshabilitada' : 'Configurada · sin verificación externa'}</dd></div>
          <div><dt>Inicio de sesión institucional</dt><dd>Pendiente</dd></div>
        </dl></section>
      </div>
      <Remote<Member[]> api={api} path={`${base}/members`}>{(members, update) => <section className="card">
        <header className="card-header"><div><h2>Integrantes de comisión</h2><p>Las membresías se aplican a esta auditoría.</p></div>
          {settings.role === 'jefe' && <button className="button secondary compact" onClick={() => setMember(true)}><Plus size={16} />Agregar integrante</button>}</header>
        <Table headings={['Nombre', 'Correo', 'Rol']} rows={members.map((person) => [person.name, person.email, person.role === 'jefe' ? 'Jefatura' : 'Integrante'])} />
        {member && <Modal title="Agregar integrante" close={close}><Form close={close} onSave={async (form) => {
          await api(`${base}/members`, json('POST', { email: value(form, 'email'), role: value(form, 'role') })); close(); update();
        }}>
          <Field label="Correo de una cuenta existente"><input name="email" type="email" required /></Field>
          <Field label="Rol"><select name="role"><option value="integrante">Integrante</option><option value="jefe">Jefatura</option></select></Field>
        </Form></Modal>}
      </section>}</Remote>
    </>}</Remote>
  </>;
}

export function ImportsPage({ api, base, download }: PageContext) {
  const [upload, setUpload] = useState(false);
  const [batch, setBatch] = useState('');
  const [offset, setOffset] = useState(0);
  const [edit, setEdit] = useState<ImportRow>();
  const close = useCallback(() => { setUpload(false); setBatch(''); setOffset(0); setEdit(undefined); }, []);
  return <><Heading title="Importación y migración" subtitle="Revisa registros históricos, valores originales e incidencias antes de confirmar."
    actions={<button className="button primary" onClick={() => setUpload(true)}><Upload size={17} />Previsualizar Excel</button>} />
    <Remote<ImportBatch[]> api={api} path={`${base}/imports`}>{(batches, refresh) => <>
      <section className="card"><Table headings={['Archivo', 'Formato', 'Fecha', 'Filas', 'Incidencias', 'Estado', 'Acción']} rows={batches.map((entry) => [
        <strong>{entry.filename}</strong>, entry.kind === 'indice' ? 'Índice documental' : 'Correspondencia',
        displayDate(entry.created), entry.counts.filas, entry.counts.incidencias, <Badge value={entry.counts.confirmado ? 'confirmada' : 'pendiente'} />,
        <button className="link-button" onClick={() => setBatch(entry.id)}>Ver conciliación</button>,
      ])} /></section>
      {upload && <Modal title="Previsualizar Excel" close={close}><Form close={close} label="Cargar vista previa" onSave={async (form) => {
        const kind = value(form, 'kind'); form.delete('kind');
        const result = await api<ImportBatch>(`${base}/imports/${kind}`, { method: 'POST', body: form });
        setUpload(false); setBatch(result.id); refresh();
      }}>
        <Field label="Formato"><select name="kind"><option value="correspondencia">Matriz de correspondencia (EP-MC)</option><option value="indice">Índice documental maestro</option></select></Field>
        <Field label="Archivo XLSX"><input name="file" type="file" accept=".xlsx" required /></Field>
      </Form></Modal>}
      {batch && <Modal title="Vista previa y conciliación" close={close}>
        <Remote<ImportBatch & { rows: ImportRow[] }> api={api} path={`${base}/imports/${batch}?offset=${offset}`}>{(preview, update) => <>
          <div className="modal-body"><strong>{preview.filename}</strong><p>{preview.counts.filas} filas · {preview.counts.incidencias} con incidencias</p>
            {preview.kind === 'indice' && <Message kind="info" value="La confirmación conserva el índice en el área histórica. La vinculación con originales de Drive sigue pendiente." />}
            <DownloadButton download={download} path={`${base}/imports/${batch}/report`} filename="conciliacion.xlsx" label="Descargar incidencias" /></div>
          <Table headings={['Hoja / fila', 'Valores y propuestas', 'Incidencias', 'Acción']} pageSize={10} rows={preview.rows.map((row) => [
            `${row.sheet} / ${row.row}`, <details><summary>Consultar datos</summary><pre>{JSON.stringify({ original: row.values, propuestas: row.proposed }, null, 2)}</pre></details>,
            row.issues.join(' · ') || '—',
            !preview.counts.confirmado && row.proposed.recibido ?
              <button className="link-button" onClick={() => setEdit(row)}>Editar recepción</button> : '—',
          ])} />
          {edit && <Form label="Guardar propuesta de recepción" onSave={async (form) => {
            await api(`${base}/imports/${batch}/rows/${edit.id}`, json('PUT', {
              received: nullable(form, 'received'), channel: value(form, 'channel'), sgd_codes: list(form, 'sgd'),
            }));
            setEdit(undefined); update();
          }}>
            <div className="form-grid"><Field label="Recepción propuesta"><input type="date" name="received" defaultValue={String(edit.proposed.recepcion || '')} /></Field>
              <Field label="Canal propuesto"><input name="channel" maxLength={60} defaultValue={String(edit.proposed.medio || '')} /></Field></div>
            <Field label="SGD propuestos"><input name="sgd" defaultValue={Array.isArray(edit.proposed.sgd) ? edit.proposed.sgd.join(', ') : ''} /></Field>
          </Form>}
          {preview.counts.filas > 100 && <div className="pagination"><button className="button secondary compact" disabled={offset === 0} onClick={() => setOffset(offset - 100)}>100 filas anteriores</button>
            <button className="button secondary compact" disabled={offset + 100 >= preview.counts.filas} onClick={() => setOffset(offset + 100)}>100 filas siguientes</button></div>}
          {!preview.counts.confirmado ? <Form label="Confirmar importación" onSave={async () => {
            await api(`${base}/imports/${batch}/confirm`, { method: 'POST' }); update(); refresh();
          }}><p className="muted">Las filas con incidencias se conservan para conciliación.</p></Form>
            : <div className="modal-body"><Message kind="info" value={preview.kind === 'indice' ? 'Lote histórico confirmado.' : `Importación confirmada. ${preview.counts.comunicaciones_creadas || 0} comunicaciones incorporadas.`} /></div>}
        </>}</Remote>
      </Modal>}
    </>}</Remote>
  </>;
}
