import { ArrowLeft, CalendarClock, CheckCircle2, ClipboardCheck, Eye, FileUp, FolderTree, Link2, ListPlus, MailWarning, MessageSquareWarning, PencilLine } from 'lucide-react';
import { useCallback, useState } from 'react';
import { AnnexDialog } from './annexes';
import { ChainSection, PairingDialog } from './chain';
import type {
  CorrectionRequest, DocumentDetail, HistoryEntry, Item, Letter, LetterFile, LetterSheet, LetterType, ProposedRelated, RequestRecord,
} from './api';
import { json } from './api';
import { ItemDialog, RemoveItemDialog } from './items';
import { KINDS, LETTER_TYPES, REFERENCE_LENGTH, letterTypeLabel } from './outgoing';
import type { PageContext } from './pages';
import { DownloadButton, UploadDialog } from './repository';
import {
  Badge, Empty, Field, Form, Heading, Message, Modal, ReasonField, Remote, Table, canCorrect, canWrite, displayDate, letterTitle, nullable, value,
} from './ui';
import { DocumentViewer, canPreview } from './viewer';
import type { ViewableFile } from './viewer';
import {
  DECISIONS, ExtensionFields, INCOMING_KINDS, INCOMING_TARGETS, RelatedEditor, RelatedList, extensionPayload, letterLabel,
} from './related';
import type { ExtensionForm } from './related';

type Direction = 'emitida' | 'recibida';

/** Ficha de una comunicación: todo lo registrado del documento en una sola pantalla, con su corrección. */
export function LetterSheetPage(props: PageContext & { direction: Direction }) {
  const { api, base, detail, direction } = props;
  return <Remote<LetterSheet> api={api} path={`${base}/correspondence/${detail}`}>
    {(sheet, refresh) => <Sheet {...props} sheet={sheet} refresh={refresh} direction={direction} />}
  </Remote>;
}

type Dialog = { kind: 'correct' } | { kind: 'extension' } | { kind: 'attach' } | { kind: 'item'; item?: Item } | { kind: 'remove'; item: Item }
  | { kind: 'pair'; letterId: string } | { kind: 'ask' } | { kind: 'resolve'; entry: CorrectionRequest };

function Sheet(props: PageContext & { sheet: LetterSheet; refresh: () => void; direction: Direction }) {
  const { api, base, sheet, refresh, direction, fetchFile } = props;
  const [dialog, setDialog] = useState<Dialog>();
  const [viewing, setViewing] = useState<ViewableFile>();
  const [notice, setNotice] = useState('');
  const [annexes, setAnnexes] = useState(false);
  const close = useCallback(() => setDialog(undefined), []);
  const closeViewer = useCallback(() => setViewing(undefined), []);
  const [chainVersion, setChainVersion] = useState(0);
  const saved = (message = '') => { close(); setNotice(message); refresh(); setChainVersion((value) => value + 1); };
  const editable = canWrite(props.audit) && !sheet.annulled;
  // Corregir lo registrado: solo jefatura, supervisión o administración; los integrantes lo solicitan (15/12/2026).
  const corrector = canCorrect(props.audit) && !sheet.annulled;
  const emitted = direction === 'emitida';
  const main = sheet.files.find((file) => file.main);
  const view = (file: LetterFile) => setViewing({ documentId: file.document_id, name: file.name, code: file.paper_code });
  const request = sheet.request;
  const extending = emitted && sheet.letter_type === 'ampliacion';
  // Las respuestas de la entidad se muestran junto al plazo; el resto de vínculos, en los datos del documento.
  const responses = sheet.related_by.filter((entry) => entry.relation === 'responde');
  const reiterates = emitted && sheet.related.some((entry) => entry.relation === 'reitera');
  const citedBy = request ? sheet.related_by.filter((entry) => entry.relation !== 'responde') : sheet.related_by;
  const extensionCard = <ExtensionCard sheet={sheet} editable={editable} open={() => setDialog({ kind: 'extension' })} />;
  return <>
    <a className="back-link" href={`#/${direction}`}><ArrowLeft size={15} />Correspondencia {direction}</a>
    <Heading title={`${sheet.paper_code ? `${sheet.paper_code} · ` : ''}${letterTitle(sheet)}`} subtitle={sheet.subject} actions={<>
      {main && canPreview(main.name) && <button className="button secondary" onClick={() => view(main)}><Eye size={17} />Ver documento</button>}
      {editable && emitted && (request?.items || []).length > 0 && <a className="button secondary" href={`#/reiterativo/${sheet.id}`}
        title="Reiterar en un solo oficio lo que la entidad no completó"><MailWarning size={17} />Hacer reiterativo</a>}
      {corrector && <button className="button primary" onClick={() => setDialog({ kind: 'correct' })}><PencilLine size={17} />Corregir datos</button>}
      {editable && !corrector && <button className="button secondary" onClick={() => setDialog({ kind: 'ask' })}
        title="Las correcciones las hace el jefe de comisión, el supervisor o la administración"><MessageSquareWarning size={17} />Solicitar corrección</button>}
    </>} />
    {sheet.annulled && <Message value={`Registro anulado (antes ${sheet.annulled_code}). Motivo: ${sheet.annulled_reason}`} />}
    {notice && <Message kind="info" value={notice} />}
    <PendingCorrections {...props} letterId={sheet.id} version={sheet.history.length} corrector={corrector}
      resolve={(entry) => setDialog({ kind: 'resolve', entry })} />

    <div className="detail-grid">
      <section className="card detail-card"><h2>Datos del documento</h2>
        <dl className="sheet-data">
          <dt>Código</dt><dd className="mono">{sheet.paper_code || '—'}</dd>
          <dt>Documento</dt><dd>{letterTitle(sheet)}</dd>
          <dt>Fecha</dt><dd>{displayDate(sheet.issued)}</dd>
          {emitted && <><dt>Tipo de oficio</dt><dd>{letterTypeLabel(sheet.letter_type, sheet.letter_type_other)}</dd></>}
          <dt>{emitted ? 'Entidad notificada' : 'Entidad'}</dt><dd>{sheet.entity || '—'}</dd>
          {emitted && <><dt>Dirigido a</dt><dd>{[sheet.recipient_name, sheet.recipient_role].filter(Boolean).join(' · ') || '—'}</dd></>}
          {sheet.unit && <><dt>Unidad orgánica</dt><dd>{sheet.unit}</dd></>}
          {sheet.reference && <><dt>Referencia</dt><dd className="pre-line">{sheet.reference}</dd></>}
          <RelatedList entries={sheet.related} />
          <RelatedList entries={citedBy} incoming />
          {sheet.comment && <><dt>Observaciones</dt><dd className="pre-line">{sheet.comment}</dd></>}
        </dl>
      </section>
      {extending && !request ? extensionCard : emitted ? <section className="card detail-card"><h2>Plazo y notificación</h2>
        {request?.extension_pending && <div className="pending-extension">
          <strong>La entidad pidió ampliación de plazo{request.extension_pending.requested_days ? ` (${request.extension_pending.requested_days} días hábiles)` : ''}</strong>
          <span>Con {request.extension_pending.letter_id ? <a href={`#/recibida/${request.extension_pending.letter_id}`}>{request.extension_pending.reference}</a>
            : request.extension_pending.reference}{request.extension_pending.effective ? `, recibido el ${displayDate(request.extension_pending.effective)}` : ''}.
            Responda hoy o, a más tardar, mañana con un oficio de ampliación que indique los días concedidos (o la denegación).
            Mientras tanto no figura como vencido.</span></div>}
        {request ? <><dl className="sheet-data">
          <dt>Notificación</dt><dd>{request.notification ? `${displayDate(request.notification.effective)} · ${request.notification.channel}` : 'Sin registrar'}</dd>
          <dt>Plazo</dt><dd>{request.business_days} días hábiles</dd>
          <dt>Vencimiento vigente</dt><dd>{displayDate(request.due)} <Badge value={request.deadline} /></dd>
          <dt>Respuestas</dt><dd>{responses.length ? <span className="stack-sm">{responses.map((letter) =>
            <a key={letter.id} href={`#/${letter.direction}/${letter.id}`}>{letterLabel(letter)}</a>)}</span> : 'Aún no se registran'}</dd>
          {request.extensions.length > 0 && <><dt>Ampliaciones</dt><dd><Extensions request={request} /></dd></>}
        </dl>
          <a className="button secondary compact" href={`#/requerimientos/${request.id}`}>Gestionar cargo, plazo y ampliaciones</a></>
          : <p className="muted">Este documento no registra un pedido de información con plazo.</p>}
      </section> : <section className="card detail-card"><h2>Recepciones</h2>
        {sheet.receipts.length ? <ul className="detail-list">{sheet.receipts.map((receipt) => <li key={receipt.id}>
          {displayDate(receipt.received)} · {receipt.channel || 'Medio no informado'}
          {receipt.sgd_codes.length > 0 && ` · SGD ${receipt.sgd_codes.join(', ')}`}</li>)}</ul>
          : <p className="muted">Sin recepciones registradas.</p>}
        {(sheet.timeliness || []).length > 0 && <><h3 className="form-section">Oportunidad de la respuesta</h3>
          <ul className="detail-list timeliness">{sheet.timeliness!.map((entry) => <li key={entry.id}>
            <span>Responde a <a href={`#/emitida/${entry.id}`}>{letterLabel(entry)}</a>{entry.due ? `, que vencía el ${displayDate(entry.due)}` : ' (sin vencimiento registrado)'}</span>
            {entry.due && entry.received ? entry.late_days > 0
              ? <strong className="danger-text">Fuera de plazo: {entry.late_days} día(s) hábil(es) después del vencimiento</strong>
              : <span className="success-text">Dentro del plazo</span> : null}
          </li>)}</ul></>}
      </section>}
    </div>

    <div className="sheet-sections">
    {extending && request && extensionCard}
    {request && <section className="card"><header className="card-header"><div><h2>Puntos solicitados ({request.items?.length || 0})</h2>
      <p>Resumen y texto literal de cada numeral del oficio</p></div>
      <div className="actions">
        {editable && reiterates && <button className="button secondary compact" title="Qué punto del oficio reiterado repite cada punto"
          onClick={() => setDialog({ kind: 'pair', letterId: sheet.id })}><Link2 size={15} />Emparejar puntos</button>}
        {editable && <button className="button secondary compact" onClick={() => setDialog({ kind: 'item' })}><ListPlus size={15} />Agregar numeral</button>}
        {(request.items || []).length > 0 && <a className="button primary compact" href={`#/evaluacion/${sheet.id}`}
          title="¿Con todo lo recibido, cada punto está completo? Con apoyo de ChatGPT"><ClipboardCheck size={15} />Evaluación por punto</a>}
      </div></header>
      <Table headings={['N.°', 'Resumen', 'Texto completo', ...(editable ? ['Acciones'] : [])]} rows={(request.items || []).map((item) => [
        <strong>{item.parent_id ? '↳ ' : ''}{item.numeral}</strong>, item.description || '—', <span className="pre-line">{item.text}</span>,
        ...(editable ? [<div className="actions">
          <button className="link-button" onClick={() => setDialog({ kind: 'item', item })}>Corregir</button>
          <button className="link-button danger-text" onClick={() => setDialog({ kind: 'remove', item })}>Quitar</button></div>] : []),
      ])} pageSize={50} empty="Sin numerales registrados" />
    </section>}

    {emitted && <ChainSection api={api} base={base} letterId={sheet.id} editable={editable} version={chainVersion}
      pair={(letterId) => setDialog({ kind: 'pair', letterId })} />}

    <section className="card"><header className="card-header"><div><h2>Archivos</h2>
      <p>{emitted ? 'El principal lleva el código del documento; los cargos y anexos, .1, .2…'
        : 'El principal lleva el código del documento; sus anexos, .1, .2… Para agregar, reemplazar o retirar anexos use «Anexos y puntos».'}</p></div>
      <div className="actions">{!emitted && sheet.files.length > 0 && !sheet.annulled && <button className="button primary compact" onClick={() => setAnnexes(true)}>
        <FolderTree size={15} />Anexos y puntos ({sheet.files.filter((file) => !file.main).length})</button>}
      {editable && emitted && <button className="button secondary compact" onClick={() => setDialog({ kind: 'attach' })}><FileUp size={15} />Adjuntar cargo o archivo</button>}</div></header>
      <div className="card-content">{sheet.files.length ? <ul className="file-list">{(emitted || sheet.files.length <= 6 ? sheet.files : sheet.files.slice(0, 3)).map((file) => <li key={file.id}>
        <span className="mono">{file.paper_code}</span><span className="file-name">{file.name}{file.main && <span className="muted"> · principal</span>}</span>
        {canPreview(file.name) && <button className="button secondary compact" onClick={() => view(file)}><Eye size={15} />Ver</button>}
        <DownloadButton download={props.download} path={`${base}/documents/${file.document_id}/source`} filename={file.name} label="Descargar" />
      </li>)}</ul> : <Empty title="Sin archivos" text="Adjunte el documento para poder consultarlo." />}
      {!emitted && sheet.files.length > 6 && <p className="muted">y {sheet.files.length - 3} archivos más: véalos ordenados por carpeta en «Anexos y puntos».</p>}</div>
    </section>
    {annexes && <AnnexDialog api={props.api} base={base} fetchFile={props.fetchFile} letterId={sheet.id} readOnly={!editable} corrector={corrector} close={() => setAnnexes(false)} />}

    {main && <DocumentText {...props} documentId={main.document_id} />}
    <History entries={sheet.history} emitted={emitted} />
    </div>

    {dialog?.kind === 'correct' && <CorrectionDialog {...props} close={close}
      onSaved={() => saved('Se guardó la corrección. El cambio y su motivo quedaron en el historial.')} />}
    {dialog?.kind === 'extension' && <ExtensionDialog {...props} close={close}
      onSaved={() => saved('Se registró la ampliación y se recalcularon los vencimientos.')} />}
    {dialog?.kind === 'attach' && <UploadDialog {...props} close={close} onUploaded={refresh} letter={sheet.id}
      defaultGroup={emitted ? '02_REQUERIMIENTOS_INFORMACION' : '03_RESPUESTAS_ENTIDAD'} />}
    {dialog?.kind === 'item' && request && <ItemDialog api={api} base={base} requestId={request.id} items={request.items || []}
      edit={dialog.item} close={close} onSaved={() => saved(dialog.item ? 'Se corrigió el numeral.' : 'Se agregó el numeral.')} />}
    {dialog?.kind === 'remove' && <RemoveItemDialog api={api} base={base} item={dialog.item} close={close}
      onSaved={() => saved(`Se quitó el numeral ${dialog.item.numeral}.`)} />}
    {dialog?.kind === 'pair' && <PairingDialog api={api} base={base} letterId={dialog.letterId} close={close} onSaved={saved} />}
    {dialog?.kind === 'ask' && <AskCorrectionDialog {...props} close={close}
      onSaved={() => saved('Se envió la solicitud. El jefe de comisión o el supervisor la verán pendiente en esta ficha y en el tablero.')} />}
    {dialog?.kind === 'resolve' && <ResolveCorrectionDialog {...props} entry={dialog.entry} close={close}
      onSaved={() => saved('La solicitud quedó atendida y registrada en el historial.')} />}
    {viewing && <DocumentViewer fetchFile={fetchFile} base={base} file={viewing} close={closeViewer} />}
  </>;
}

/** Ampliaciones registradas en un oficio con plazo: quién la concedió, días y nuevo vencimiento. */
function Extensions({ request }: { request: RequestRecord }) {
  return <span className="stack-sm">{request.extensions.map((extension) => <span key={extension.id}>
    {DECISIONS[extension.decision as keyof typeof DECISIONS]?.split(' (')[0] || extension.decision} ·{' '}
    {extension.letter_id ? <a href={`#/emitida/${extension.letter_id}`}>{extension.reference}</a> : extension.reference}
    {extension.days ? ` · ${extension.days} días hábiles` : ''}
    {extension.granted_due && ` · vence ${displayDate(extension.granted_due)}`}</span>)}</span>;
}

/** Ampliación que concede un oficio de ampliación: decisión, días y el nuevo vencimiento de cada oficio ampliado. */
function ExtensionCard({ sheet, editable, open }: { sheet: LetterSheet; editable: boolean; open: () => void }) {
  const grant = sheet.extension;
  const pending = sheet.related.filter((entry) => entry.relation === 'concede_ampliacion');
  return <section className="card detail-card"><h2>Ampliación de plazo</h2>
    {grant ? <><dl className="sheet-data">
      <dt>Decisión</dt><dd>{DECISIONS[grant.decision]}</dd>
      {grant.days && <><dt>Días concedidos</dt><dd>{grant.days} días hábiles{grant.requested_days ? ` (la entidad pidió ${grant.requested_days})` : ''}</dd></>}
      <dt>Rige desde</dt><dd>{displayDate(grant.effective)}</dd>
    </dl>
      <table className="extension-table"><thead><tr><th>Oficio ampliado</th><th>Vencía</th><th>Nuevo vencimiento</th></tr></thead>
        <tbody>{grant.targets.map((target) => <tr key={target.id}>
          <td><a href={`#/emitida/${target.id}`}>{letterLabel(target)}</a></td>
          <td>{target.base_due ? displayDate(target.base_due) : 'Sin notificación'}</td>
          <td><strong>{grant.decision === 'denegada' ? 'Sin cambio' : target.granted_due ? displayDate(target.granted_due) : 'Al registrar la notificación'}</strong></td>
        </tr>)}</tbody></table></>
      : <Message kind="info" value={pending.length ? `Amplía el plazo de ${pending.map(letterLabel).join(', ')}, pero aún no se registran los días concedidos.`
        : 'Aún no se indica a qué oficio amplía el plazo ni los días concedidos.'} />}
    {editable && <button className="button secondary compact" onClick={open}><CalendarClock size={15} />
      {grant ? 'Corregir ampliación' : 'Registrar ampliación'}</button>}
  </section>;
}

/** Registrar o corregir la ampliación: oficios ampliados, decisión y días. Al corregir se pide el motivo. */
function ExtensionDialog({ api, base, sheet, close, onSaved }: PageContext & { sheet: LetterSheet; close: () => void; onSaved: () => void }) {
  const grant = sheet.extension;
  const [targets, setTargets] = useState<string[]>(() => grant ? grant.targets.map((target) => target.id)
    : sheet.related.filter((entry) => entry.relation === 'concede_ampliacion').map((entry) => entry.id));
  const [form, setForm] = useState<ExtensionForm>(() => ({
    decision: grant?.decision || 'concedida', days: String(grant?.days || ''), requested_days: String(grant?.requested_days || ''),
    effective: grant?.effective || '',
  }));
  return <Modal size="wide" title={`${grant ? 'Corregir' : 'Registrar'} ampliación de ${sheet.paper_code || letterTitle(sheet)}`} close={close}>
    <Remote<RequestRecord[]> api={api} path={`${base}/requests`}>{(requests) => <Form close={close} label="Guardar ampliación" onSave={async (data) => {
      const grantData = extensionPayload(form);
      if (!targets.length) throw new Error('Elija el oficio u oficios cuyo plazo se amplía.');
      if (grantData.error) throw new Error(grantData.error);
      await api(`${base}/correspondence/${sheet.id}/extension`, json('PUT', { ...grantData.payload, targets, reason: value(data, 'reason') || null }));
      onSaved();
    }}>
      <fieldset className="checks reiterates"><legend>Oficios cuyo plazo se amplía</legend>
        {requests.filter((request) => request.letter.id !== sheet.id && !request.letter.annulled).map((request) => <label key={request.id}>
          <input type="checkbox" checked={targets.includes(request.letter.id)}
            onChange={(event) => setTargets(event.target.checked ? [...targets, request.letter.id] : targets.filter((id) => id !== request.letter.id))} />
          {letterLabel(request.letter)} · {request.letter.subject} · vence {displayDate(request.due)}</label>)}
      </fieldset>
      <ExtensionFields value={form} onChange={setForm} />
      {grant ? <ReasonField /> : null}
    </Form>}</Remote>
  </Modal>;
}

/** Corrección de errores materiales. El código C no aparece como campo: no se puede cambiar. */
function CorrectionDialog({ api, base, sheet, direction, close, onSaved }: PageContext & {
  sheet: LetterSheet; direction: Direction; close: () => void; onSaved: () => void;
}) {
  const emitted = direction === 'emitida';
  const kinds = [...new Set([sheet.kind, ...KINDS])];
  const editableRelations = ['reitera', 'responde', 'referencia'] as const;
  const [letterType, setLetterType] = useState<string>(sheet.letter_type || '');
  const relationKinds: readonly string[] = emitted ? editableRelations : INCOMING_KINDS;
  const [related, setRelated] = useState<ProposedRelated[]>(() => sheet.related
    .filter((entry) => relationKinds.includes(entry.relation))
    .map((entry) => ({ kind: entry.relation as ProposedRelated['kind'], letter_id: entry.id })));
  const [days, setDays] = useState(String(sheet.requested_days || ''));
  const asksExtension = related.some((row) => row.kind === 'solicita_ampliacion' && row.letter_id);
  const links = related.filter((row) => row.letter_id).map((row) => ({ letter_id: row.letter_id, kind: row.kind }));
  const save = async (form: FormData) => {
    await api(`${base}/correspondence/${sheet.id}`, json('PUT', {
      kind: value(form, 'kind'), number: nullable(form, 'number'), issued: nullable(form, 'issued'), entity: value(form, 'entity'),
      recipient_name: emitted ? nullable(form, 'recipient_name') : sheet.recipient_name ?? null,
      recipient_role: emitted ? nullable(form, 'recipient_role') : sheet.recipient_role ?? null,
      unit: nullable(form, 'unit'), reference: nullable(form, 'reference'), subject: value(form, 'subject'), comment: value(form, 'comment'),
      ...(emitted ? { letter_type: nullable(form, 'letter_type') as LetterType | null,
        letter_type_other: letterType === 'otro' ? nullable(form, 'letter_type_other') : null,
        related: links } : { links, requested_days: asksExtension && Number(days) ? Number(days) : null }),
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
      {emitted ? <Field label="Tipo de oficio"><select name="letter_type" value={letterType} onChange={(event) => setLetterType(event.target.value)}>
        {!sheet.letter_type && <option value="">Sin clasificar</option>}{Object.entries(LETTER_TYPES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
        : <Field label="Entidad"><input name="entity" required maxLength={250} defaultValue={sheet.entity} /></Field>}
      {emitted && letterType === 'otro' && <Field label="¿Qué tipo de oficio es?"><input name="letter_type_other" required maxLength={120}
        defaultValue={sheet.letter_type_other || ''} placeholder="Ej. Remisión de informe" /></Field>}
      <Field label="Unidad orgánica"><input name="unit" maxLength={250} defaultValue={sheet.unit || ''} /></Field>
    </div>
    <Field label="Referencia (completa, tal como figura; una línea por referencia o literal)">
      <textarea name="reference" rows={Math.min(12, Math.max(3, (sheet.reference || '').split('\n').length + 1))} maxLength={REFERENCE_LENGTH}
        defaultValue={sheet.reference || ''} /></Field>
    {emitted ? <fieldset className="checks related-fieldset"><legend>Documentos relacionados</legend>
      <RelatedEditor rows={related} onChange={setRelated} letters={options} kinds={[...editableRelations]} />
      {sheet.letter_type === 'ampliacion' && <p className="muted">Los oficios cuyo plazo se amplía se corrigen con «Corregir ampliación».</p>}
    </fieldset> : <fieldset className="checks related-fieldset"><legend>Oficios que atiende</legend>
      <p className="muted">Oficio de la comisión que este documento responde o cuyo plazo pide ampliar, y comunicación anterior de la entidad
        que complementa. El código {sheet.paper_code} no cambia. Si quita un oficio cuyos puntos ya tienen anexos relacionados y confirmados,
        primero quite esas relaciones en «Anexos y puntos».</p>
      <RelatedEditor rows={related} onChange={setRelated} letters={options} kinds={INCOMING_KINDS} targets={INCOMING_TARGETS}
        defaultKind="responde" />
      {asksExtension && <div className="form-grid four"><Field label="Días hábiles que solicita"><input inputMode="numeric" value={days}
        placeholder="Opcional" onChange={(event) => setDays(event.target.value.replace(/\D/g, '').slice(0, 3))} /></Field></div>}
    </fieldset>}
    <Field label="Observaciones"><textarea name="comment" rows={2} maxLength={12000} defaultValue={sheet.comment} /></Field>
    <ReasonField />
  </Form>;
  return <Modal size="wide" title={`Corregir datos de ${sheet.paper_code || letterTitle(sheet)}`} close={close}>
    <Remote<Letter[]> api={api} path={`${base}/correspondence?order=codigo`}>
      {(letters) => fields(letters.filter((letter) => letter.id !== sheet.id && !letter.annulled))}</Remote>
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
  comunicacion_anulada: 'Anulación', ampliacion_registrada: 'Registro de la ampliación', ampliacion_corregida: 'Corrección de la ampliación',
  plazo_ampliado: 'Plazo ampliado', antecedente_retirado: 'Antecedente retirado por anulación',
  puntos_emparejados: 'Emparejamiento de puntos con el oficio reiterado',
  correccion_solicitada: 'Corrección solicitada', correccion_atendida: 'Solicitud de corrección atendida',
};
const FIELDS: Record<string, string> = {
  kind: 'Tipo de documento', number: 'Número', issued: 'Fecha', entity: 'Entidad', recipient_name: 'Nombre de quien recibe',
  recipient_role: 'Cargo', unit: 'Unidad orgánica', reference: 'Referencia', subject: 'Asunto', comment: 'Observaciones',
  letter_type: 'Tipo de oficio', reiterates: 'Oficios que reitera', related: 'Documentos relacionados', numeral: 'Numeral',
  description: 'Resumen', text: 'Texto', decision: 'Decisión', days: 'Días concedidos', requested_days: 'Días solicitados',
  effective: 'Rige desde', targets: 'Oficios ampliados',
};

function shown(field: string, raw: unknown) {
  if (raw === null || raw === undefined || raw === '' || (Array.isArray(raw) && !raw.length)) return '(vacío)';
  if (Array.isArray(raw)) return raw.join(', ');
  if (field === 'letter_type') return LETTER_TYPES[raw as LetterType] || String(raw);
  if (field === 'issued' || field === 'effective') return displayDate(String(raw));
  if (field === 'decision') return DECISIONS[raw as keyof typeof DECISIONS] || String(raw);
  return String(raw);
}

/** Historial: quién registró o corrigió qué, cuándo, por qué, y el valor anterior y el nuevo. */
function History({ entries, emitted }: { entries: HistoryEntry[]; emitted: boolean }) {
  return <section className="card"><header className="card-header"><div><h2>Historial</h2>
    <p>Registro y correcciones del {emitted ? 'oficio' : 'documento'}, con su motivo</p></div></header>
    <div className="card-content">{entries.length ? <ol className="history-list">{entries.map((entry) => <li key={entry.id}>
      <div className="history-head"><strong>{ACTIONS[entry.action] || entry.action}{entry.details.numeral && ` · numeral ${entry.details.numeral}`}</strong>
        <span className="muted">{displayDate(entry.created)} · {entry.actor}</span></div>
      {entry.action === 'plazo_ampliado' && <p>Por {entry.details.by} · {shown('decision', entry.details.decision)}
        {entry.details.days ? ` · ${entry.details.days} días hábiles` : ''}{entry.details.granted_due ? ` · nuevo vencimiento ${displayDate(entry.details.granted_due)}` : ''}</p>}
      {entry.action === 'ampliacion_registrada' && entry.details.targets && <p>Oficios ampliados: {entry.details.targets.join(', ')}
        {entry.details.days ? ` · ${entry.details.days} días hábiles` : ''}</p>}
      {entry.details.reason && <p>Motivo: {entry.details.reason}</p>}
      {entry.details.texto && <p className="pre-line">Qué corregir: {entry.details.texto}</p>}
      {entry.details.nota && <p className="pre-line">Lo hecho: {entry.details.nota}</p>}
      {Array.isArray(entry.details.changes) ? <ul>{entry.details.changes.map((change) => <li key={change.punto}>
        Punto {change.punto}: {change.antes ? <><s>{change.antes}</s> → </> : ''}<strong>{change.ahora || 'sin emparejar'}</strong></li>)}</ul>
        : entry.details.changes && <ul>{Object.entries(entry.details.changes).map(([field, change]) => <li key={field}>
        {FIELDS[field] || field}: <s>{shown(field, change.antes)}</s> → <strong>{shown(field, change.ahora)}</strong></li>)}</ul>}
    </li>)}</ol> : <p className="muted">Sin movimientos registrados.</p>}</div>
  </section>;
}

/** Solicitudes de corrección pendientes del documento: las ven todos; las atienden jefatura, supervisión o administración. */
function PendingCorrections({ api, base, letterId, version, corrector, resolve }: PageContext & {
  letterId: string; version: number; corrector: boolean; resolve: (entry: CorrectionRequest) => void;
}) {
  return <Remote<CorrectionRequest[]> key={version} api={api} path={`${base}/correction-requests?status=pendiente&letter_id=${letterId}`}>
    {(entries) => entries.length ? <section className="card correction-requests"><header className="card-header"><div>
      <h2>Correcciones solicitadas ({entries.length})</h2>
      <p>{corrector ? 'Revise cada pedido, corrija con «Corregir datos» (u otra opción de la ficha) y márquelo como atendido.'
        : 'Pendientes de revisión por el jefe de comisión o el supervisor.'}</p></div></header>
      <ul className="correction-list">{entries.map((entry) => <li key={entry.id}>
        <div><span className="muted"><strong>{entry.requester}</strong> · {displayDate(entry.created)}</span>
          <p className="pre-line">{entry.text}</p></div>
        {corrector && <button className="button secondary compact" onClick={() => resolve(entry)}><CheckCircle2 size={15} />Marcar como atendida</button>}
      </li>)}</ul>
    </section> : null}
  </Remote>;
}

/** El integrante describe el error: la solicitud queda pendiente para jefatura y supervisión. */
function AskCorrectionDialog({ api, base, sheet, close, onSaved }: PageContext & { sheet: LetterSheet; close: () => void; onSaved: () => void }) {
  return <Modal title={`Solicitar corrección de ${sheet.paper_code || letterTitle(sheet)}`} close={close}>
    <Form close={close} label="Enviar solicitud" onSave={async (form) => {
      await api(`${base}/correspondence/${sheet.id}/correction-requests`, json('POST', { text: value(form, 'text') }));
      onSaved();
    }}>
      <Message kind="info" value="Las correcciones las hace el jefe de comisión, el supervisor o la administración, para el control de lo registrado. Indique qué está mal y cuál es el dato correcto." />
      <Field label="¿Qué hay que corregir?"><textarea name="text" rows={5} required minLength={5} maxLength={4000}
        placeholder="Ej. No quedó vinculado como respuesta del Oficio N.° 123-2026-CG/… (C1.1.2). Responde a los puntos 1 al 4." /></Field>
    </Form>
  </Modal>;
}

/** Jefatura o supervisión cierran la solicitud con una nota de lo hecho. */
function ResolveCorrectionDialog({ api, base, entry, close, onSaved }: PageContext & {
  entry: CorrectionRequest; close: () => void; onSaved: () => void;
}) {
  return <Modal title="Marcar solicitud como atendida" close={close}>
    <Form close={close} label="Marcar como atendida" onSave={async (form) => {
      await api(`${base}/correction-requests/${entry.id}/resolve`, json('POST', { resolution: value(form, 'resolution') }));
      onSaved();
    }}>
      <p><strong>{entry.requester}</strong> pidió: <span className="pre-line">{entry.text}</span></p>
      <Field label="Lo hecho (opcional)"><textarea name="resolution" rows={3} maxLength={4000}
        placeholder="Ej. Se vinculó como respuesta del C1.1.2." /></Field>
    </Form>
  </Modal>;
}
