import { Plus, X } from 'lucide-react';
import type { ExtensionDecision, Letter, LetterSummary, ProposedRelated, RelationKind } from './api';
import { Field, letterTitle } from './ui';

/** Cómo se lee cada relación desde el documento que cita y desde el documento citado. */
export const RELATIONS: Record<RelationKind, { from: string; to: string; directions: string[] }> = {
  reitera: { from: 'Reitera', to: 'Reiterado por', directions: ['emitida'] },
  concede_ampliacion: { from: 'Amplía el plazo de', to: 'Plazo ampliado por', directions: ['emitida'] },
  responde: { from: 'Responde a', to: 'Respondido por', directions: ['recibida', 'emitida'] },
  referencia: { from: 'Antecedente', to: 'Citado como antecedente por', directions: ['emitida', 'recibida'] },
  solicita_ampliacion: { from: 'Pide ampliar el plazo de', to: 'Ampliación de plazo pedida por', directions: ['recibida'] },
  complementa: { from: 'Complementa a', to: 'Complementado por', directions: ['recibida'] },
};
/** En un oficio emitido: los documentos de la comisión se reiteran o amplían; los de la entidad se responden. */
const TARGETS: Record<RelationKind, string[]> = {
  reitera: ['emitida'], concede_ampliacion: ['emitida'], responde: ['recibida'], referencia: ['emitida', 'recibida'],
  solicita_ampliacion: ['emitida'], complementa: ['recibida'],
};
/** En un documento recibido: responde o pide ampliar el plazo de un oficio de la comisión; complementa lo que la entidad ya envió. */
export const INCOMING_TARGETS: Record<RelationKind, string[]> = {
  ...TARGETS, responde: ['emitida'], solicita_ampliacion: ['emitida'], complementa: ['recibida'],
};
export const INCOMING_KINDS: RelationKind[] = ['responde', 'solicita_ampliacion', 'complementa', 'referencia'];
export const DECISIONS: Record<ExtensionDecision, string> = {
  concedida: 'Concedida (los días solicitados)', parcial: 'Concedida en parte (menos días)', denegada: 'Denegada',
};

export const letterLabel = (letter: Letter | LetterSummary) =>
  `${letter.paper_code ? `${letter.paper_code} · ` : ''}${letterTitle(letter as Letter)}`;

/** Documentos relacionados agrupados por relación, con enlace a la ficha de cada uno. */
export function RelatedList({ entries, incoming = false }: { entries: (LetterSummary & { relation: string })[]; incoming?: boolean }) {
  const groups = Object.entries(RELATIONS).map(([kind, labels]) =>
    [incoming ? labels.to : labels.from, entries.filter((entry) => entry.relation === kind)] as const).filter(([, items]) => items.length);
  return <>{groups.map(([title, items]) => <div className="related-group" key={title}><dt>{title}</dt><dd className="stack-sm">
    {items.map((letter) => <a key={letter.id} href={`#/${letter.direction}/${letter.id}`}>
      {letterLabel(letter)}{letter.annulled && ' (anulado)'}</a>)}</dd></div>)}</>;
}

/**
 * Editor de documentos relacionados: por cada cita, su relación y el registro que le corresponde.
 * Las citas que aún no están registradas quedan como "No registrado aún" y no se vinculan.
 */
export function RelatedEditor({ rows, onChange, letters, kinds = ['reitera', 'concede_ampliacion', 'responde', 'referencia'], targets = TARGETS, defaultKind }: {
  rows: ProposedRelated[]; onChange: (rows: ProposedRelated[]) => void; letters: Letter[]; kinds?: RelationKind[];
  targets?: Record<RelationKind, string[]>;
  /** Relación con que empieza la fila nueva (por defecto, «antecedente» si está entre las opciones). */
  defaultKind?: RelationKind;
}) {
  const update = (index: number, patch: Partial<ProposedRelated>) => onChange(rows.map((row, position) => {
    if (position !== index) return row;
    const next = { ...row, ...patch };
    const chosen = letters.find((letter) => letter.id === next.letter_id);
    if (chosen && !targets[next.kind].includes(chosen.direction)) next.letter_id = null;  // ya no corresponde a la relación
    return next;
  }));
  const emitted = letters.filter((letter) => letter.direction === 'emitida');
  const received = letters.filter((letter) => letter.direction === 'recibida');
  return <div className="related-editor">
    {!rows.length && <p className="muted">No se registran documentos relacionados.</p>}
    {rows.map((row, index) => <div className="related-row" key={index}>
      <Field label="Relación"><select value={row.kind} onChange={(event) => update(index, { kind: event.target.value as RelationKind })}>
        {kinds.map((kind) => <option key={kind} value={kind}>{RELATIONS[kind].from}</option>)}</select></Field>
      <Field label="Documento registrado"><select value={row.letter_id || ''} onChange={(event) => update(index, { letter_id: event.target.value || null })}>
        <option value="">— No registrado aún —</option>
        {targets[row.kind].includes('emitida') && <optgroup label="Emitidos por la comisión (C1)">
          {emitted.map((letter) => <option key={letter.id} value={letter.id}>{letterLabel(letter)} · {letter.subject.slice(0, 70)}</option>)}</optgroup>}
        {targets[row.kind].includes('recibida') && <optgroup label="Recibidos de la entidad (C2)">
          {received.map((letter) => <option key={letter.id} value={letter.id}>{letterLabel(letter)} · {letter.subject.slice(0, 70)}</option>)}</optgroup>}
      </select></Field>
      <button type="button" className="icon-button" aria-label="Quitar este documento relacionado" title="Quitar"
        onClick={() => onChange(rows.filter((_, position) => position !== index))}><X size={16} /></button>
      {row.cited && <span className="muted related-cited">Citado en el oficio como: {row.cited}</span>}
    </div>)}
    <button type="button" className="link-button" onClick={() => onChange([...rows, { kind: defaultKind || (kinds.includes('referencia') ? 'referencia' : kinds[0]), letter_id: null }])}>
      <Plus size={14} /> Agregar documento relacionado</button>
  </div>;
}

export interface ExtensionForm { decision: ExtensionDecision; days: string; requested_days: string; effective: string }

/** Decisión de la ampliación y días hábiles concedidos. */
export function ExtensionFields({ value, onChange }: { value: ExtensionForm; onChange: (value: ExtensionForm) => void }) {
  const set = (patch: Partial<ExtensionForm>) => onChange({ ...value, ...patch });
  const digits = (raw: string) => raw.replace(/\D/g, '').slice(0, 3);
  return <>
    <div className="form-grid four">
      <Field label="Decisión"><select value={value.decision} onChange={(event) => set({ decision: event.target.value as ExtensionDecision })}>
        {Object.entries(DECISIONS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
      <Field label="Días hábiles concedidos"><input inputMode="numeric" value={value.days} disabled={value.decision === 'denegada'}
        onChange={(event) => set({ days: digits(event.target.value) })} placeholder="Ej. 5" /></Field>
      <Field label="Días solicitados por la entidad"><input inputMode="numeric" value={value.requested_days}
        onChange={(event) => set({ requested_days: digits(event.target.value) })} placeholder="Opcional" /></Field>
      <Field label="Notificación de la ampliación"><input type="date" value={value.effective} onChange={(event) => set({ effective: event.target.value })} /></Field>
    </div>
    <p className="muted">Los días concedidos se cuentan en días hábiles desde el día siguiente al vencimiento vigente de cada oficio
      ampliado. Si no indica la notificación, rige desde la fecha del oficio.</p>
  </>;
}

/** Valida y convierte el formulario de ampliación al formato del servidor. Devuelve un mensaje si falta algo. */
export function extensionPayload(form: ExtensionForm): { payload?: object; error?: string } {
  const days = Number(form.days) || null;
  const requested = Number(form.requested_days) || null;
  if (form.decision !== 'denegada' && !days) return { error: 'Indique los días hábiles concedidos.' };
  if (form.decision === 'parcial' && requested && days && days >= requested) {
    return { error: 'En una ampliación parcial se conceden menos días de los solicitados.' };
  }
  return { payload: { decision: form.decision, days: form.decision === 'denegada' ? null : days, requested_days: requested, effective: form.effective || null } };
}
