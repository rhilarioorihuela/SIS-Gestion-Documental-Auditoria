import { ArrowLeft, Eye, FileUp, ListPlus, PencilLine } from 'lucide-react';
import { useCallback, useState } from 'react';
import type { DocumentDetail, HistoryEntry, Item, Letter, LetterFile, LetterSheet, LetterSummary, LetterType } from './api';
import { json } from './api';
import { ItemDialog, RemoveItemDialog } from './items';
import { KINDS, LETTER_TYPES } from './outgoing';
import type { PageContext } from './pages';
import { DownloadButton, UploadDialog } from './repository';
import {
  Badge, Empty, Field, Form, Heading, Message, Modal, ReasonField, Remote, Table, canWrite, displayDate, letterTitle, nullable, value,
} from './ui';
import { DocumentViewer, canPreview } from './viewer';
import type { ViewableFile } from './viewer';

type Direction = 'emitida' | 'recibida';

/** Ficha de una comunicación: todo lo registrado del documento en una sola pantalla, con su corrección. */
export function LetterSheetPage(props: PageContext & { direction: Direction }) {
  const { api, base, detail, direction } = props;
  return <Remote<LetterSheet> api={api} path={`${base}/correspondence/${detail}`}>
    {(sheet, refresh) => <Sheet {...props} sheet={sheet} refresh={refresh} direction={direction} />}
  </Remote>;
}

type Dialog = { kind: 'correct' } | { kind: 'attach' } | { kind: 'item'; item?: Item } | { kind: 'remove'; item: Item };

function Sheet(props: PageContext & { sheet: LetterSheet; refresh: () => void; direction: Direction }) {
  const { api, base, sheet, refresh, direction, fetchFile } = props;
  const [dialog, setDialog] = useState<Dialog>();
  const [viewing, setViewing] = useState<ViewableFile>();
  const [notice, setNotice] = useState('');
  const close = useCallback(() => setDialog(undefined), []);
  const closeViewer = useCallback(() => setViewing(undefined), []);
  const saved = (message = '') => { close(); setNotice(message); refresh(); };
  const editable = canWrite(props.audit) && !sheet.annulled;
  const emitted = direction === 'emitida';
  const main = sheet.files.find((file) => file.main);
  const view = (file: LetterFile) => setViewing({ documentId: file.document_id, name: file.name, code: file.paper_code });
  const request = sheet.request;
  return <>
    <a className="back-link" href={`#/${direction}`}><ArrowLeft size={15} />Correspondencia {direction}</a>
    <Heading title={`${sheet.paper_code ? `${sheet.paper_code} · ` : ''}${letterTitle(sheet)}`} subtitle={sheet.subject} actions={<>
      {main && canPreview(main.name) && <button className="button secondary" onClick={() => view(main)}><Eye size={17} />Ver documento</button>}
      {editable && <button className="button primary" onClick={() => setDialog({ kind: 'correct' })}><PencilLine size={17} />Corregir datos</button>}
    </>} />
    {sheet.annulled && <Message value={`Registro anulado (antes ${sheet.annulled_code}). Motivo: ${sheet.annulled_reason}`} />}
    {notice && <Message kind="info" value={notice} />}

    <div className="detail-grid">
      <section className="card detail-card"><h2>Datos del documento</h2>
        <dl className="sheet-data">
          <dt>Código</dt><dd className="mono">{sheet.paper_code || '—'}</dd>
          <dt>Documento</dt><dd>{letterTitle(sheet)}</dd>
          <dt>Fecha</dt><dd>{displayDate(sheet.issued)}</dd>
          {emitted && <><dt>Tipo de oficio</dt><dd>{sheet.letter_type ? LETTER_TYPES[sheet.letter_type] : '—'}</dd></>}
          <dt>{emitted ? 'Entidad notificada' : 'Entidad'}</dt><dd>{sheet.entity || '—'}</dd>
          {emitted && <><dt>Dirigido a</dt><dd>{[sheet.recipient_name, sheet.recipient_role].filter(Boolean).join(' · ') || '—'}</dd></>}
          {sheet.unit && <><dt>Unidad orgánica</dt><dd>{sheet.unit}</dd></>}
          {sheet.reference && <><dt>Referencia</dt><dd>{sheet.reference}</dd></>}
          {sheet.reiterates.length > 0 && <><dt>Reitera</dt><dd><Links letters={sheet.reiterates} /></dd></>}
          {sheet.reiterated_by.length > 0 && <><dt>Reiterado por</dt><dd><Links letters={sheet.reiterated_by} /></dd></>}
          {sheet.responds_to.length > 0 && <><dt>Responde a</dt><dd><Links letters={sheet.responds_to} /></dd></>}
          {sheet.comment && <><dt>Observaciones</dt><dd className="pre-line">{sheet.comment}</dd></>}
        </dl>
      </section>
      {emitted ? <section className="card detail-card"><h2>Plazo y notificación</h2>
        {request ? <><dl className="sheet-data">
          <dt>Notificación</dt><dd>{request.notification ? `${displayDate(request.notification.effective)} · ${request.notification.channel}` : 'Sin registrar'}</dd>
          <dt>Plazo</dt><dd>{request.business_days} días hábiles</dd>
          <dt>Vencimiento vigente</dt><dd>{displayDate(request.due)} <Badge value={request.deadline} /></dd>
          <dt>Respuestas</dt><dd>{sheet.responses.length ? <Links letters={sheet.responses} /> : 'Aún no se registran'}</dd>
        </dl>
          <a className="button secondary compact" href={`#/requerimientos/${request.id}`}>Gestionar cargo, plazo y ampliaciones</a></>
          : <p className="muted">Este documento no registra un pedido de información con plazo.</p>}
      </section> : <section className="card detail-card"><h2>Recepciones</h2>
        {sheet.receipts.length ? <ul className="detail-list">{sheet.receipts.map((receipt) => <li key={receipt.id}>
          {displayDate(receipt.received)} · {receipt.channel || 'Medio no informado'}
          {receipt.sgd_codes.length > 0 && ` · SGD ${receipt.sgd_codes.join(', ')}`}</li>)}</ul>
          : <p className="muted">Sin recepciones registradas.</p>}
      </section>}
    </div>

    <div className="sheet-sections">
    {request && <section className="card"><header className="card-header"><div><h2>Puntos solicitados ({request.items?.length || 0})</h2>
      <p>Resumen y texto literal de cada numeral del oficio</p></div>
      {editable && <button className="button secondary compact" onClick={() => setDialog({ kind: 'item' })}><ListPlus size={15} />Agregar numeral</button>}</header>
      <Table headings={['N.°', 'Resumen', 'Texto completo', ...(editable ? ['Acciones'] : [])]} rows={(request.items || []).map((item) => [
        <strong>{item.parent_id ? '↳ ' : ''}{item.numeral}</strong>, item.description || '—', <span className="pre-line">{item.text}</span>,
        ...(editable ? [<div className="actions">
          <button className="link-button" onClick={() => setDialog({ kind: 'item', item })}>Corregir</button>
          <button className="link-button danger-text" onClick={() => setDialog({ kind: 'remove', item })}>Quitar</button></div>] : []),
      ])} pageSize={50} empty="Sin numerales registrados" />
    </section>}

    <section className="card"><header className="card-header"><div><h2>Archivos</h2>
      <p>El principal lleva el código del documento; los cargos y anexos, .1, .2…</p></div>
      {editable && <button className="button secondary compact" onClick={() => setDialog({ kind: 'attach' })}><FileUp size={15} />Adjuntar cargo o archivo</button>}</header>
      <div className="card-content">{sheet.files.length ? <ul className="file-list">{sheet.files.map((file) => <li key={file.id}>
        <span className="mono">{file.paper_code}</span><span className="file-name">{file.name}{file.main && <span className="muted"> · principal</span>}</span>
        {canPreview(file.name) && <button className="button secondary compact" onClick={() => view(file)}><Eye size={15} />Ver</button>}
        <DownloadButton download={props.download} path={`${base}/documents/${file.document_id}/source`} filename={file.name} label="Descargar" />
      </li>)}</ul> : <Empty title="Sin archivos" text="Adjunte el documento para poder consultarlo." />}</div>
    </section>

    {main && <DocumentText {...props} documentId={main.document_id} />}
    <History entries={sheet.history} emitted={emitted} />
    </div>

    {dialog?.kind === 'correct' && <CorrectionDialog {...props} close={close}
      onSaved={() => saved('Se guardó la corrección. El cambio y su motivo quedaron en el historial.')} />}
    {dialog?.kind === 'attach' && <UploadDialog {...props} close={close} onUploaded={refresh} letter={sheet.id}
      defaultGroup={emitted ? '02_REQUERIMIENTOS_INFORMACION' : '03_RESPUESTAS_ENTIDAD'} />}
    {dialog?.kind === 'item' && request && <ItemDialog api={api} base={base} requestId={request.id} items={request.items || []}
      edit={dialog.item} close={close} onSaved={() => saved(dialog.item ? 'Se corrigió el numeral.' : 'Se agregó el numeral.')} />}
    {dialog?.kind === 'remove' && <RemoveItemDialog api={api} base={base} item={dialog.item} close={close}
      onSaved={() => saved(`Se quitó el numeral ${dialog.item.numeral}.`)} />}
    {viewing && <DocumentViewer fetchFile={fetchFile} base={base} file={viewing} close={closeViewer} />}
  </>;
}

function Links({ letters }: { letters: LetterSummary[] }) {
  return <span className="stack-sm">{letters.map((letter) => <a key={letter.id} href={`#/${letter.direction}/${letter.id}`}>
    {letter.paper_code ? `${letter.paper_code} · ` : ''}{letterTitle(letter as Letter)}{letter.annulled && ' (anulado)'}</a>)}</span>;
}

/** Corrección de errores materiales. El código C no aparece como campo: no se puede cambiar. */
function CorrectionDialog({ api, base, sheet, direction, close, onSaved }: PageContext & {
  sheet: LetterSheet; direction: Direction; close: () => void; onSaved: () => void;
}) {
  const emitted = direction === 'emitida';
  const kinds = [...new Set([sheet.kind, ...KINDS])];
  const reiterated = new Set(sheet.reiterates.map((letter) => letter.id));
  const save = async (form: FormData) => {
    await api(`${base}/correspondence/${sheet.id}`, json('PUT', {
      kind: value(form, 'kind'), number: nullable(form, 'number'), issued: nullable(form, 'issued'), entity: value(form, 'entity'),
      recipient_name: emitted ? nullable(form, 'recipient_name') : sheet.recipient_name ?? null,
      recipient_role: emitted ? nullable(form, 'recipient_role') : sheet.recipient_role ?? null,
      unit: nullable(form, 'unit'), reference: nullable(form, 'reference'), subject: value(form, 'subject'), comment: value(form, 'comment'),
      ...(emitted ? { letter_type: nullable(form, 'letter_type') as LetterType | null, reiterates: form.getAll('reiterates') } : {}),
      reason: value(form, 'reason'),
    }));
    onSaved();
  };
  const fields = (options: Letter[]) => <Form close={close} label="Guardar corrección" onSave={save}>
    <Message kind="info" value={`El código ${sheet.paper_code || ''} no cambia. Corrija solo lo que no coincide con el documento.`} />
    <div className="form-grid three">
      <Field label="Tipo de documento"><select name="kind" defaultValue={sheet.kind}>{kinds.map((kind) => <option key={kind}>{kind}</option>)}</select></Field>
      <Field label="Número de documento"><input name="number" maxLength={120} defaultValue={sheet.number || ''} /></Field>
      <Field label="Fecha del documento"><input name="issued" type="date" defaultValue={sheet.issued || ''} /></Field>
    </div>
    <Field label="Asunto"><textarea name="subject" rows={2} required maxLength={350} defaultValue={sheet.subject} /></Field>
    {emitted && <div className="form-grid three">
      <Field label="Entidad notificada"><input name="entity" required maxLength={250} defaultValue={sheet.entity} /></Field>
      <Field label="Nombre de quien recibe"><input name="recipient_name" maxLength={250} defaultValue={sheet.recipient_name || ''} /></Field>
      <Field label="Cargo"><input name="recipient_role" maxLength={250} defaultValue={sheet.recipient_role || ''} /></Field>
    </div>}
    <div className="form-grid three">
      {emitted ? <Field label="Tipo de oficio"><select name="letter_type" defaultValue={sheet.letter_type || ''}>
        {!sheet.letter_type && <option value="">Sin clasificar</option>}{Object.entries(LETTER_TYPES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        : <Field label="Entidad"><input name="entity" required maxLength={250} defaultValue={sheet.entity} /></Field>}
      <Field label="Unidad orgánica"><input name="unit" maxLength={250} defaultValue={sheet.unit || ''} /></Field>
      <Field label="Referencia"><input name="reference" maxLength={250} defaultValue={sheet.reference || ''} /></Field>
    </div>
    {emitted && <fieldset className="checks reiterates"><legend>Oficios que reitera</legend>
      {options.length ? options.map((letter) => <label key={letter.id}><input type="checkbox" name="reiterates" value={letter.id}
        defaultChecked={reiterated.has(letter.id)} />{letter.paper_code} · {letterTitle(letter)} · {letter.subject}</label>)
        : <span className="muted">No hay otros oficios emitidos.</span>}
    </fieldset>}
    <Field label="Observaciones"><textarea name="comment" rows={2} maxLength={12000} defaultValue={sheet.comment} /></Field>
    <ReasonField />
  </Form>;
  return <Modal size="wide" title={`Corregir datos de ${sheet.paper_code || letterTitle(sheet)}`} close={close}>
    {emitted ? <Remote<Letter[]> api={api} path={`${base}/correspondence?direction=emitida&order=codigo`}>
      {(letters) => fields(letters.filter((letter) => letter.id !== sheet.id))}</Remote> : fields([])}
  </Modal>;
}

/** Texto leído del documento principal (digital u OCR), por página. Se carga solo al abrirlo. */
function DocumentText({ api, base, documentId }: PageContext & { documentId: string }) {
  const [open, setOpen] = useState(false);
  return <details className="card text-card" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary><strong>Texto del documento</strong><span className="muted">Lo leído del PDF, para consultarlo sin abrir el archivo</span></summary>
    {open && <Remote<DocumentDetail> api={api} path={`${base}/documents/${documentId}`}>{(document) => document.fragments.length
      ? <div className="document-text">{document.fragments.map((fragment) => <article key={fragment.id}>
        <h3>{fragment.anchor}{fragment.method === 'ocr' && <span className="muted"> · leído por OCR, puede tener errores</span>}</h3>
        <p className="pre-line">{fragment.text}</p></article>)}</div>
      : <p className="muted">El texto aún se está procesando o el archivo no tiene texto legible.</p>}</Remote>}
  </details>;
}

const ACTIONS: Record<string, string> = {
  comunicacion_emitida: 'Registro del documento', oficio_emitido_aceptado: 'Registro del oficio', respuesta_registrada: 'Registro de la respuesta',
  comunicacion_corregida: 'Corrección de datos', requerimiento_creado: 'Registro del pedido de información', numeral_creado: 'Numeral agregado',
  numeral_editado: 'Numeral corregido', numeral_retirado: 'Numeral quitado', cargo_registrado: 'Cargo de notificación',
  comunicacion_anulada: 'Anulación',
};
const FIELDS: Record<string, string> = {
  kind: 'Tipo de documento', number: 'Número', issued: 'Fecha', entity: 'Entidad', recipient_name: 'Nombre de quien recibe',
  recipient_role: 'Cargo', unit: 'Unidad orgánica', reference: 'Referencia', subject: 'Asunto', comment: 'Observaciones',
  letter_type: 'Tipo de oficio', reiterates: 'Oficios que reitera', numeral: 'Numeral', description: 'Resumen', text: 'Texto',
};

function shown(field: string, raw: unknown) {
  if (raw === null || raw === undefined || raw === '' || (Array.isArray(raw) && !raw.length)) return '(vacío)';
  if (Array.isArray(raw)) return raw.join(', ');
  if (field === 'letter_type') return LETTER_TYPES[raw as LetterType] || String(raw);
  if (field === 'issued') return displayDate(String(raw));
  return String(raw);
}

/** Historial: quién registró o corrigió qué, cuándo, por qué, y el valor anterior y el nuevo. */
function History({ entries, emitted }: { entries: HistoryEntry[]; emitted: boolean }) {
  return <section className="card"><header className="card-header"><div><h2>Historial</h2>
    <p>Registro y correcciones del {emitted ? 'oficio' : 'documento'}, con su motivo</p></div></header>
    <div className="card-content">{entries.length ? <ol className="history-list">{entries.map((entry) => <li key={entry.id}>
      <div className="history-head"><strong>{ACTIONS[entry.action] || entry.action}{entry.details.numeral && ` · numeral ${entry.details.numeral}`}</strong>
        <span className="muted">{displayDate(entry.created)} · {entry.actor}</span></div>
      {entry.details.reason && <p>Motivo: {entry.details.reason}</p>}
      {entry.details.changes && <ul>{Object.entries(entry.details.changes).map(([field, change]) => <li key={field}>
        {FIELDS[field] || field}: <s>{shown(field, change.antes)}</s> → <strong>{shown(field, change.ahora)}</strong></li>)}</ul>}
    </li>)}</ol> : <p className="muted">Sin movimientos registrados.</p>}</div>
  </section>;
}
