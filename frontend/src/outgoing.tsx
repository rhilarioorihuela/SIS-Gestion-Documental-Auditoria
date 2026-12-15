import { ExternalLink, FileText, Loader2, RefreshCw, Sparkles, Trash2, Upload } from 'lucide-react';

export const modelLabel = (model: string) => model.includes('opus') ? 'Claude Opus (modelo avanzado)'
  : model.includes('haiku') ? 'Claude Haiku (modelo económico)' : model.includes('sonnet') ? 'Claude Sonnet' : model;
import { useEffect, useState } from 'react';
import type { ChainPointRef, Client, FileFetcher, Letter, LetterDraft, LetterType, OutgoingPoint, OutgoingProposal, ProposedRelated } from './api';
import { ReiteratesSelect } from './chain';
import { json } from './api';
import { CHANNELS, Field, Message, Modal, Remote, displayDate } from './ui';
import { ExtensionFields, RelatedEditor, extensionPayload } from './related';
import type { ExtensionForm } from './related';
import { openInNewTab } from './viewer';

export const LETTER_TYPES: Record<LetterType, string> = {
  requerimiento: 'Requerimiento de información', ampliacion: 'Ampliación de plazo', comunicacion: 'Comunicación o coordinación',
  acreditacion: 'Acreditación de la comisión', otro: 'Otro',
};
/** Etiqueta del tipo de oficio; si es «Otro», con lo que indicó el auditor o la IA. */
export const letterTypeLabel = (type?: LetterType | null, other?: string | null) =>
  !type ? '—' : type === 'otro' && other ? `Otro: ${other}` : LETTER_TYPES[type];
export const REFERENCE_LENGTH = 6000;
export const KINDS = ['Oficio', 'Correo', 'Hoja informativa', 'Informe', 'Otro'];
const SUMMARY = 50;


function summaryOf(text: string) {
  const clean = text.replace(/\s+/g, ' ').trim();
  return clean.length <= SUMMARY ? clean : '';
}

/** Lista de documentos subidos que esperan la revisión del auditor. */
export function PendingDrafts<T extends Pick<LetterDraft, 'id' | 'document' | 'created' | 'status' | 'source'>>({ drafts, open,
  hint = 'Se registran como oficio emitido cuando el auditor revisa y acepta la propuesta.' }: {
  drafts: T[]; open: (draft: T) => void; hint?: string;
}) {
  if (!drafts.length) return null;
  return <section className="card pending-drafts">
    <header className="card-header"><div><h2>Documentos pendientes de revisión ({drafts.length})</h2>
      <p>{hint}</p></div></header>
    <ul>{drafts.map((draft) => <li key={draft.id}>
      <FileText size={18} /><div><strong>{draft.document.name}</strong>
        <span className="muted">Subido el {displayDate(draft.created)} · {draft.status === 'error' ? 'la IA no pudo leerlo' : draft.source === 'manual' ? 'por completar' : 'propuesta de la IA lista'}</span></div>
      <button className="button secondary compact" onClick={() => open(draft)}>Revisar</button>
    </li>)}</ul>
  </section>;
}

/** Nuevo oficio emitido: subir el PDF, revisar la propuesta (IA o manual) y aceptar el registro. */
export function OutgoingDialog({ api, base, fetchFile, ai, initial, close, onDone }: {
  api: Client; base: string; fetchFile: FileFetcher; ai: boolean; initial?: LetterDraft;
  close: () => void; onDone: (message: string) => void;
}) {
  const [draft, setDraft] = useState<LetterDraft | undefined>(initial);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  async function upload(file: File) {
    setError(''); setBusy(ai ? 'Subiendo el documento y leyéndolo con IA… puede tardar hasta un minuto.' : 'Subiendo el documento…');
    try {
      const body = new FormData(); body.append('file', file);
      setDraft(await api<LetterDraft>(`${base}/letter-drafts`, { method: 'POST', body }));
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(''); }
  }
  return <Modal size="wide" title={draft ? 'Revisar y registrar oficio emitido' : 'Nuevo oficio emitido'} close={close}>
    {busy ? <div className="modal-body analyzing"><Loader2 className="spin" size={28} /><strong>{busy}</strong>
      <span className="muted">No cierre esta ventana.</span></div>
      : draft ? <Remote<Letter[]> api={api} path={`${base}/correspondence?order=codigo`}>{(letters) =>
        <Review key={draft.id} api={api} base={base} fetchFile={fetchFile} ai={ai} letters={letters} draft={draft} setDraft={setDraft}
          setBusy={setBusy} close={close} onDone={onDone} />}</Remote>
        : <div className="modal-body upload-step">
          {error && <Message value={error} />}
          <label className="drop-zone"><Upload size={30} /><strong>Seleccione el PDF del oficio emitido</strong>
            <span>{ai ? 'Claude leerá el documento y propondrá todos los datos y los puntos solicitados. Usted los revisa y corrige antes de aceptar el registro.'
              : 'La lectura con IA no está configurada: después de subirlo, complete los datos manualmente.'}</span>
            <input type="file" accept=".pdf,application/pdf" onChange={(event) => { const file = event.target.files?.[0]; if (file) upload(file); }} /></label>
          <p className="muted">Los PDF con texto se leen directamente. Si el PDF es escaneado, la IA lee las imágenes de las páginas.</p>
        </div>}
  </Modal>;
}

/** Documentos relacionados de la propuesta; las propuestas antiguas solo traían los oficios reiterados. */
function proposedRelated(proposal: OutgoingProposal): ProposedRelated[] {
  return proposal.related ?? (proposal.reiterates || []).map((id) => ({ kind: 'reitera' as const, letter_id: id }));
}

function Review({ api, base, fetchFile, ai, letters, draft, setDraft, setBusy, close, onDone }: {
  api: Client; base: string; fetchFile: FileFetcher; ai: boolean; letters: Letter[]; draft: LetterDraft; setDraft: (draft: LetterDraft) => void;
  setBusy: (value: string) => void; close: () => void; onDone: (message: string) => void;
}) {
  const proposal: OutgoingProposal = draft.proposal;
  const [form, setForm] = useState(() => ({
    kind: KINDS.includes(proposal.kind) ? proposal.kind : 'Oficio', number: proposal.number || '', issued: proposal.issued || '',
    subject: proposal.subject || '', entity: proposal.entity || '', recipient_name: proposal.recipient_name || '',
    recipient_role: proposal.recipient_role || '', comment: '', letter_type: proposal.letter_type || 'requerimiento',
    letter_type_other: proposal.letter_type_other || '', reference: proposal.reference || '', requests_info: proposal.requests_info,
    business_days: String(proposal.business_days || 5), notified: '', channel: CHANNELS[0],
  }));
  const [points, setPoints] = useState<OutgoingPoint[]>(() => proposal.points?.length ? proposal.points : []);
  const [related, setRelated] = useState<ProposedRelated[]>(() => proposedRelated(proposal));
  const [extension, setExtension] = useState<ExtensionForm>(() => ({
    decision: proposal.extension?.decision || 'concedida', days: String(proposal.extension?.days || ''),
    requested_days: String(proposal.extension?.requested_days || ''), effective: '',
  }));
  const extending = form.letter_type === 'ampliacion';
  // Reiterativo: cada punto se empareja con el punto del oficio reiterado que repite (propuesto; el auditor lo confirma).
  const reiterated = related.filter((row) => row.kind === 'reitera' && row.letter_id).map((row) => row.letter_id as string);
  const reiteratedKey = reiterated.join(',');
  const [candidates, setCandidates] = useState<ChainPointRef[]>([]);
  const [chosen, setChosen] = useState<Record<number, boolean>>({});  // puntos que el auditor ya eligió a mano
  useEffect(() => {
    if (!reiteratedKey || !form.requests_info) { setCandidates([]); return; }
    let live = true;
    api<{ candidates: ChainPointRef[]; proposals: (string | null)[] }>(`${base}/pairing-proposal`, json('POST', {
      letter_ids: reiteratedKey.split(','), points: points.map((point) => ({ numeral: point.numeral, text: point.text, reiterates: point.reiterates || null })),
    })).then((result) => {
      if (!live) return;
      setCandidates(result.candidates);
      const valid = new Set(result.candidates.map((entry) => entry.id));
      setPoints((current) => current.map((point, index) => chosen[index] && (!point.reiterates_item_id || valid.has(point.reiterates_item_id))
        ? point : { ...point, reiterates_item_id: result.proposals[index] ?? null }));
    }).catch(() => live && setCandidates([]));
    return () => { live = false; };
  }, [reiteratedKey, form.requests_info, points.length]);  // eslint-disable-line react-hooks/exhaustive-deps
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<typeof form>) => setForm((current) => ({ ...current, ...patch }));
  function setCount(raw: string) {
    const count = Math.min(50, Number(raw.replace(/\D/g, '').slice(0, 2)) || 0);
    setPoints((current) => count <= current.length ? current.slice(0, count)
      : [...current, ...Array.from({ length: count - current.length }, (_, index) => ({ numeral: String(current.length + index + 1), text: '', summary: '' }))]);
  }
  function setPoint(index: number, patch: Partial<OutgoingPoint>) {
    setPoints((current) => current.map((point, position) => position === index ? { ...point, ...patch } : point));
  }
  async function reanalyze(advanced = false) {
    setError(''); setBusy(advanced ? 'Leyendo el documento con el modelo avanzado (Opus)…' : 'Leyendo nuevamente el documento con IA…');
    try { setDraft(await api<LetterDraft>(`${base}/letter-drafts/${draft.id}/analyze${advanced ? '?advanced=true' : ''}`, { method: 'POST' })); }
    catch (reason) { setError((reason as Error).message); } finally { setBusy(''); }
  }
  async function discard() {
    if (!confirm('¿Descartar este documento? No se registrará como oficio emitido.')) return;
    await api(`${base}/letter-drafts/${draft.id}/discard`, { method: 'POST' }); onDone('Se descartó el documento.');
  }
  async function accept() {
    setError('');
    if (form.requests_info && !points.length) { setError('Indique la cantidad de puntos solicitados (de 1 a 50).'); return; }
    const missing = points.findIndex((point) => !point.text.trim() || !point.numeral.trim());
    if (form.requests_info && missing >= 0) { setError(`Complete el numeral y el texto del punto ${missing + 1}.`); return; }
    const links = related.filter((row) => row.letter_id && (extending || row.kind !== 'concede_ampliacion'))
      .map((row) => ({ letter_id: row.letter_id, kind: row.kind }));
    const grant = extending ? extensionPayload(extension) : {};
    if (extending && !links.some((link) => link.kind === 'concede_ampliacion')) {
      setError('Elija en «Documentos relacionados» el oficio u oficios cuyo plazo se amplía.'); return;
    }
    if (grant.error) { setError(grant.error); return; }
    setSaving(true);
    try {
      const result = await api<{ letter: { paper_code: string }; file_code: string; request_id: string | null }>(
        `${base}/letter-drafts/${draft.id}/accept`, json('POST', {
          kind: form.kind, number: form.number || null, issued: form.issued || null, entity: form.entity, subject: form.subject,
          recipient_name: form.recipient_name.trim() || null, recipient_role: form.recipient_role.trim() || null,
          comment: form.comment, letter_type: form.letter_type,
          letter_type_other: form.letter_type === 'otro' ? form.letter_type_other.trim() || null : null,
          reference: form.reference.trim() || null,
          related: links, extension: extending ? grant.payload : null,
          requests_info: form.requests_info, business_days: Number(form.business_days) || 5, notified: form.notified || null,
          channel: form.notified ? form.channel : '',
          points: form.requests_info ? points.map((point) => ({ ...point, summary: point.summary || summaryOf(point.text),
            reiterates_item_id: candidates.length ? point.reiterates_item_id || null : null })) : [],
        }));
      onDone(`Se registró ${result.letter.paper_code} con su archivo ${result.file_code}${result.request_id ? ` y ${points.length} puntos solicitados` : ''}.`);
    } catch (reason) { setError((reason as Error).message); } finally { setSaving(false); }
  }
  const sourceText = draft.source === 'texto' ? 'a partir del texto del PDF' : draft.source === 'ocr' ? 'a partir del texto reconocido por OCR (PDF escaneado)' : draft.source === 'imagen' ? 'leyendo las imágenes del PDF escaneado' : '';
  return <form className="outgoing-review" onSubmit={(event) => { event.preventDefault(); accept(); }}>
    <div className="modal-body">
      <div className="draft-file"><FileText size={18} /><strong>{draft.document.name}</strong>
        <button type="button" className="button secondary compact" title="Ábralo al lado para comparar con los datos propuestos"
          onClick={() => openInNewTab(fetchFile, base, draft.document.id).catch((reason: Error) => setError(reason.message))}>
          <ExternalLink size={15} />Ver PDF en pestaña nueva</button></div>
      {draft.source !== 'manual' && <div className="ai-banner"><Sparkles size={18} /><div><strong>Propuesta de la IA {sourceText}</strong>
        <span>Revise cada campo y corrija lo necesario. El oficio se registra solo cuando usted acepta.</span></div></div>}
      {draft.notes && <Message kind={draft.status === 'error' ? 'error' : 'info'} value={draft.notes} />}
      {proposal.notes && draft.source !== 'manual' && <Message kind="info" value={`Observaciones de la IA: ${proposal.notes}`} />}
      {draft.source !== 'manual' && draft.model && <p className="muted">Leído con {modelLabel(draft.model)}
        {draft.usage?.cost_usd != null && ` · costo aproximado US$ ${draft.usage.cost_usd.toFixed(3)}`}</p>}
      {ai && <div className="reread-actions">
        <button type="button" className="link-button" onClick={() => reanalyze()}><RefreshCw size={14} /> Volver a leer con IA</button>
        <button type="button" className="link-button" onClick={() => reanalyze(true)}
          title="Para oficios largos, con tablas, escaneos de mala calidad o muchos puntos. Cuesta unas 25 veces más."><Sparkles size={14} /> Leer con modelo avanzado (Opus)</button>
      </div>}

      <h3 className="form-section">Datos del documento</h3>
      <div className="form-grid three">
        <Field label="Tipo de documento"><select value={form.kind} onChange={(event) => set({ kind: event.target.value })}>
          {KINDS.map((kind) => <option key={kind}>{kind}</option>)}</select></Field>
        <Field label="Número de documento"><input value={form.number} maxLength={120} onChange={(event) => set({ number: event.target.value })} placeholder="Ej. 015-2026-CG/ADE" /></Field>
        <Field label="Fecha del documento"><input type="date" value={form.issued} onChange={(event) => set({ issued: event.target.value })} /></Field>
      </div>
      <Field label="Asunto"><textarea rows={2} required maxLength={350} value={form.subject} onChange={(event) => set({ subject: event.target.value })} /></Field>
      <div className="form-grid three">
        <Field label="Entidad notificada"><input required maxLength={250} value={form.entity} onChange={(event) => set({ entity: event.target.value })} /></Field>
        <Field label="Nombre de quien recibe"><input maxLength={250} value={form.recipient_name} placeholder="Ej. ING. JUAN PÉREZ ROJAS" onChange={(event) => set({ recipient_name: event.target.value })} /></Field>
        <Field label="Cargo"><input maxLength={250} value={form.recipient_role} placeholder="Ej. Gerente General Regional" onChange={(event) => set({ recipient_role: event.target.value })} /></Field>
      </div>
      <div className="form-grid">
        <Field label="Tipo de oficio"><select value={form.letter_type} onChange={(event) => set({ letter_type: event.target.value as LetterType })}>
          {Object.entries(LETTER_TYPES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        {form.letter_type === 'otro' && <Field label="¿Qué tipo de oficio es?"><input required maxLength={120} value={form.letter_type_other}
          placeholder="Ej. Remisión de informe, Citación a reunión" onChange={(event) => set({ letter_type_other: event.target.value })} /></Field>}
      </div>
      <Field label="Referencia (completa, tal como figura en el oficio; una línea por referencia o literal)">
        <textarea rows={Math.min(12, Math.max(3, form.reference.split('\n').length + 1))} maxLength={REFERENCE_LENGTH} value={form.reference}
          placeholder={'a) Oficio N.° 001-2026-CG/ADE\nb) Carta N.° 015-2026-GRL'} onChange={(event) => set({ reference: event.target.value })} /></Field>

      <h3 className="form-section">Documentos relacionados</h3>
      <p className="muted">Documentos que cita el oficio: elija la relación y el registro que corresponde. Así la ficha de cada uno
        muestra el vínculo{extending ? ' y el nuevo vencimiento' : ''}.</p>
      <RelatedEditor rows={related} onChange={setRelated} letters={letters.filter((letter) => !letter.annulled)} />
      {extending && <><h3 className="form-section">Ampliación de plazo</h3>
        <ExtensionFields value={extension} onChange={setExtension} /></>}

      <h3 className="form-section">Información solicitada</h3>
      <div className="form-grid three">
        <Field label="¿Solicita información?"><select value={form.requests_info ? 'si' : 'no'} onChange={(event) => set({ requests_info: event.target.value === 'si' })}>
          <option value="no">No</option><option value="si">Sí</option></select></Field>
        {form.requests_info && <Field label="Cantidad de puntos (1 a 50)"><input inputMode="numeric" pattern="[0-9]*" value={points.length || ''}
          onChange={(event) => setCount(event.target.value)} placeholder="Ej. 5" /></Field>}
        {form.requests_info && <Field label="Plazo (días hábiles)"><input inputMode="numeric" value={form.business_days}
          onChange={(event) => set({ business_days: event.target.value.replace(/\D/g, '').slice(0, 3) })} /></Field>}
      </div>
      {form.requests_info && <>
        <div className="form-grid">
          <Field label="Fecha de notificación (opcional)"><input type="date" value={form.notified} onChange={(event) => set({ notified: event.target.value })} /></Field>
          <Field label="Medio de notificación"><select value={form.channel} disabled={!form.notified} onChange={(event) => set({ channel: event.target.value })}>
            {CHANNELS.map((channel) => <option key={channel}>{channel}</option>)}</select></Field>
        </div>
        <p className="muted">El plazo se cuenta desde el día siguiente de la notificación, solo en días hábiles. Puede registrar la notificación después.</p>
        {candidates.length > 0 && <Message kind="info" value="Este oficio reitera otro: en cada punto revise «Reitera el punto». La propuesta sale de lo que lee la IA («En el punto 22…») o del mismo numeral; un reiterativo solo repite puntos del original." />}
        <div className="points">{points.map((point, index) => <div className="point-row" key={index}>
          <Field label="N.°"><input value={point.numeral} maxLength={40} onChange={(event) => setPoint(index, { numeral: event.target.value })} /></Field>
          <Field label={`Resumen (${(point.summary || summaryOf(point.text)).length}/${SUMMARY})`}><input value={point.summary} maxLength={SUMMARY}
            placeholder={summaryOf(point.text) || 'Resumen en una línea'} onChange={(event) => setPoint(index, { summary: event.target.value })} /></Field>
          <div className="point-text"><Field label="Texto completo del punto"><textarea rows={Math.min(6, Math.max(2, Math.ceil(point.text.length / 120)))}
            value={point.text} onChange={(event) => setPoint(index, { text: event.target.value })} /></Field></div>
          {candidates.length > 0 && <div className="point-text"><Field label="Reitera el punto">
            <ReiteratesSelect value={point.reiterates_item_id} candidates={candidates} proposed={!chosen[index]}
              onChange={(value) => { setChosen((current) => ({ ...current, [index]: true })); setPoint(index, { reiterates_item_id: value }); }} />
          </Field></div>}
        </div>)}</div>
      </>}

      <Field label="Observaciones"><textarea rows={2} maxLength={12000} value={form.comment} onChange={(event) => set({ comment: event.target.value })} /></Field>
      {error && <Message value={error} />}
    </div>
    <footer className="form-actions">
      <button type="button" className="button secondary danger-text" onClick={discard}><Trash2 size={16} />Descartar</button>
      <span className="spacer" />
      <button type="button" className="button secondary" onClick={close}>Revisar después</button>
      <button type="submit" className="button primary" disabled={saving}>{saving ? 'Registrando…' : 'Aceptar registro'}</button>
    </footer>
  </form>;
}
