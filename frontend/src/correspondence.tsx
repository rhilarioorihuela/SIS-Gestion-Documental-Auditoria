import { ArrowLeft, Ban, CalendarPlus, Download, Eraser, FileUp, ListPlus, Plus, Search } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import type {
  Assessment, Client, DocumentDetail, DocumentRecord, DraftList, Evidence, IncomingDraft, IncomingDraftList, Item, Letter, LetterDraft, MatrixRow,
  Receipt, RequestRecord,
} from './api';
import { json } from './api';
import type { PageContext } from './pages';
import { UploadDialog, DownloadButton } from './repository';
import { OutgoingDialog, PendingDrafts } from './outgoing';
import { IncomingDialog } from './incoming';
import { AnnexDialog } from './annexes';
import { ItemDialog, RemoveItemDialog } from './items';
import { DocumentViewer, canPreview } from './viewer';
import type { ViewableFile } from './viewer';
import {
  Badge, Channel, Empty, Field, Form, Heading, LetterFields, Message, Modal, ReasonField, Remote, Table,
  displayDate, letterData, letterTitle, list, nullable, value, canCorrect, canWrite } from './ui';

type AnnulCheck = { blockers: string[]; relations: { confirmadas: number; propuestas: number; rechazadas: number } };

/**
 * Antes de anular un documento recibido: si sus archivos tienen relaciones con puntos, se avisa y se ofrece quitarlas
 * todas de una vez (con confirmación). Las confirmadas impiden anular; las propuestas o rechazadas se borran al anular.
 */
function AnnulRelations({ api, base, letter, corrector }: { api: Client; base: string; letter: Letter; corrector: boolean }) {
  const [check, setCheck] = useState<AnnulCheck>();
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api<AnnulCheck>(`${base}/correspondence/${letter.id}/annul-check`).then(setCheck)
    .catch((reason: Error) => setError(reason.message)), [api, base, letter.id]);
  useEffect(() => { load(); }, [load]);
  if (!check) return error ? <Message value={error} /> : null;
  const { confirmadas, propuestas } = check.relations;
  const total = confirmadas + propuestas + check.relations.rechazadas;
  const others = check.blockers.filter((reason) => !reason.includes('Quitar todas las relaciones'));  // ese lo explica el recuadro
  async function clearAll() {
    if (!confirm(`¿Está seguro de quitar todas las relaciones de ${letter.paper_code} con los puntos?\n\n`
      + `Se quitarán ${total} relación(es), de ellas ${confirmadas} confirmada(s). Los archivos no se borran; `
      + 'queda constancia en la bitácora. Esta acción no se puede deshacer.')) return;
    setBusy(true); setError('');
    try {
      const result = await api<{ removed: number }>(`${base}/correspondence/${letter.id}/annexes/relations/clear`, { method: 'POST' });
      setNotice(`Se quitaron ${result.removed} relación(es). Ya puede anular el documento.`); await load();
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="annul-check">
    {others.length > 0 && <Message value={`No se puede anular todavía: ${others.join('; ')}.`} />}
    {letter.direction === 'recibida' && confirmadas + propuestas > 0 && <div className="annul-relations">
      <p>Sus archivos tienen <strong>{confirmadas}</strong> relación(es) confirmada(s){propuestas ? <> y <strong>{propuestas}</strong> propuesta(s) de la IA</> : ''} con puntos del requerimiento.
        {confirmadas ? ' Para anular, primero quítelas.' : ' Las propuestas se borran al anular.'}
        {confirmadas > 0 && !corrector ? ' Quitar relaciones confirmadas es una corrección: solicítelo al jefe de comisión o al supervisor.' : ''}</p>
      {(corrector || !confirmadas) && <button type="button" className="button secondary compact danger-text" disabled={busy} onClick={clearAll}>
        <Eraser size={15} />{busy ? 'Quitando…' : 'Quitar todas las relaciones'}</button>}
    </div>}
    {notice && <Message kind="info" value={notice} />}
    {error && <Message value={error} />}
  </div>;
}

function Filter({ value, onChange, placeholder }: { value: string; onChange: (value: string) => void; placeholder: string }) {
  return <label className="search-input"><Search size={17} /><input aria-label={placeholder} placeholder={placeholder} value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}

function ReceiptFields() {
  return <><div className="form-grid"><Field label="Recepción efectiva"><input name="received" type="date" /></Field>
    <Field label="Canal de recepción"><Channel /></Field>
    <Field label="Tipo de entrega"><select name="completeness"><option value="parcial">Parcial</option><option value="completa">Completa declarada</option></select></Field>
    <Field label="Códigos SGD"><input name="sgd_codes" placeholder="Separados por comas" /></Field>
  </div></>;
}

function receiptData(form: FormData) {
  return { received: nullable(form, 'received'), channel: value(form, 'channel'), completeness: value(form, 'completeness'), sgd_codes: list(form, 'sgd_codes') };
}

export function CorrespondencePage(props: PageContext & { direction: 'emitida' | 'recibida' }) {
  const { api, base, direction, download } = props;
  const [query, setQuery] = useState('');
  const [part, setPart] = useState('');
  const [annulled, setAnnulled] = useState(false);
  const [receive, setReceive] = useState<Letter>();
  const [requestFrom, setRequestFrom] = useState<Letter>();
  const [annul, setAnnul] = useState<Letter>();
  const [error, setError] = useState('');
  const [attach, setAttach] = useState<{ letter: Letter; receipt?: Receipt }>();
  const [outgoing, setOutgoing] = useState<LetterDraft | 'new'>();
  const [received, setReceived] = useState<IncomingDraft | 'new'>();
  const [annexesOf, setAnnexesOf] = useState<{ id: string; receipt?: Receipt }>();
  const [draftsVersion, setDraftsVersion] = useState(0);
  const [notice, setNotice] = useState('');
  const [viewing, setViewing] = useState<ViewableFile>();
  const closeViewer = useCallback(() => setViewing(undefined), []);
  const closeOutgoing = useCallback(() => { setOutgoing(undefined); setReceived(undefined); setDraftsVersion((value) => value + 1); }, []);
  const dismiss = useCallback(() => { setReceive(undefined); setAttach(undefined); setRequestFrom(undefined); setAnnul(undefined); }, []);
  const incoming = direction === 'recibida';
  const readOnly = !canWrite(props.audit);
  return <Remote<Letter[]> api={api} path={`${base}/correspondence?direction=${direction}&order=codigo&annulled=${annulled}`}>{(data, refresh) => <>
    <Heading title={incoming ? 'Correspondencia recibida (C2)' : 'Correspondencia emitida (C1)'}
      subtitle={incoming ? 'Documentos de la entidad con su código C2.parte.n y sus anexos C2.parte.n.m.'
        : 'Oficios y documentos de la comisión con su código C1.parte.n y sus cargos o archivos C1.parte.n.m.'}
      actions={<><DownloadButton download={download} path={`${base}/exports/correspondencia`} filename="correspondencia.xlsx" label="Exportar XLSX" />
        {!readOnly && <button className="button primary" onClick={() => incoming ? setReceived('new') : setOutgoing('new')}><Plus size={17} />{incoming ? 'Registrar documento recibido' : 'Nuevo oficio emitido'}</button>}</>} />
    {error && <Message value={error} />}
    {notice && <Message kind="info" value={notice} />}
    {!incoming && !readOnly && <Remote<DraftList> api={api} path={`${base}/letter-drafts?v=${draftsVersion}`}>{(drafts) => <>
      <PendingDrafts drafts={drafts.items} open={setOutgoing} />
      {outgoing && <OutgoingDialog api={api} base={base} fetchFile={props.fetchFile} ai={drafts.ai} initial={outgoing === 'new' ? undefined : outgoing} close={closeOutgoing}
        onDone={(message) => { setNotice(message); closeOutgoing(); refresh(); }} />}
    </>}</Remote>}
    {incoming && !readOnly && <Remote<IncomingDraftList> api={api} path={`${base}/incoming-drafts?v=${draftsVersion}`}>{(drafts) => <>
      <PendingDrafts drafts={drafts.items} open={setReceived} hint="Se registran como documento recibido (C2) cuando el auditor revisa y acepta la propuesta." />
      {received && <IncomingDialog api={api} base={base} fetchFile={props.fetchFile} ai={drafts.ai} initial={received === 'new' ? undefined : received} close={closeOutgoing}
        onDone={(message) => { setNotice(message); closeOutgoing(); refresh(); }} />}
    </>}</Remote>}
    <section className="card"><div className="toolbar"><Filter value={query} onChange={setQuery} placeholder="Buscar por código, documento, asunto o SGD" />
      <select aria-label="Parte" value={part} onChange={(event) => setPart(event.target.value)}><option value="">Ambas partes</option>
        <option value="1">Parte 1 · Estudio Previo</option><option value="2">Parte 2 · Auditoría</option></select>
      <label className="check-field"><input type="checkbox" checked={annulled} onChange={(event) => setAnnulled(event.target.checked)} /> Ver anulados</label></div>
      <Table headings={['Código', 'Documento', 'Asunto', 'Emisión', ...(incoming ? ['Recepciones'] : []), 'Archivos', 'Acciones']}
        rows={data.filter((entry) => (!part || String(entry.part) === part)
          && JSON.stringify([entry.paper_code, entry.annulled_code, entry.number, entry.subject, entry.receipts]).toLowerCase().includes(query.toLowerCase()))
          .map((entry) => [
            entry.annulled ? <div className="stack-sm"><s>{entry.annulled_code}</s><Badge value="anulada" /><span className="muted">{entry.annulled_reason}</span></div>
              : <a className="table-title mono" href={`#/${direction}/${entry.id}`} title="Ver ficha">{entry.paper_code || '—'}</a>,
            <div className="stack-sm"><a className="table-title" href={`#/${direction}/${entry.id}`} title="Ver ficha">{letterTitle(entry)}</a>{entry.legacy_paper_code && entry.legacy_paper_code !== entry.paper_code
              && <span className="muted">Código original: {entry.legacy_paper_code}</span>}</div>,
            entry.subject, displayDate(entry.issued),
            ...(incoming ? [<div className="stack-sm">{entry.receipts?.length ? entry.receipts.map((receipt) => <span key={receipt.id}>
              {displayDate(receipt.received)} · {receipt.channel || 'Medio no informado'}{receipt.sgd_codes.length > 0 && ` · ${receipt.sgd_codes.join(', ')}`}
              {!readOnly && !entry.annulled && <button className="link-button small-link" onClick={() => setAnnexesOf({ id: entry.id, receipt })}>Agregar anexos a esta recepción</button>}
            </span>) : '—'}</div>] : []),
            <div className="stack-sm">{entry.files?.length ? (incoming && entry.files.length > 1 ? [entry.files.find((file) => file.main) || entry.files[0]] : entry.files).map((file) => <span key={file.id}>
              {canPreview(file.name)
                ? <button className="link-button file-link" title="Ver el documento" onClick={() => setViewing({ documentId: file.document_id, name: file.name, code: file.paper_code })}>
                  <span className="mono">{file.paper_code}</span> · {file.name}</button>
                : <a href={`#/repositorio/${file.document_id}`}><span className="mono">{file.paper_code}</span> · {file.name}</a>}
              {!readOnly && <button className="link-button small-link" onClick={async () => {
                if (!confirm(`¿Retirar ${file.paper_code}? Su código quedará libre para el siguiente archivo.`)) return;
                setError('');
                try { await api(`${base}/occurrences/${file.id}/annul`, { method: 'POST' }); refresh(); } catch (reason) { setError((reason as Error).message); }
              }}>Retirar</button>}</span>) : <span className="muted">Sin archivos</span>}
              {incoming && !entry.annulled && (entry.files?.length ?? 0) > 0 && <button className="button secondary compact annex-open" onClick={() => setAnnexesOf({ id: entry.id })}>
                Anexos y puntos ({entry.files!.filter((file) => !file.main).length})</button>}</div>,
            readOnly || entry.annulled ? '—' : <div className="actions">
              {!incoming && <button className="icon-button" aria-label="Registrar requerimiento de este oficio" title="Registrar requerimiento de este oficio" onClick={() => setRequestFrom(entry)}><ListPlus size={17} /></button>}
              <button className="icon-button" aria-label={incoming ? 'Agregar anexos' : 'Adjuntar cargo o archivo'} title={incoming ? 'Agregar anexos (archivos o carpetas)' : 'Adjuntar cargo o archivo'} onClick={() => incoming ? setAnnexesOf({ id: entry.id }) : setAttach({ letter: entry })}><FileUp size={17} /></button>
              {incoming && <button className="icon-button" aria-label="Agregar otra recepción" title="Agregar otra recepción" onClick={() => setReceive(entry)}><CalendarPlus size={17} /></button>}
              <button className="icon-button" aria-label="Anular registro" title="Anular registro (libera el código)" onClick={() => setAnnul(entry)}><Ban size={17} /></button>
            </div>,
          ])} />
    </section>
    {annul && <Modal title={`Anular ${annul.paper_code}`} close={dismiss}>
      <AnnulRelations api={api} base={base} letter={annul} corrector={canCorrect(props.audit)} />
      <Form close={dismiss} label="Anular registro" onSave={async (form) => {
      await api(`${base}/correspondence/${annul.id}/annul`, json('POST', { reason: value(form, 'reason') })); dismiss(); refresh();
    }}>
      <Message kind="info" value={`El registro se conserva como anulado (con su motivo, en «Ver anulados») y el código ${annul.paper_code} queda libre: lo tomará el siguiente documento ${incoming ? 'recibido' : 'emitido'} de la misma parte.`} />
      <p className="muted">{incoming ? 'Sus archivos dejan de aparecer en el repositorio, el buscador y el tablero.'
        : 'Su requerimiento, sus puntos y sus archivos dejan de aparecer en Requerimientos, la Matriz de seguimiento, el repositorio, el buscador y el tablero.'}{' '}
        Si otro documento lo reitera, amplía su plazo o le responde, primero debe anular ese documento. Las menciones como antecedente se quitan solas.</p>
      <ReasonField label="Motivo de la anulación" />
    </Form></Modal>}
    {requestFrom && <Modal title={`Registrar requerimiento · ${letterTitle(requestFrom)}`} close={dismiss}><Form close={dismiss} onSave={async (form) => {
      const result = await api<RequestRecord>(`${base}/correspondence/${requestFrom.id}/requests`, json('POST', {
        business_days: Number(value(form, 'business_days')), explicit_due: nullable(form, 'explicit_due'),
      }));
      location.hash = `/requerimientos/${result.id}`; dismiss();
    }}>
      <div className="form-grid"><Field label="Plazo en días hábiles"><input type="number" name="business_days" min={1} max={260} defaultValue={5} required /></Field>
        <Field label="Vencimiento expreso validado (opcional)"><input type="date" name="explicit_due" /></Field></div>
    </Form></Modal>}
    {receive && <Modal title="Registrar otro evento de recepción" close={dismiss}><Form close={dismiss} onSave={async (form) => {
      await api(`${base}/correspondence/${receive.id}/receipts`, json('POST', receiptData(form))); dismiss(); refresh();
    }}><ReceiptFields /></Form></Modal>}
    {attach && <UploadDialog {...props} close={dismiss} onUploaded={refresh} letter={attach.letter.id}
      receipt={attach.receipt?.id} defaultGroup={incoming ? '03_RESPUESTAS_ENTIDAD' : '02_REQUERIMIENTOS_INFORMACION'} />}
    {annexesOf && <AnnexDialog api={api} base={base} fetchFile={props.fetchFile} letterId={annexesOf.id} receipt={annexesOf.receipt} readOnly={readOnly} corrector={canCorrect(props.audit)} close={() => setAnnexesOf(undefined)} />}
    {viewing && <DocumentViewer fetchFile={props.fetchFile} base={base} file={viewing} close={closeViewer} />}
  </>}</Remote>;
}

export function RequestsPage(props: PageContext) {
  const { api, base, detail } = props;
  const [query, setQuery] = useState('');
  const closeCreate = useCallback(() => { location.hash = '/requerimientos'; }, []);
  if (detail && detail !== 'nuevo') return <Remote<RequestRecord> api={api} path={`${base}/requests/${detail}`}>
    {(record, refresh) => <RequestDetail {...props} record={record} refresh={refresh} />}
  </Remote>;
  return <><Heading title="Requerimientos de información" subtitle="Oficios de solicitud, numerales, cargos y plazos."
    actions={canWrite(props.audit) && <a className="button primary" href="#/requerimientos/nuevo"><Plus size={17} />Nuevo requerimiento</a>} />
    <Remote<RequestRecord[]> api={api} path={`${base}/requests`}>{(data) => <section className="card">
      <div className="toolbar"><Filter value={query} onChange={setQuery} placeholder="Buscar oficio o asunto" /></div>
      <Table headings={['Oficio', 'Asunto', 'Notificación', 'Vencimiento vigente', 'Estado del plazo']} rows={data
        .filter((entry) => `${entry.letter.number} ${entry.letter.subject}`.toLowerCase().includes(query.toLowerCase()))
        .map((entry) => [
          <a className="table-title" href={`#/requerimientos/${entry.id}`}>{letterTitle(entry.letter)}</a>, entry.letter.subject,
          displayDate(entry.notification?.effective), displayDate(entry.due), <Badge value={entry.deadline} />,
        ])} />
    </section>}</Remote>
    {detail === 'nuevo' && <Modal title="Nuevo requerimiento" close={closeCreate}><Form close={closeCreate} onSave={async (form) => {
      const result = await api<RequestRecord>(`${base}/requests`, json('POST', {
        letter: letterData(form), business_days: Number(value(form, 'business_days')), explicit_due: nullable(form, 'explicit_due'),
      }));
      location.hash = `/requerimientos/${result.id}`;
    }}>
      <LetterFields /><div className="form-grid"><Field label="Plazo en días hábiles"><input type="number" name="business_days" min={1} max={260} defaultValue={5} required /></Field>
        <Field label="Vencimiento expreso validado (opcional)"><input type="date" name="explicit_due" /></Field></div>
    </Form></Modal>}
  </>;
}

function RequestDetail(props: PageContext & { record: RequestRecord; refresh: () => void }) {
  const { api, base, record, refresh } = props;
  const readOnly = !canWrite(props.audit);
  const [mode, setMode] = useState<'item' | 'remove' | 'notification' | 'extension' | 'attach'>();
  const [edit, setEdit] = useState<Item>();
  const close = useCallback(() => { setMode(undefined); setEdit(undefined); }, []);
  const saved = () => { close(); refresh(); };
  return <>
    <a className="back-link" href="#/requerimientos"><ArrowLeft size={15} />Requerimientos</a>
    <Heading title={`${record.letter.paper_code ? `${record.letter.paper_code} · ` : ''}${letterTitle(record.letter)}`} subtitle={record.letter.subject} actions={<>
      <a className="button secondary" href={`#/${record.letter.direction}/${record.letter.id}`}>Ver ficha del oficio</a>
      {canWrite(props.audit) && <>
      <button className="button secondary" onClick={() => setMode('attach')}><FileUp size={17} />Adjuntar oficio o cargo</button>
      <button className="button primary" onClick={() => setMode('item')}><ListPlus size={18} />Agregar numeral</button></>}</>} />
    <div className="detail-grid">
      <section className="card detail-card"><h2>Cargo y plazo</h2><dl>
        <div><dt>Entidad notificada</dt><dd>{record.letter.entity || '—'}</dd></div>
        {(record.letter.recipient_name || record.letter.recipient_role) && <div><dt>Dirigido a</dt>
          <dd>{[record.letter.recipient_name, record.letter.recipient_role].filter(Boolean).join(' · ')}</dd></div>}
        <div><dt>Notificación efectiva</dt><dd>{displayDate(record.notification?.effective)}</dd></div>
        <div><dt>Referencia del cargo</dt><dd>{record.notification?.reference || '—'}</dd></div>
        <div><dt>Plazo original</dt><dd>{displayDate(record.original_due)} · {record.business_days} días hábiles</dd></div>
        <div><dt>Vencimiento vigente</dt><dd>{displayDate(record.due)} <Badge value={record.deadline} /></dd></div>
      </dl>{!readOnly && <div className="actions"><button className="button secondary compact" onClick={() => setMode('notification')}>{record.notification ? 'Editar cargo' : 'Registrar cargo'}</button>
        <button className="button secondary compact" onClick={() => setMode('extension')}>Registrar ampliación</button></div>}
      </section>
      <section className="card detail-card"><h2>Respuestas y ampliaciones</h2>
        {record.responses?.length ? <ul className="detail-list">{record.responses.map((letter) => <li key={letter.id}><a href={`#/recibida/${letter.id}`}>{letterTitle(letter)}</a><span>{letter.subject}</span>
          {letter.receipts?.map((receipt) => <span className="small-link" key={receipt.id}>{displayDate(receipt.received)} · {receipt.channel}
            {receipt.late && <strong className="danger-text"> · Fuera de plazo{receipt.late_days ? ` (${receipt.late_days} días hábiles)` : ''}</strong>}</span>)}</li>)}</ul>
          : <p className="muted">No se han vinculado respuestas.</p>}
        {record.extensions.map((extension) => <p key={extension.id} className="muted">Ampliación {extension.decision} · {extension.letter_id
          ? <a href={`#/emitida/${extension.letter_id}`}>{extension.reference}</a> : extension.reference}
          {extension.days ? ` · ${extension.days} días hábiles` : ''} · nuevo vencimiento {displayDate(extension.granted_due)}</p>)}
      </section>
    </div>
    <section className="card"><header className="card-header"><div><h2>Numerales solicitados</h2><p>Texto literal y componentes documentales</p></div><a className="button secondary compact" href="#/matriz">Abrir matriz</a></header>
      <Table headings={['Numeral', 'Texto solicitado', 'Componentes', 'Acción']} rows={(record.items || []).map((item) => [
        <strong>{item.parent_id ? '↳ ' : ''}{item.numeral}</strong>, item.text, item.requirements.join(' · ') || '—',
        readOnly ? '—' : <div className="actions"><button className="link-button" onClick={() => { setEdit(item); setMode('item'); }}>Corregir</button>
          <button className="link-button danger-text" onClick={() => { setEdit(item); setMode('remove'); }}>Quitar</button></div>,
      ])} />
    </section>
    {mode === 'attach' && <UploadDialog {...props} close={close} onUploaded={refresh} letter={record.letter.id} defaultGroup="02_REQUERIMIENTOS_INFORMACION" />}
    {mode === 'item' && <ItemDialog api={api} base={base} requestId={record.id} items={record.items || []} edit={edit} close={close} onSaved={saved} />}
    {mode === 'remove' && edit && <RemoveItemDialog api={api} base={base} item={edit} close={close} onSaved={saved} />}
    {mode === 'notification' && <Modal title="Registrar cargo de notificación" close={close}><Remote<DocumentRecord[]> api={api} path={`${base}/documents`}>{(documents) =>
      <Form close={close} onSave={async (form) => {
        await api(`${base}/requests/${record.id}/notification`, json('PUT', {
          effective: value(form, 'effective'), channel: value(form, 'channel'), reference: value(form, 'reference'), document_id: nullable(form, 'document_id'),
        }));
        saved();
      }}>
        <div className="form-grid"><Field label="Fecha efectiva"><input name="effective" type="date" required defaultValue={record.notification?.effective} /></Field>
          <Field label="Canal"><Channel initial={record.notification?.channel} /></Field></div>
        <Field label="Referencia del cargo"><input name="reference" maxLength={150} defaultValue={record.notification?.reference} /></Field>
        <Field label="Documento del cargo"><select name="document_id" defaultValue={record.notification?.document_id ?? ''}><option value="">Sin documento vinculado</option>
          {documents.filter((document) => document.occurrences?.some((entry) => entry.letter_id === record.letter.id) || document.id === record.notification?.document_id)
            .map((document) => <option key={document.id} value={document.id}>{document.name}</option>)}</select></Field>
      </Form>}</Remote></Modal>}
    {mode === 'extension' && <Modal title="Registrar ampliación" close={close}><Form close={close} onSave={async (form) => {
      await api(`${base}/requests/${record.id}/extensions`, json('POST', {
        reference: value(form, 'reference'), decision: value(form, 'decision'), effective: nullable(form, 'effective'), granted_due: nullable(form, 'granted_due'),
      })); saved();
    }}>
      <Field label="Referencia"><input name="reference" required maxLength={150} /></Field>
      <Field label="Decisión"><select name="decision"><option value="solicitada">Solicitada</option><option value="concedida">Concedida</option><option value="parcial">Concedida en parte</option><option value="denegada">Denegada</option></select></Field>
      <div className="form-grid"><Field label="Fecha de notificación de la concesión"><input name="effective" type="date" /></Field>
        <Field label="Vencimiento concedido"><input name="granted_due" type="date" /></Field></div>
    </Form></Modal>}
  </>;
}

export function MatrixPage(props: PageContext) {
  const { api, base, download } = props;
  const [query, setQuery] = useState('');
  const [state, setState] = useState('');
  const [active, setActive] = useState<MatrixRow>();
  const close = useCallback(() => setActive(undefined), []);
  return <><Heading title="Matriz de seguimiento" subtitle="Consulta la atención documental de cada numeral y verifica sus fuentes."
    actions={<DownloadButton download={download} path={`${base}/exports/matriz`} filename="matriz.xlsx" icon={Download} label="Exportar XLSX" />} />
    <Remote<MatrixRow[]> api={api} path={`${base}/matrix`}>{(data, refresh) => <>
      <section className="card"><div className="toolbar"><Filter value={query} onChange={setQuery} placeholder="Buscar oficio, numeral o texto" />
        <select aria-label="Filtrar por cobertura" value={state} onChange={(event) => setState(event.target.value)}><option value="">Toda la cobertura</option>
          <option value="completa">Completa</option><option value="parcial">Parcial</option><option value="pendiente">Pendiente</option>
          <option value="sin_evidencia">Sin evidencia</option><option value="no_evaluable">No evaluable</option></select></div>
        <Table headings={['Oficio / numeral', 'Texto solicitado', 'Plazo', 'Cobertura', 'Documentos', 'Acción']} rows={data.filter((entry) => {
          const coverage = entry.assessment?.coverage || 'pendiente';
          return (!state || state === coverage) && `${entry.request_code || ''} ${entry.letter_number} ${entry.numeral} ${entry.text}`.toLowerCase().includes(query.toLowerCase());
        }).map((entry) => [
          <div className="stack-sm"><a className="table-title" href={`#/requerimientos/${entry.request_id}`}>{entry.letter_number}</a>
            <span>{entry.request_code ? `${entry.request_code} · ` : ''}Numeral {entry.numeral}</span></div>,
          entry.text, <div className="stack-sm">{displayDate(entry.due)}<Badge value={entry.deadline} /></div>,
          <div className="stack-sm"><Badge value={entry.assessment?.coverage || 'pendiente'} />{entry.assessment?.stale && <Badge value="desactualizada" />}
            {entry.legacy_status && <Badge value={entry.legacy_status} />}</div>,
          [`${entry.evidence_count} confirmados`, entry.proposed_count ? `${entry.proposed_count} propuestos` : '',
            entry.imported_count ? `${entry.imported_count} importados sin verificar` : ''].filter(Boolean).join(' · '),
          <button className="link-button" onClick={() => setActive(entry)}>{!canWrite(props.audit) ? 'Ver' : 'Revisar'}</button>,
        ])} />
      </section>
      {active && <EvidenceDialog {...props} active={active} close={close} onChange={refresh} />}
    </>}</Remote>
  </>;
}

function EvidenceDialog({ api, base, audit, active, close, onChange }: PageContext & { active: MatrixRow; close: () => void; onChange: () => void }) {
  const readOnly = !canWrite(audit);
  const [selected, setSelected] = useState('');
  const [edit, setEdit] = useState<Evidence>();
  const itemPath = `${base}/request-items/${active.id}`;
  return <Modal title={`Numeral ${active.numeral} · ${active.letter_number}`} close={close}>
    <div className="modal-body"><p>{active.text}</p>{active.requirements.length > 0 && <ul>{active.requirements.map((requirement) => <li key={requirement}>{requirement}</li>)}</ul>}</div>
    <Remote<Evidence[]> api={api} path={`${itemPath}/evidence`}>{(records, refresh) => <>
      <div className="modal-section"><h3>Evidencia vinculada</h3>
        {!records.length && <Empty title="Sin documentos vinculados" />}
        {records.map((relation) => <div className="evidence-row" key={relation.id}><div>
          <a className="table-title" href={`#/repositorio/${relation.document_id}`}>{relation.document_name}</a>
          {relation.chunk && <p>{relation.chunk.anchor} · {relation.chunk.text.slice(0, 180)}</p>}
          {relation.justification && <p>{relation.justification}</p>}
          {relation.legacy_code && <p className="muted">{relation.legacy_code} · {relation.relation_type || 'Sin tipo'} · confianza {relation.confidence || '—'} · {relation.legacy_state}</p>}
        </div><Badge value={relation.state} />
          {!readOnly && (relation.state !== 'confirmada' || canCorrect(audit)) && <button className="link-button" onClick={() => setEdit(relation)}>Cambiar</button>}
        </div>)}
      </div>
      {edit && <Form onSave={async (form) => {
        await api(`${base}/evidence/${edit.id}`, json('PUT', { state: value(form, 'state'), justification: value(form, 'justification') }));
        setEdit(undefined); refresh(); onChange();
      }}><Field label={`Estado de ${edit.document_name}`}><EvidenceState initial={edit.state} /></Field>
        <Field label="Justificación"><textarea name="justification" defaultValue={edit.justification} rows={2} /></Field></Form>}
      {!readOnly && <Remote<DocumentRecord[]> api={api} path={`${base}/documents`}>{(documents) => <Form label="Vincular documento" onSave={async (form) => {
        await api(`${itemPath}/evidence`, json('POST', {
          document_id: value(form, 'document_id'), chunk_id: nullable(form, 'chunk_id'),
          justification: value(form, 'justification'), state: value(form, 'state'),
        })); refresh(); onChange();
      }}>
        <Field label="Documento del repositorio"><select name="document_id" required value={selected} onChange={(event) => setSelected(event.target.value)}><option value="">Seleccione…</option>
          {documents.map((document) => <option key={document.id} value={document.id}>{document.code ? `${document.code} · ` : ''}{document.name}</option>)}</select></Field>
        {selected && <Remote<DocumentDetail> api={api} path={`${base}/documents/${selected}`}>{(document) => <Field label="Ancla de evidencia">
          <select name="chunk_id" key={selected}><option value="">Documento completo</option>{document.fragments.map((chunk) => <option value={chunk.id} key={chunk.id}>{chunk.anchor} · {chunk.text.slice(0, 65)}</option>)}</select>
        </Field>}</Remote>}
        <div className="form-grid"><Field label="Estado de relación"><EvidenceState /></Field>
          <Field label="Justificación"><input name="justification" maxLength={3000} /></Field></div>
      </Form>}</Remote>}
    </>}</Remote>
    <Remote<Assessment[]> api={api} path={`${itemPath}/assessments`}>{(history, refresh) => <>
      <div className="modal-section"><h3>Evaluaciones de cobertura</h3>
        {history.map((entry) => <p key={entry.id}>Versión {entry.number} · <Badge value={entry.coverage} /> {entry.stale && <Badge value="desactualizada" />} {entry.missing}</p>)}
      </div>
      {!readOnly && <Form label="Guardar evaluación manual" onSave={async (form) => {
        await api(`${itemPath}/assessments`, json('POST', {
          coverage: value(form, 'coverage'), missing: value(form, 'missing'), limitations: value(form, 'limitations'),
        })); refresh(); onChange();
      }}>
        <Field label="Cobertura documental"><select name="coverage">
          <option value="sin_evidencia">Sin evidencia identificada</option><option value="parcial">Parcial</option><option value="completa">Completa</option>
          <option value="no_evaluable">No evaluable</option><option value="no_aplicable_propuesta">No aplicable · propuesta</option>
        </select></Field>
        <Field label="Faltantes o limitaciones"><textarea name="missing" rows={2} /></Field>
      </Form>}
    </>}</Remote>
  </Modal>;
}

function EvidenceState({ initial = 'propuesta' }: { initial?: string }) {
  return <select name="state" defaultValue={initial}><option value="propuesta">Propuesta</option>
    <option value="confirmada">Confirmada</option><option value="rechazada">Rechazada</option></select>;
}
