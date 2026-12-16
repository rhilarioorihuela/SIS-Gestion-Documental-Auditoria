import { CheckCircle2, Circle, CircleDot, Pencil, Users } from 'lucide-react';
import { useCallback, useState } from 'react';
import type { BoardSummary, Audit, Client, CommissionEntry, CommissionInput, Member, Overview, Person, StageView, SupervisionSummary, User } from './api';
import { json } from './api';
import { Badge, Field, Form, Heading, Message, Modal, Remote, Table, displayDate, isChief, nullable, value } from './ui';

export const ROLE_LABELS: Record<string, string> = {
  supervisor: 'Supervisor(a)', jefe: 'Jefe(a) de Comisión', integrante: 'Integrante', admin: 'Administración',
};
const MAX_MEMBERS = 4;

/** Selección de supervisor, jefe e integrantes (1 a 4) desde el registro de personas. */
export function CommissionFields({ people, initial, fixedChief }: {
  people: Person[]; initial?: Partial<CommissionInput>; fixedChief?: User;
}) {
  const [members, setMembers] = useState<string[]>(initial?.member_ids?.length ? initial.member_ids : ['']);
  const option = (person: Person) => <option key={person.id} value={person.id}>{person.name} · {person.cgr_code} · {person.career}</option>;
  return <fieldset className="commission-fields"><legend>Comisión de auditoría</legend>
    {!people.length && <Message kind="info" value="No hay personas registradas con código CGR y carrera. La administración debe registrarlas en Usuarios." />}
    <Field label="Supervisor(a)"><select name="supervisor_id" required defaultValue={initial?.supervisor_id || ''}>
      <option value="">Seleccione…</option>{people.map(option)}</select></Field>
    {fixedChief ? <><input type="hidden" name="chief_id" value={fixedChief.id} />
      <Field label="Jefe(a) de Comisión"><input value={`${fixedChief.name} (usted)`} disabled /></Field></>
      : <Field label="Jefe(a) de Comisión"><select name="chief_id" required defaultValue={initial?.chief_id || ''}>
        <option value="">Seleccione…</option>{people.map(option)}</select></Field>}
    {members.map((member, index) => <div className="member-row" key={index}>
      <Field label={`Integrante ${index + 1}`}><select name="member_ids" required={index === 0} value={member}
        onChange={(event) => setMembers(members.map((entry, position) => position === index ? event.target.value : entry))}>
        <option value="">Seleccione…</option>{people.map(option)}</select></Field>
      {members.length > 1 && <button type="button" className="link-button" onClick={() => setMembers(members.filter((_, position) => position !== index))}>Quitar</button>}
    </div>)}
    {members.length < MAX_MEMBERS && <button type="button" className="link-button" onClick={() => setMembers([...members, ''])}>+ Agregar integrante</button>}
    <p className="muted">Siempre debe haber un supervisor, un jefe de comisión y de 1 a {MAX_MEMBERS} integrantes. Una persona no puede ocupar dos posiciones.</p>
  </fieldset>;
}

export function commissionData(form: FormData): CommissionInput {
  return {
    supervisor_id: value(form, 'supervisor_id'), chief_id: value(form, 'chief_id'),
    member_ids: form.getAll('member_ids').map(String).filter(Boolean),
  };
}

function currentCommission(entries: CommissionEntry[], part: number): CommissionInput {
  const scoped = entries.filter((entry) => entry.part === part);
  return {
    supervisor_id: scoped.find((entry) => entry.role === 'supervisor')?.user_id || '',
    chief_id: scoped.find((entry) => entry.role === 'jefe')?.user_id || '',
    member_ids: scoped.filter((entry) => entry.role === 'integrante').map((entry) => entry.user_id),
  };
}

export function NewAuditDialog({ api, user, close, onCreated }: {
  api: Client; user?: User; close: () => void; onCreated: (audit: Audit) => void;
}) {
  return <Modal title="Nueva auditoría de desempeño" close={close}>
    <Remote<Person[]> api={api} path="/people">{(people) => <Form close={close} label="Crear auditoría" onSave={async (form) => {
      const audit = await api<Audit>('/audits', json('POST', {
        entity: value(form, 'entity'), name: value(form, 'name'), period: value(form, 'period'), commission: commissionData(form),
      }));
      onCreated(audit);
    }}>
      <Message kind="info" value="El código (ADE-año-correlativo) lo asigna el sistema. La auditoría inicia en «Por iniciar»; las órdenes de servicio se registran cuando estén disponibles." />
      <Field label="Entidad"><input name="entity" required maxLength={250} /></Field>
      <Field label="Materia general de control (tentativa)"><textarea name="name" required maxLength={250} rows={2} /></Field>
      <Field label="Periodo auditado"><input name="period" required maxLength={60} placeholder="p. ej. 2024-2025" /></Field>
      <CommissionFields people={people} fixedChief={user?.is_admin ? undefined : user} />
    </Form>}</Remote>
  </Modal>;
}

function StageIcon({ status }: { status: StageView['status'] }) {
  if (status === 'completada') return <CheckCircle2 size={22} />;
  if (status === 'en_curso') return <CircleDot size={22} />;
  return <Circle size={22} />;
}

async function uploadOptional(api: Client, base: string, form: FormData, field: string) {
  const file = form.get(field);
  if (!(file instanceof File) || !file.size) return null;
  const body = new FormData();
  body.set('file', file);
  body.set('group', '04_DOCUMENTOS_COMISION');
  const result = await api<{ document: { id: string } }>(`${base}/documents`, { method: 'POST', body });
  return result.document.id;
}

function CloseStage({ api, base, stage, overview, people, close, done }: {
  api: Client; base: string; stage: StageView; overview: Overview; people: Person[]; close: () => void; done: () => void;
}) {
  const toPart2 = stage.id === 'planeamiento';
  const numberOptional = stage.id === 'ejecucion';
  return <Modal title={`Cerrar ${stage.label}: ${stage.deliverable}`} close={close}><Remote<BoardSummary[]> api={api} path={`${base}/board`}>{(boards) => {
    const board = boards.find((entry) => entry.stage === stage.id);
    if (board && board.parts > 0 && board.progress < 90) return <div className="editor"><Message value={`El tablero del ${stage.deliverable} va en ${board.progress.toLocaleString('es-PE')} %. La etapa se puede cerrar desde 90 %.`} />
      <div className="form-actions"><button className="button secondary" onClick={close}>Entendido</button><a className="button primary" href="#/tablero">Ir al tablero</a></div></div>;
    return <Form close={close} label="Cerrar etapa" onSave={async (form) => {
    if (!confirm(`Se registrará el ${stage.deliverable} y la auditoría pasará a la siguiente etapa. Las etapas no se pueden retroceder. ¿Continuar?`)) return;
    const document_id = await uploadOptional(api, base, form, 'document');
    const notification_document_id = await uploadOptional(api, base, form, 'notification_document');
    await api(`${base}/stage/close`, json('POST', {
      number: nullable(form, 'number'), approved_on: value(form, 'approved_on'), notified_on: nullable(form, 'notified_on'),
      document_id, notification_document_id, notes: value(form, 'notes'),
      ...(toPart2 ? { commission: commissionData(form) } : {}),
    }));
    done();
  }}>
    <div className="form-grid">
      <Field label={`N.° del ${stage.deliverable}${numberOptional ? ' (si tiene)' : ''}`}><input name="number" required={!numberOptional} maxLength={120} /></Field>
      <Field label="Fecha de aprobación"><input name="approved_on" type="date" required /></Field>
    </div>
    <Field label={`${stage.deliverable} aprobado (archivo)`}><input name="document" type="file" /></Field>
    <fieldset className="commission-fields"><legend>Notificación (opcional, puede registrarse después)</legend>
      <div className="form-grid"><Field label="Fecha de notificación"><input name="notified_on" type="date" /></Field>
        <Field label="Documento que acredita la notificación"><input name="notification_document" type="file" /></Field></div>
    </fieldset>
    <Field label="Observaciones"><textarea name="notes" rows={2} maxLength={3000} /></Field>
    {toPart2 && <><Message kind="info" value="Se inicia la Parte 2 (Planificación, Ejecución y Elaboración de Informe). Confirme la comisión que continúa o modifíquela." />
      <CommissionFields people={people} initial={currentCommission(overview.commission, 1)} /></>}
    {board && board.parts > 0 && board.progress < 100 && <Message kind="info" value={`El tablero va en ${board.progress.toLocaleString('es-PE')} %. Podrá seguir completándolo después de cerrar la etapa.`} />}
  </Form>;
  }}</Remote></Modal>;
}

function NotificationDialog({ api, base, stage, close, done }: {
  api: Client; base: string; stage: StageView; close: () => void; done: () => void;
}) {
  const milestone = stage.milestone!;
  return <Modal title={`Notificación del ${stage.deliverable}`} close={close}><Form close={close} onSave={async (form) => {
    const notification_document_id = await uploadOptional(api, base, form, 'notification_document');
    await api(`${base}/milestones/${stage.id}`, json('PUT', {
      number: nullable(form, 'number'), notified_on: nullable(form, 'notified_on'), notes: value(form, 'notes'),
      ...(notification_document_id ? { notification_document_id } : {}),
    }));
    done();
  }}>
    <div className="form-grid"><Field label="Número"><input name="number" defaultValue={milestone.number || ''} maxLength={120} /></Field>
      <Field label="Fecha de notificación"><input name="notified_on" type="date" defaultValue={milestone.notified_on || ''} /></Field></div>
    <Field label="Documento que acredita la notificación"><input name="notification_document" type="file" /></Field>
    <Field label="Observaciones"><textarea name="notes" rows={2} defaultValue={milestone.notes} maxLength={3000} /></Field>
  </Form></Modal>;
}

function EditAudit({ api, audit, close, done }: { api: Client; audit: Audit; close: () => void; done: () => void }) {
  return <Modal title={`Datos de ${audit.code}`} close={close}><Form close={close} onSave={async (form) => {
    await api(`/audits/${audit.id}`, json('PUT', {
      entity: value(form, 'entity'), name: value(form, 'name'), period: value(form, 'period'),
      os_part1: nullable(form, 'os_part1'), os_part2: audit.part === 2 ? nullable(form, 'os_part2') : null,
    }));
    done();
  }}>
    <Field label="Entidad"><input name="entity" required defaultValue={audit.entity} maxLength={250} /></Field>
    <Field label="Materia de control"><textarea name="name" required defaultValue={audit.name} rows={2} maxLength={250} /></Field>
    <Field label="Periodo auditado"><input name="period" required defaultValue={audit.period} maxLength={60} /></Field>
    <div className="form-grid">
      <Field label="Orden de servicio · Parte 1 (Estudio Previo)"><input name="os_part1" defaultValue={audit.os_part1 || ''} maxLength={60} /></Field>
      <Field label="Orden de servicio · Parte 2"><input name="os_part2" defaultValue={audit.os_part2 || ''} maxLength={60}
        disabled={audit.part === 1} placeholder={audit.part === 1 ? 'Disponible desde Planificación' : ''} /></Field>
    </div>
  </Form></Modal>;
}

export function AuditSheetPage({ api, auditId, user, onChanged }: {
  api: Client; auditId: string; user?: User; onChanged: () => void;
}) {
  const base = `/audits/${auditId}`;
  const [dialog, setDialog] = useState<{ kind: 'close' | 'notify' | 'edit' | 'commission'; stage?: StageView }>();
  const [error, setError] = useState('');
  const closeDialog = useCallback(() => setDialog(undefined), []);
  return <Remote<Overview> api={api} path={`${base}/overview`}>{(overview, refresh) => {
    const { audit, stages } = overview;
    const chief = isChief(audit.role);
    const manager = chief || Boolean(user?.is_admin);
    const current = stages.find((stage) => stage.status === 'en_curso');
    const done = () => { closeDialog(); refresh(); onChanged(); };
    return <>
      <Heading title={`${audit.code} · ${audit.entity}`} subtitle={audit.name}
        actions={manager && <button className="button secondary" onClick={() => setDialog({ kind: 'edit' })}><Pencil size={16} />Editar datos</button>} />
      {error && <Message value={error} />}
      <section className="card detail-card document-meta"><h2>Identificación</h2><dl>
        <div><dt>Código de auditoría</dt><dd>{audit.code}</dd></div>
        <div><dt>Periodo auditado</dt><dd>{audit.period}</dd></div>
        <div><dt>Etapa actual</dt><dd><Badge value={audit.stage} /> Parte {audit.part}</dd></div>
        <div><dt>OS Parte 1 (Estudio Previo)</dt><dd>{audit.os_part1 || <span className="muted">Pendiente</span>}</dd></div>
        <div><dt>OS Parte 2</dt><dd>{audit.os_part2 || <span className="muted">{audit.part === 1 ? 'Aún no corresponde' : 'Pendiente'}</span>}</dd></div>
        <div><dt>Su rol</dt><dd>{ROLE_LABELS[audit.role || 'admin']}</dd></div>
      </dl></section>

      <section className="card"><header className="card-header"><div><h2>Etapas de la auditoría</h2>
        <p>Se avanza en orden al registrar el entregable aprobado de cada etapa. No es posible retroceder.</p></div></header>
        <ol className="timeline">{stages.map((stage) => <li key={stage.id} className={`timeline-step step-${stage.status}`}>
          <span className="timeline-icon"><StageIcon status={stage.status} /></span>
          <div className="timeline-body">
            <strong>{stage.label}</strong><span className="muted">{stage.id === 'por_iniciar' ? 'Idea' : stage.id === 'concluida' ? 'Fin' : `Parte ${stage.part}`}</span>
            {stage.deliverable && <span>{stage.deliverable}</span>}
            {stage.milestone && <div className="stack-sm">
              <span>{stage.milestone.number ? `N.° ${stage.milestone.number}` : 'Sin número'} · aprobado {displayDate(stage.milestone.approved_on)}</span>
              <span className={stage.milestone.notified_on ? '' : 'muted'}>{stage.milestone.notified_on ? `Notificado ${displayDate(stage.milestone.notified_on)}` : 'Notificación pendiente'}</span>
              {chief && <button className="link-button" onClick={() => setDialog({ kind: 'notify', stage })}>Registrar notificación</button>}
            </div>}
          </div>
        </li>)}</ol>
        {current && chief && <div className="card-footer stage-actions">
          {current.id === 'por_iniciar' && <button className="button primary" onClick={async () => {
            setError('');
            if (!confirm('La auditoría pasará a la etapa de Planeamiento (Estudio Previo). ¿Continuar?')) return;
            try { await api(`${base}/stage/start`, { method: 'POST' }); done(); } catch (reason) { setError((reason as Error).message); }
          }}>Iniciar Planeamiento</button>}
          {current.deliverable && <button className="button primary" onClick={() => setDialog({ kind: 'close', stage: current })}>
            Registrar {current.deliverable} y cerrar {current.label}</button>}
        </div>}
        {current && !chief && current.id !== 'concluida' && <p className="muted" style={{ padding: '0 18px 14px' }}>Solo el jefe de comisión registra los entregables y avanza las etapas.</p>}
      </section>

      {overview.summary && <SupervisionCard summary={overview.summary} />}

      <CommissionSection api={api} base={base} overview={overview} manager={manager} edit={() => setDialog({ kind: 'commission' })} />

      {dialog?.kind === 'edit' && <EditAudit api={api} audit={audit} close={closeDialog} done={done} />}
      {dialog?.kind === 'notify' && dialog.stage && <NotificationDialog api={api} base={base} stage={dialog.stage} close={closeDialog} done={done} />}
      {(dialog?.kind === 'close' || dialog?.kind === 'commission') && <Remote<Person[]> api={api} path="/people">{(people) =>
        dialog.kind === 'close' && dialog.stage
          ? <CloseStage api={api} base={base} stage={dialog.stage} overview={overview} people={people} close={closeDialog} done={done} />
          : <Modal title={`Comisión · Parte ${audit.part}`} close={closeDialog}><Form close={closeDialog} onSave={async (form) => {
            await api(`${base}/commission`, json('PUT', commissionData(form))); done();
          }}><CommissionFields people={people} initial={currentCommission(overview.commission, audit.part)} /></Form></Modal>}</Remote>}
    </>;
  }}</Remote>;
}

const PART_TITLES: Record<number, string> = {
  1: 'Parte 1 - Planeamiento - Estudio Previo',
  2: 'Parte 2 - Planificación, Ejecución y Elaboración de Informe',
};

function CommissionSection({ api, base, overview, manager, edit }: {
  api: Client; base: string; overview: Overview; manager: boolean; edit: () => void;
}) {
  const parts = [...new Set(overview.commission.map((entry) => entry.part))].sort();
  const member = overview.audit.role && overview.audit.role !== 'admin';
  return <section className="card"><header className="card-header"><div><h2>Comisión de auditoría</h2>
    <p>Integrantes designados en cada parte de la auditoría.</p></div>
    {manager && overview.audit.stage !== 'concluida' && <button className="button secondary compact" onClick={edit}><Users size={16} />Modificar comisión</button>}</header>
    <div className="commission-parts">
      {parts.map((part) => <div className="commission-part" key={part}>
        <h3>{PART_TITLES[part]}{part === overview.audit.part && overview.audit.stage !== 'por_iniciar' && <span className="current-tag">Vigente</span>}</h3>
        <ul className="commission-list">{overview.commission.filter((entry) => entry.part === part).map((entry) => <li key={entry.user_id}>
          <span className="commission-role">{ROLE_LABELS[entry.role]}</span><span className="commission-name">{entry.name}</span>
        </li>)}</ul>
      </div>)}
      {!parts.length && <p className="muted">Aún no se ha registrado la comisión.</p>}
    </div>
    {member && <details className="commission-details"><summary>Ver datos de los integrantes (código CGR, carrera y contacto)</summary>
      <Remote<Member[]> api={api} path={`${base}/members`}>{(members) => {
        const personal = members.some((entry) => 'phone' in entry);
        return <Table headings={['Cargo', 'Nombres y apellidos', 'Código CGR', 'Carrera', ...(personal ? ['Celular', 'Nacimiento'] : [])]}
          rows={members.map((entry) => [ROLE_LABELS[entry.role], entry.name, entry.cgr_code || '—', entry.career || '—',
            ...(personal ? [entry.phone || '—', displayDate(entry.birth_date)] : [])])} />;
      }}</Remote></details>}
  </section>;
}

const RESPONSE_LABELS = { sin_respuesta: 'Sin respuesta', parcial: 'Parcial', completa: 'Completa' } as const;

/** Estado de la correspondencia: lo que el supervisor necesita ver de un vistazo. */
function SupervisionCard({ summary }: { summary: SupervisionSummary }) {
  const { parts, request_counts: counts } = summary;
  const open = summary.requests.filter((entry) => entry.response !== 'completa');
  return <section className="card"><header className="card-header"><div><h2>Estado de la correspondencia</h2>
    <p>Documentos emitidos (C1) y recibidos (C2) por parte, y oficios de requerimiento pendientes de atención.</p></div></header>
    <div className="summary-grid">
      {(['1', '2'] as const).map((part) => <div key={part} className="summary-cell"><span>Parte {part}{part === '1' ? ' · Estudio Previo' : ' · Auditoría'}</span>
        <strong>{parts[part].emitida} C1 · {parts[part].recibida} C2</strong>
        {parts[part].anulada > 0 && <small className="muted">{parts[part].anulada} anulados</small>}</div>)}
      <div className="summary-cell"><span>Requerimientos sin respuesta</span><strong>{counts.sin_respuesta}</strong></div>
      <div className="summary-cell"><span>Con respuesta parcial</span><strong>{counts.parcial}</strong></div>
      <div className="summary-cell"><span>Vencidos sin atención completa</span><strong>{counts.vencidos}</strong></div>
      {Boolean(counts.ampliaciones_por_responder) && <div className="summary-cell alert-cell"><span>Ampliaciones pedidas por responder</span>
        <strong>{counts.ampliaciones_por_responder}</strong><small>Responda hoy o, a más tardar, mañana</small></div>}
    </div>
    {open.length > 0 && <Table headings={['Código', 'Oficio', 'Asunto', 'Vence', 'Respuesta']}
      rows={open.map((entry) => [<strong className="mono">{entry.paper_code || '—'}</strong>, entry.number || '—', entry.subject || '—',
        entry.extension_pending ? <span className="warning-text">{displayDate(entry.due)} · ampliación pedida{entry.extension_pending.requested_days
          ? ` (${entry.extension_pending.requested_days} días)` : ''} · por responder</span>
          : <span className={entry.overdue ? 'danger-text' : ''}>{displayDate(entry.due)}{entry.overdue ? ' · vencido' : ''}</span>,
        <Badge value={entry.response} />])} />}
    {open.length === 0 && <p className="muted" style={{ padding: '0 18px 14px' }}>No hay requerimientos pendientes de atención.</p>}
    <p className="muted" style={{ padding: '0 18px 14px' }}>{RESPONSE_LABELS.completa}: {counts.completa} requerimiento(s) atendido(s) completamente.</p>
  </section>;
}
