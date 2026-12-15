import { AlertCircle, ChevronLeft, ChevronRight, Eye, EyeOff, Inbox, Lock, X } from 'lucide-react';
import { useEffect, useId, useState } from 'react';
import type { FormEvent, InputHTMLAttributes, ReactNode } from 'react';
import type { Client, Letter } from './api';

export const dates = new Intl.DateTimeFormat('es-PE', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'America/Lima' });
export const dateShort = new Intl.DateTimeFormat('es-PE', { day: '2-digit', month: 'short', timeZone: 'America/Lima' });
export function displayDate(value: string | null | undefined, short = false) {
  if (!value) return '—';
  const date = new Date(value.length === 10 ? `${value}T12:00:00-05:00` : value);
  return (short ? dateShort : dates).format(date);
}

export function displayMonth(value: string | null) {
  if (!value) return '';
  return dateShort.formatToParts(new Date(`${value}T12:00:00-05:00`))
    .find((part) => part.type === 'month')?.value.replace(/\.$/, '') || '';
}

const states: Record<string, [string, string]> = {
  completa: ['Completa', 'green'], completo: ['Procesado', 'green'], parcial: ['Parcial', 'amber'],
  pendiente: ['Pendiente', 'slate'], no_evaluable: ['No evaluable', 'slate'],
  no_aplicable_propuesta: ['No aplicable · propuesta', 'slate'], sin_evidencia: ['Sin evidencia', 'rose'],
  vencido: ['Vencido', 'rose'], ampliacion_pedida: ['Ampliación pedida · por responder', 'amber'], vigente: ['Vigente', 'green'], sin_notificar: ['Sin notificar', 'slate'],
  emitida: ['Emitida', 'teal'], recibida: ['Recibida', 'blue'], error: ['Con error', 'rose'],
  procesando: ['Procesando', 'blue'], confirmada: ['Confirmada', 'green'],
  propuesta: ['Propuesta', 'amber'], rechazada: ['Rechazada', 'rose'], desactualizada: ['Por actualizar', 'amber'],
  importada: ['Importada · sin verificar', 'violet'], historico: ['Histórico · sin original', 'slate'],
  'RESPUESTA-IDENTIFICADA': ['Hist.: respuesta identificada', 'teal'], 'RESPUESTA-PARCIAL': ['Hist.: respuesta parcial', 'amber'],
  'SIN-RESPUESTA': ['Hist.: sin respuesta', 'rose'], sin_respuesta: ['Sin respuesta', 'rose'], anulada: ['Anulada', 'slate'], activa: ['Activa', 'green'], inactiva: ['Inactiva', 'slate'],
  por_iniciar: ['Por iniciar', 'slate'], planeamiento: ['Planeamiento', 'blue'], planificacion: ['Planificación', 'blue'],
  ejecucion: ['Ejecución', 'teal'], elaboracion_informe: ['Elaboración de Informe', 'violet'], concluida: ['Concluida', 'green'],
};

export function Badge({ value }: { value: string }) {
  const [label, tone] = states[value] || [value, 'slate'];
  return <span className={`badge badge-${tone}`}><span />{label}</span>;
}

export function Heading({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return <section className="page-heading"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{actions && <div className="actions">{actions}</div>}</section>;
}

export function Message({ value, kind = 'error' }: { value: string; kind?: 'error' | 'info' }) {
  return <div className={`message ${kind}`} role={kind === 'error' ? 'alert' : 'status'}><AlertCircle size={17} />{value}</div>;
}

export function Empty({ title = 'No hay registros', text }: { title?: string; text?: string }) {
  return <div className="empty"><Inbox size={27} /><strong>{title}</strong>{text && <span>{text}</span>}</div>;
}

export function Remote<T>({ api, path, children }: { api: Client; path: string; children: (data: T, refresh: () => void) => ReactNode }) {
  const [sequence, setSequence] = useState(0);
  const [data, setData] = useState<{ path: string; value: T }>();
  const [error, setError] = useState<{ path: string; value: string }>();
  useEffect(() => {
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal }).then((value) => {
      setData({ path, value });
      setError(undefined);
    }).catch((reason: Error) => {
      if (!controller.signal.aborted) setError({ path, value: reason.message });
    });
    return () => controller.abort();
  }, [api, path, sequence]);
  if (error?.path === path) return <Message value={error.value} />;
  if (data?.path !== path) return <div className="loading" aria-live="polite">Cargando…</div>;
  return <>{children(data.value, () => setSequence((current) => current + 1))}</>;
}

export function Table({ headings, rows, pageSize = 10, empty }: {
  headings: string[]; rows: ReactNode[][]; pageSize?: number; empty?: string;
}) {
  const [page, setPage] = useState(0);
  const last = Math.max(0, Math.ceil(rows.length / pageSize) - 1);
  const selected = Math.min(last, page);
  return <>
    <div className="table-wrap"><table><thead><tr>{headings.map((heading) => <th key={heading}>{heading}</th>)}</tr></thead>
      <tbody>{rows.slice(selected * pageSize, (selected + 1) * pageSize).map((cells, index) =>
        <tr key={selected * pageSize + index}>{cells.map((cell, cellIndex) => <td key={cellIndex}>{cell}</td>)}</tr>
      )}</tbody>
    </table></div>
    {!rows.length && <Empty title={empty} />}
    {rows.length > pageSize && <div className="pagination"><span>{selected * pageSize + 1}–{Math.min((selected + 1) * pageSize, rows.length)} de {rows.length}</span>
      <button className="icon-button" disabled={selected === 0} onClick={() => setPage(selected - 1)} aria-label="Página anterior"><ChevronLeft size={16} /></button>
      <button className="icon-button" disabled={selected === last} onClick={() => setPage(selected + 1)} aria-label="Página siguiente"><ChevronRight size={16} /></button>
    </div>}
  </>;
}

export function Modal({ title, children, close, size }: {
  title: string; children: ReactNode; close: () => void; size?: 'wide' | 'viewer';
}) {
  const id = useId();
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const panel = document.getElementById(id);
    const focusable = () => Array.from(panel?.querySelectorAll<HTMLElement>(
      'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]',
    ) ?? []);
    const firstField = panel?.querySelector<HTMLElement>('input,select,textarea');
    (firstField ?? focusable()[0])?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close();
      if (event.key === 'Tab') {
        const nodes = focusable();
        if (!nodes.length) return;
        if (event.shiftKey && document.activeElement === nodes[0]) { event.preventDefault(); nodes.at(-1)?.focus(); }
        if (!event.shiftKey && document.activeElement === nodes.at(-1)) { event.preventDefault(); nodes[0]?.focus(); }
      }
    };
    window.addEventListener('keydown', key);
    return () => { window.removeEventListener('keydown', key); previous?.focus(); };
  }, [close, id]);
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
    <section id={id} className={size ? `modal modal-${size}` : 'modal'} role="dialog" aria-modal="true" aria-labelledby={`${id}-title`}>
      <header><h2 id={`${id}-title`}>{title}</h2><button className="icon-button" onClick={close} aria-label="Cerrar"><X size={20} /></button></header>
      {children}
    </section>
  </div>;
}

export function Form({ children, onSave, close, label = 'Guardar' }: {
  children: ReactNode; onSave: (form: FormData) => Promise<void>; close?: () => void; label?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setBusy(true); setError('');
    try { await onSave(values); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }
  return <form className="editor" onSubmit={submit}>{children}{error && <Message value={error} />}
    <div className="form-actions">{close && <button type="button" className="button secondary" onClick={close}>Cancelar</button>}
      <button type="submit" className="button primary" disabled={busy}>{busy ? 'Guardando…' : label}</button></div>
  </form>;
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>;
}

/** Campo de contraseña con candado y botón para mostrarla u ocultarla, igual al del inicio de sesión. */
export function PasswordInput(props: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>) {
  const [reveal, setReveal] = useState(false);
  const label = reveal ? 'Ocultar contraseña' : 'Mostrar contraseña';
  return <span className="icon-input"><Lock size={18} />
    <input {...props} type={reveal ? 'text' : 'password'} />
    <button type="button" className="reveal" aria-label={label} title={label}
      onClick={(event) => { event.preventDefault(); setReveal(!reveal); }}>{reveal ? <EyeOff size={18} /> : <Eye size={18} />}</button></span>;
}

/** Toda persona de la comisión registra y modifica (el supervisor tiene las facultades del jefe). */
export const canWrite = (audit?: { role?: string | null }) => Boolean(audit?.role);
export const isChief = (role?: string | null) => role === 'jefe' || role === 'supervisor';
/** Corrige lo registrado: jefatura, supervisión o administración (decisión del usuario, 15/12/2026). */
export const canCorrect = (audit?: { role?: string | null; can_correct?: boolean }) => Boolean(audit?.role && audit.can_correct);

export const value = (form: FormData, field: string) => String(form.get(field) ?? '').trim();
export const nullable = (form: FormData, field: string) => value(form, field) || null;
export const list = (form: FormData, field: string) => value(form, field).split(/[\n,]/).map((entry) => entry.trim()).filter(Boolean);
export const letterTitle = (letter: Letter) => [letter.kind, letter.number].filter(Boolean).join(' ');

export function LetterFields({ incoming = false }: { incoming?: boolean }) {
  return <><div className="form-grid"><Field label="Tipo de documento"><select name="kind" defaultValue="Oficio"><option>Oficio</option><option>Informe</option><option>Correo electrónico</option><option>Memorando</option><option>Otro</option></select></Field>
    <Field label="Número de documento"><input name="number" required={!incoming} maxLength={120} placeholder="Ej. 015-2026" /></Field>
    <Field label="Fecha de emisión"><input name="issued" type="date" /></Field></div>
    <p className="muted">El código de papel de trabajo ({incoming ? 'C2' : 'C1'}.parte.n) lo asigna el sistema al guardar y no se modifica.</p>
    <div className="form-grid"><Field label="Entidad"><input name="entity" required maxLength={250} /></Field>
      <Field label="Unidad orgánica"><input name="unit" maxLength={250} /></Field></div>
    <Field label="Referencia"><input name="reference" maxLength={250} /></Field>
    <Field label="Asunto"><input name="subject" required maxLength={350} /></Field>
    <Field label="Observaciones"><textarea name="comment" rows={2} /></Field>
  </>;
}

export function letterData(form: FormData) {
  return { kind: value(form, 'kind'), number: nullable(form, 'number'), issued: nullable(form, 'issued'),
    entity: value(form, 'entity'), unit: nullable(form, 'unit'), reference: nullable(form, 'reference'), subject: value(form, 'subject'), comment: value(form, 'comment') };
}

export const CHANNELS = ['Correo electrónico', 'Casilla Electrónica - CGR', 'SGD virtual', 'SGD presencial', 'WhatsApp', 'Mesa de partes virtual',
  'Mesa de partes presencial', 'Enlace de Google Drive', 'Otros medios'];

export function Channel({ initial, name = 'channel' }: { initial?: string; name?: string }) {
  return <select name={name} defaultValue={initial || CHANNELS[0]}>{[...new Set([...(initial ? [initial] : []), ...CHANNELS])].map((channel) =>
    <option key={channel}>{channel}</option>
  )}</select>;
}

/** Motivo obligatorio de una corrección o anulación: queda en el historial con el valor anterior y el nuevo. */
export function ReasonField({ label = 'Motivo de la corrección' }: { label?: string }) {
  return <Field label={label}><textarea name="reason" required minLength={5} maxLength={1000} rows={2}
    placeholder="Ej. Error material en la fecha del documento" /></Field>;
}
