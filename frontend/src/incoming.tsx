import { AlertTriangle, ArrowDownAZ, ExternalLink, FileText, FolderUp, Loader2, Paperclip, RefreshCw, Sparkles, Trash2, Upload, X } from 'lucide-react';
import { useState } from 'react';
import type { Client, DraftAttachment, FileFetcher, IncomingDraft, Letter, ProposedRelated } from './api';
import { json, withRetry } from './api';
import { modelLabel } from './outgoing';
import { INCOMING_KINDS, INCOMING_TARGETS, RelatedEditor } from './related';
import { CHANNELS, Field, Message, Modal, Remote } from './ui';
import { openInNewTab } from './viewer';

export const INCOMING_DOCUMENT_KINDS = ['Oficio', 'Carta', 'Memorando', 'Informe', 'Correo', 'Otro'];

export const fileSize = (bytes: number) => bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} MB`
  : `${Math.max(1, Math.round(bytes / 1024))} KB`;

/**
 * Registrar un documento recibido de la entidad: 1) subir el documento principal (oficio, carta o el correo impreso
 * en PDF), que lee la IA; 2) revisar sus datos y subir los anexos; 3) aceptar: toma su código C2 y los anexos .1, .2…
 */
export function IncomingDialog({ api, base, fetchFile, ai, initial, close, onDone }: {
  api: Client; base: string; fetchFile: FileFetcher; ai: boolean; initial?: IncomingDraft;
  close: () => void; onDone: (message: string) => void;
}) {
  const [draft, setDraft] = useState<IncomingDraft | undefined>(initial);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  async function upload(file: File) {
    setError(''); setBusy(ai ? 'Subiendo el documento y leyéndolo con IA… puede tardar hasta un minuto.' : 'Subiendo el documento…');
    try {
      const body = new FormData(); body.append('file', file);
      setDraft(await api<IncomingDraft>(`${base}/incoming-drafts`, { method: 'POST', body }));
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(''); }
  }
  return <Modal size="wide" title={draft ? 'Revisar y registrar documento recibido' : 'Registrar documento recibido'} close={close}>
    {busy ? <div className="modal-body analyzing"><Loader2 className="spin" size={28} /><strong>{busy}</strong>
      <span className="muted">No cierre esta ventana.</span></div>
      : draft ? <Remote<Letter[]> api={api} path={`${base}/correspondence?order=codigo`}>{(letters) =>
        <Review key={draft.id} api={api} base={base} fetchFile={fetchFile} ai={ai} letters={letters} draft={draft} setDraft={setDraft}
          setBusy={setBusy} close={close} onDone={onDone} />}</Remote>
        : <div className="modal-body upload-step">
          {error && <Message value={error} />}
          <label className="drop-zone"><Upload size={30} /><strong>Seleccione el documento principal en PDF</strong>
            <span>{ai ? 'Es el oficio, carta, memorando o informe con el que la entidad remite la información. Si llegó por correo, imprima el correo como PDF y súbalo aquí. Claude lo leerá y propondrá los datos; los anexos se suben en el paso siguiente.'
              : 'La lectura con IA no está configurada: después de subirlo, complete los datos manualmente.'}</span>
            <input type="file" accept=".pdf,application/pdf" onChange={(event) => { const file = event.target.files?.[0]; if (file) upload(file); }} /></label>
          <p className="muted">Correo: en Outlook o Gmail use «Imprimir» → «Guardar como PDF». Así quedan registrados el remitente, la fecha y el texto.</p>
        </div>}
  </Modal>;
}

function Review({ api, base, fetchFile, ai, letters, draft, setDraft, setBusy, close, onDone }: {
  api: Client; base: string; fetchFile: FileFetcher; ai: boolean; letters: Letter[]; draft: IncomingDraft;
  setDraft: (draft: IncomingDraft) => void; setBusy: (value: string) => void; close: () => void; onDone: (message: string) => void;
}) {
  const proposal = draft.proposal;
  const [form, setForm] = useState(() => ({
    kind: INCOMING_DOCUMENT_KINDS.includes(proposal.kind) ? proposal.kind : 'Oficio', number: proposal.number || '',
    issued: proposal.issued || '', subject: proposal.subject || '', entity: proposal.entity || '', unit: proposal.unit || '',
    reference: proposal.reference || '', received: proposal.received || '', channel: proposal.channel || CHANNELS[0],
    sgd_codes: (proposal.sgd_codes || []).join(', '), completeness: proposal.completeness || 'parcial',
    requested_days: String(proposal.extension_request?.days || ''), comment: '',
  }));
  const [related, setRelated] = useState<ProposedRelated[]>(() => proposal.related || []);
  const [attachments, setAttachments] = useState<DraftAttachment[]>(draft.attachments || []);
  const [uploading, setUploading] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const set = (patch: Partial<typeof form>) => setForm((current) => ({ ...current, ...patch }));
  const asksExtension = related.some((row) => row.kind === 'solicita_ampliacion');

  async function reanalyze(advanced = false) {
    setError(''); setBusy(advanced ? 'Leyendo el documento con el modelo avanzado (Opus)…' : 'Leyendo nuevamente el documento con IA…');
    try { setDraft(await api<IncomingDraft>(`${base}/incoming-drafts/${draft.id}/analyze${advanced ? '?advanced=true' : ''}`, { method: 'POST' })); }
    catch (reason) { setError((reason as Error).message); } finally { setBusy(''); }
  }
  async function discard() {
    if (!confirm('¿Descartar este documento y sus anexos? No se registrarán.')) return;
    await api(`${base}/incoming-drafts/${draft.id}/discard`, { method: 'POST' }); onDone('Se descartó el documento.');
  }
  /** Sube los anexos uno por uno, para mostrar el avance y no perder lo ya subido si uno falla. */
  async function addFiles(files: FileList | null) {
    if (!files?.length) return;
    const list = Array.from(files).filter((file) => !file.name.startsWith('.') && !['desktop.ini', 'thumbs.db'].includes(file.name.toLowerCase()))
      .sort((a, b) => (a.webkitRelativePath || a.name).localeCompare(b.webkitRelativePath || b.name, 'es', { numeric: true }));
    const problems: string[] = [];
    for (const [index, file] of list.entries()) {
      setUploading(`Subiendo anexo ${index + 1} de ${list.length}: ${file.name}`);
      try {
        const body = new FormData(); body.append('file', file);
        body.append('path', file.webkitRelativePath || file.name);  // carpetas con que llegó: ordenan la respuesta de la entidad
        const entry = await withRetry(() => api<DraftAttachment>(`${base}/incoming-drafts/${draft.id}/attachments`, { method: 'POST', body }));
        setAttachments((current) => [...current, entry]);
      } catch (reason) { problems.push(`${file.name}: ${(reason as Error).message}`); }
    }
    setUploading('');
    setError(problems.length ? `No se subieron ${problems.length} archivo(s). ${problems.slice(0, 3).join(' · ')}` : '');
  }
  async function removeAttachment(entry: DraftAttachment) {
    await api(`${base}/incoming-drafts/${draft.id}/attachments/${entry.document_id}`, { method: 'DELETE' });
    setAttachments((current) => current.filter((item) => item.document_id !== entry.document_id));
  }
  async function accept() {
    setError('');
    if (!form.received) { setError('Indique la fecha en que se recibió el documento.'); return; }
    const links = related.filter((row) => row.letter_id).map((row) => ({ letter_id: row.letter_id, kind: row.kind }));
    if (Number(form.requested_days) && !links.some((link) => link.kind === 'solicita_ampliacion')) {
      setError('Elija en «Oficios que atiende» el oficio de la comisión cuyo plazo pide ampliar.'); return;
    }
    setSaving(true);
    try {
      const result = await api<{ letter: { paper_code: string }; files: number }>(`${base}/incoming-drafts/${draft.id}/accept`, json('POST', {
        kind: form.kind, number: form.number.trim() || null, issued: form.issued || null, entity: form.entity, unit: form.unit.trim() || null,
        subject: form.subject, reference: form.reference.trim() || null, comment: form.comment, related: links,
        requested_days: asksExtension && Number(form.requested_days) ? Number(form.requested_days) : null,
        received: form.received, channel: form.channel, completeness: form.completeness,
        sgd_codes: form.sgd_codes.split(',').map((code) => code.trim()).filter(Boolean),
        attachments: attachments.map((entry) => entry.document_id),
      }));
      const annexes = result.files - 1;
      onDone(`Se registró ${result.letter.paper_code}${annexes ? ` con ${annexes} anexo${annexes === 1 ? '' : 's'} (${result.letter.paper_code}.1 en adelante)` : ''}. `
        + 'El texto de los archivos se está leyendo en segundo plano para el buscador.');
    } catch (reason) { setError((reason as Error).message); } finally { setSaving(false); }
  }
  const sourceText = draft.source === 'texto' ? 'a partir del texto del PDF' : draft.source === 'ocr' ? 'a partir del texto reconocido por OCR (PDF escaneado)' : draft.source === 'imagen' ? 'leyendo las imágenes del PDF escaneado' : '';
  const duplicates = attachments.filter((entry) => entry.duplicate_of).length;
  return <form className="outgoing-review" onSubmit={(event) => { event.preventDefault(); accept(); }}>
    <div className="modal-body">
      <div className="draft-file"><FileText size={18} /><strong>{draft.document.name}</strong>
        <button type="button" className="button secondary compact" title="Ábralo al lado para comparar con los datos propuestos"
          onClick={() => openInNewTab(fetchFile, base, draft.document.id).catch((reason: Error) => setError(reason.message))}>
          <ExternalLink size={15} />Ver PDF en pestaña nueva</button></div>
      {draft.source !== 'manual' && <div className="ai-banner"><Sparkles size={18} /><div><strong>Propuesta de la IA {sourceText}</strong>
        <span>Revise cada campo y corrija lo necesario. El documento se registra solo cuando usted acepta.</span></div></div>}
      {draft.notes && <Message kind={draft.status === 'error' ? 'error' : 'info'} value={draft.notes} />}
      {proposal.notes && draft.source !== 'manual' && <Message kind="info" value={`Observaciones de la IA: ${proposal.notes}`} />}
      {draft.source !== 'manual' && draft.model && <p className="muted">Leído con {modelLabel(draft.model)}
        {draft.usage?.cost_usd != null && ` · costo aproximado US$ ${draft.usage.cost_usd.toFixed(3)}`}</p>}
      {ai && <div className="reread-actions">
        <button type="button" className="link-button" onClick={() => reanalyze()}><RefreshCw size={14} /> Volver a leer con IA</button>
        <button type="button" className="link-button" onClick={() => reanalyze(true)}
          title="Para documentos largos, con tablas o escaneos de mala calidad. Cuesta unas 25 veces más."><Sparkles size={14} /> Leer con modelo avanzado (Opus)</button>
      </div>}

      <h3 className="form-section">Datos del documento</h3>
      <div className="form-grid three">
        <Field label="Tipo de documento"><select value={form.kind} onChange={(event) => set({ kind: event.target.value })}>
          {INCOMING_DOCUMENT_KINDS.map((kind) => <option key={kind}>{kind}</option>)}</select></Field>
        <Field label="Número de documento"><input value={form.number} maxLength={120} onChange={(event) => set({ number: event.target.value })}
          placeholder={form.kind === 'Correo' ? 'Los correos no tienen número' : 'Ej. 783-2026-GRL/GRI/DRTC-D'} /></Field>
        <Field label={form.kind === 'Correo' ? 'Fecha de envío' : 'Fecha del documento'}><input type="date" value={form.issued} onChange={(event) => set({ issued: event.target.value })} /></Field>
      </div>
      <Field label="Asunto"><textarea rows={2} required maxLength={350} value={form.subject} onChange={(event) => set({ subject: event.target.value })} /></Field>
      <div className="form-grid">
        <Field label="Entidad que remite"><input required maxLength={250} value={form.entity} onChange={(event) => set({ entity: event.target.value })} /></Field>
        <Field label={form.kind === 'Correo' ? 'Remitente (nombre y cargo)' : 'Dependencia que remite'}><input maxLength={250} value={form.unit}
          placeholder="Ej. Dirección Regional de Transportes y Comunicaciones" onChange={(event) => set({ unit: event.target.value })} /></Field>
      </div>
      <Field label="Referencia (completa, tal como figura en el documento)"><textarea rows={3} maxLength={6000} value={form.reference}
        onChange={(event) => set({ reference: event.target.value })} /></Field>

      <h3 className="form-section">Recepción</h3>
      <div className="form-grid four">
        <Field label="Fecha de recepción"><input type="date" required value={form.received} onChange={(event) => set({ received: event.target.value })} /></Field>
        <Field label="Medio de recepción"><select value={form.channel} onChange={(event) => set({ channel: event.target.value })}>
          {[...new Set([form.channel, ...CHANNELS])].map((channel) => <option key={channel}>{channel}</option>)}</select></Field>
        <Field label="Códigos SGD"><input value={form.sgd_codes} placeholder="Separados por comas" onChange={(event) => set({ sgd_codes: event.target.value })} /></Field>
        <Field label="Tipo de entrega"><select value={form.completeness} onChange={(event) => set({ completeness: event.target.value as 'parcial' | 'completa' })}>
          <option value="parcial">Parcial</option><option value="completa">Completa (declarada por la entidad)</option></select></Field>
      </div>

      <h3 className="form-section">Oficios que atiende</h3>
      <p className="muted">Oficios de la comisión que este documento responde o cuyo plazo pide ampliar, y comunicaciones anteriores de la
        entidad que complementa. Las citas que aún no están registradas quedan como «No registrado aún» y no se vinculan.</p>
      <RelatedEditor rows={related} onChange={setRelated} letters={letters.filter((letter) => !letter.annulled)}
        kinds={INCOMING_KINDS} targets={INCOMING_TARGETS} />
      {asksExtension && <div className="form-grid four"><Field label="Días hábiles que solicita"><input inputMode="numeric" value={form.requested_days}
        placeholder="Opcional" onChange={(event) => set({ requested_days: event.target.value.replace(/\D/g, '').slice(0, 3) })} /></Field></div>}
      {proposal.answered_points?.length > 0 && <p className="muted">Puntos que el documento declara atender: <strong>{proposal.answered_points.join(', ')}</strong>.
        La relación de cada anexo con los puntos se trabajará en la Matriz de seguimiento.</p>}

      <h3 className="form-section">Anexos ({attachments.length})</h3>
      {proposal.listed_attachments?.length > 0 && <details className="listed-annexes"><summary>El documento menciona {proposal.listed_attachments.length} anexo(s)</summary>
        <ol>{proposal.listed_attachments.map((item, index) => <li key={index}>{item}</li>)}</ol></details>}
      <div className="annex-actions">
        <label className="button secondary compact"><Paperclip size={15} />Agregar archivos
          <input type="file" multiple hidden onChange={(event) => { addFiles(event.target.files); event.target.value = ''; }} /></label>
        <label className="button secondary compact"><FolderUp size={15} />Agregar una carpeta
          <input type="file" multiple hidden {...{ webkitdirectory: '' }} onChange={(event) => { addFiles(event.target.files); event.target.value = ''; }} /></label>
        {attachments.length > 1 && <button type="button" className="link-button" onClick={() => setAttachments((current) => [...current].sort((a, b) => (a.path || a.name).localeCompare(b.path || b.name, 'es', { numeric: true })))}>
          <ArrowDownAZ size={15} /> Ordenar por carpeta y nombre</button>}
      </div>
      {uploading && <p className="annex-progress"><Loader2 className="spin" size={15} /> {uploading}</p>}
      {attachments.length ? <ol className="annex-list">{attachments.map((entry, index) => <li key={entry.document_id}>
        <span className="mono annex-order">.{index + 1}</span><span className="file-name" title={entry.path || entry.name}>{entry.path && entry.path !== entry.name
          ? <><span className="muted">{entry.path.slice(0, entry.path.length - entry.name.length)}</span>{entry.name}</> : entry.name}</span><span className="muted">{fileSize(entry.size)}</span>
        {entry.duplicate_of && <span className="annex-warning" title="El mismo archivo ya forma parte de otro registro"><AlertTriangle size={14} /> ya registrado como {entry.duplicate_of}</span>}
        <button type="button" className="icon-button" aria-label={`Quitar ${entry.name}`} title="Quitar" onClick={() => removeAttachment(entry)}><X size={15} /></button>
      </li>)}</ol> : <p className="muted">Sin anexos. Puede subir archivos sueltos, una carpeta completa o un ZIP; se registrarán en este orden como .1, .2…</p>}
      {duplicates > 0 && <p className="muted">{duplicates} anexo(s) ya estaban registrados en otro documento: se registran igual (la entidad los volvió a enviar) y se marcan en el índice.</p>}

      <Field label="Observaciones"><textarea rows={2} maxLength={12000} value={form.comment} onChange={(event) => set({ comment: event.target.value })} /></Field>
      {error && <Message value={error} />}
    </div>
    <footer className="form-actions">
      <button type="button" className="button secondary danger-text" onClick={discard}><Trash2 size={16} />Descartar</button>
      <span className="spacer" />
      <button type="button" className="button secondary" onClick={close}>Revisar después</button>
      <button type="submit" className="button primary" disabled={saving || Boolean(uploading)}>{saving ? 'Registrando…' : 'Aceptar registro'}</button>
    </footer>
  </form>;
}
