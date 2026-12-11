import { ArrowLeft, Download, Eye, FileText, FileUp, RefreshCw, Search } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useCallback, useState } from 'react';
import type { DocumentDetail, DocumentRecord, Downloader, Job, SearchResult, Settings } from './api';
import { json } from './api';
import type { PageContext } from './pages';
import { Badge, Empty, Field, Form, Heading, Message, Modal, Remote, Table, displayDate, canWrite } from './ui';
import { DocumentViewer, canPreview } from './viewer';

export function DownloadButton({ download, path, filename, label, icon: Icon = Download }: {
  download: Downloader; path: string; filename: string; label: string; icon?: LucideIcon;
}) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  return <div className="download-control"><button className="button secondary" disabled={busy} onClick={async () => {
    setBusy(true); setError('');
    try { await download(path, filename); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }}><Icon size={17} />{busy ? 'Descargando…' : label}</button>
    {error && <Message value={error} />}</div>;
}

export function UploadDialog({ api, base, close, onUploaded, letter, receipt, defaultGroup }: PageContext & {
  close: () => void; onUploaded: () => void; letter?: string; receipt?: string; defaultGroup?: string;
}) {
  const [notice, setNotice] = useState('');
  return <Modal title="Cargar documento o paquete" close={close}>
    {notice ? <div className="modal-body"><Message kind="info" value={notice} /><p><a href="#/procesamientos" onClick={close}>Ver procesamientos</a></p></div>
      : <Remote<Settings> api={api} path={`${base}/settings`}>{(settings) => <Form label="Cargar y procesar" close={close}
        onSave={async (data) => {
          if (letter) data.set('letter_id', letter);
          if (receipt) data.set('receipt_id', receipt);
          const result = await api<{ job: Job }>(`${base}/documents`, { method: 'POST', body: data });
          onUploaded();
          setNotice(result.job.queue_error || 'Archivo preservado. El procesamiento se registró en la cola.');
        }}>
        <Field label="Archivo"><input name="file" type="file" required /></Field>
        <Field label="Grupo documental"><select name="group" defaultValue={defaultGroup || '00_ENTRADA'}>
          {settings.groups.map((group) => <option key={group}>{group}</option>)}</select></Field>
        {letter && !receipt && <><label className="check-field"><input type="checkbox" name="main" value="true" />
          Es el documento principal (el oficio o la carta misma)</label>
          <p className="muted">El principal lleva el mismo código de la comunicación (C1.1.1); los cargos y anexos se numeran C1.1.1.1, C1.1.1.2…</p></>}
        <p className="muted">Extracción disponible para PDF, Word, Excel y texto. Los ZIP se inventarían y procesan como paquetes.</p>
      </Form>}</Remote>}
  </Modal>;
}

export function RepositoryPage(props: PageContext) {
  const { api, base, detail, download, fetchFile } = props;
  const [upload, setUpload] = useState(false);
  const [viewing, setViewing] = useState(false);
  const closeViewer = useCallback(() => setViewing(false), []);
  const [filter, setFilter] = useState('');
  const [group, setGroup] = useState('');
  const close = useCallback(() => setUpload(false), []);
  if (detail) return <Remote<DocumentDetail> api={api} path={`${base}/documents/${detail}`}>{(document, refresh) => <>
    <a className="back-link" href="#/repositorio"><ArrowLeft size={15} />Repositorio documental</a>
    <Heading title={document.name} subtitle={document.group}
      actions={<>{document.status !== 'historico' && canPreview(document.name)
        && <button className="button secondary" onClick={() => setViewing(true)}><Eye size={17} />Ver documento</button>}
        <DownloadButton download={download} path={`${base}/documents/${document.id}/source`} filename={document.name} label="Descargar original" /></>} />
    {viewing && <DocumentViewer fetchFile={fetchFile} base={base} file={{ documentId: document.id, name: document.name, code: document.code }} close={closeViewer} />}
    {document.origin === 'historico' && document.status === 'historico' && <Message kind="info"
      value="Registro importado del índice histórico. El original no se ha cargado: al cargar un archivo con el mismo SHA-256 se concilia automáticamente." />}
    <section className="card detail-card document-meta"><h2>Identidad y procedencia</h2><dl>
      <div><dt>Estado de procesamiento</dt><dd><Badge value={document.status} /></dd></div>
      <div><dt>Código documental</dt><dd>{document.code || '—'}</dd></div>
      {document.kind && <div><dt>Tipo documental</dt><dd>{document.kind}</dd></div>}
      {document.doc_number && <div><dt>Número</dt><dd>{document.doc_number}</dd></div>}
      {document.issuer && <div><dt>Emisor</dt><dd>{document.issuer}</dd></div>}
      {document.description && <div><dt>Descripción</dt><dd>{document.description}</dd></div>}
      <div><dt>Tamaño</dt><dd>{new Intl.NumberFormat('es-PE').format(document.size)} bytes</dd></div>
      <div><dt>SHA-256</dt><dd className="mono">{document.sha256 || 'No disponible: no se puede afirmar duplicidad exacta'}</dd></div>
    </dl><button className="button secondary compact" onClick={refresh}><RefreshCw size={15} />Actualizar</button></section>
    <section className="card detail-card"><h2>Ocurrencias registradas</h2>
      {document.occurrences?.length ? <ul className="detail-list">{document.occurrences.map((entry) => <li key={entry.id}>
        {entry.legacy_code && <strong>{entry.legacy_code} · </strong>}{entry.path} {entry.receipt_id && <a href="#/recibida">· Recepción vinculada</a>}
      </li>)}</ul> : <p className="muted">Sin ocurrencias registradas.</p>}
    </section>
    <section className="card"><header className="card-header"><div><h2>Fragmentos indexados</h2><p>Anclas y texto de la fuente</p></div></header>
      <Table headings={['Ubicación', 'Método', 'Texto', 'Fuente']} rows={document.fragments.map((fragment) => [
        <strong>{fragment.anchor}</strong>, fragment.method === 'ocr' ? 'OCR · por revisar' : 'Digital', fragment.text,
        <DownloadButton download={download} filename={document.name} label="Original" path={`${base}/documents/${document.id}/source?version_id=${fragment.version_id}`} />,
      ])} />
    </section>
  </>}</Remote>;
  return <><Heading title="Repositorio documental" subtitle="Inventario, originales preservados y ocurrencias de recepción."
    actions={<><DownloadButton download={download} path={`${base}/exports/inventario`} filename="inventario.xlsx" label="Exportar XLSX" />
      <DownloadButton download={download} path={`${base}/exports/indice`} filename="indice_documental.xlsx" label="Índice documental" />
      <DownloadButton download={download} path={`${base}/exports/expediente`} filename="expediente.zip" label="Expediente para IA (ZIP)" />
      {canWrite(props.audit) && <button className="button primary" onClick={() => setUpload(true)}><FileUp size={17} />Cargar documentos</button>}</>} />
    <Remote<DocumentRecord[]> api={api} path={`${base}/documents`}>{(items, refresh) => <>
      <section className="card"><div className="toolbar"><label className="search-input"><Search size={17} />
        <input placeholder="Nombre, código o huella" aria-label="Buscar documentos" value={filter} onChange={(event) => setFilter(event.target.value)} /></label>
        <select aria-label="Grupo documental" value={group} onChange={(event) => setGroup(event.target.value)}><option value="">Todos los grupos</option>
          {[...new Set(items.map((item) => item.group))].sort().map((entry) => <option key={entry}>{entry}</option>)}</select>
        <button className="icon-button" title="Actualizar inventario" aria-label="Actualizar inventario" onClick={refresh}><RefreshCw size={17} /></button>
      </div>
      <Table headings={['Documento', 'Grupo', 'Registro', 'Ocurrencias', 'Procesamiento']} rows={items.filter((entry) =>
        (!group || group === entry.group) && `${entry.name} ${entry.code || ''} ${entry.sha256 || ''} ${entry.description || ''}`.toLowerCase().includes(filter.toLowerCase()),
      ).map((document) => [
        <a className="table-title file-title" href={`#/repositorio/${document.id}`}><FileText size={17} />{document.code ? `${document.code} · ` : ''}{document.name}</a>, document.group,
        displayDate(document.created), document.occurrences?.length || 0, <Badge value={document.status} />,
      ])} /></section>
      {upload && <UploadDialog {...props} close={close} onUploaded={refresh} />}
    </>}</Remote>
  </>;
}

export function SearchPage({ api, base, download }: PageContext) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchResult[]>();
  const [submitted, setSubmitted] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  return <><Heading title="Buscador inteligente" subtitle="Consulta evidencia mediante texto, números de oficio, CUI, códigos SGD o metadatos." />
    <section className="card search-card"><div className="actions"><span className="badge badge-teal"><span /> Búsqueda textual</span></div>
      <form className="search-form" onSubmit={async (event) => {
        event.preventDefault(); setBusy(true); setError('');
        try {
          const response = await api<{ results: SearchResult[] }>(`${base}/search`, json('POST', { query, mode: 'textual' }));
          setResults(response.results); setSubmitted(query);
        } catch (reason) { setError((reason as Error).message); }
        finally { setBusy(false); }
      }}>
        <label className="search-input"><Search size={20} /><input required maxLength={250} aria-label="Consulta de evidencia" placeholder="Ej. CUI 2456789 o ejecución presupuestal"
          value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <button className="button primary" type="submit" disabled={busy || !query.trim()}>{busy ? 'Buscando…' : 'Buscar evidencia'}</button>
      </form>
      <p className="muted">La búsqueda semántica y las respuestas generadas por IA requieren configuración adicional.</p>
    </section>
    {error && <Message value={error} />}
    {results && <section className="results" aria-live="polite"><h2>{results.length} resultados para «{submitted}»</h2>
      {!results.length && <section className="card"><Empty title="Sin coincidencias" text="Prueba otro término o número de referencia." /></section>}
      {results.map(({ document, fragment }, index) => <article className="card search-result" key={fragment?.id || `${document.id}-${index}`}>
        <div className="result-title"><FileText size={21} /><div><a className="table-title" href={`#/repositorio/${document.id}`}>{document.name}</a>
          <p>{[document.code, document.group, fragment?.anchor].filter(Boolean).join(' · ')}</p></div>
          <DownloadButton download={download} filename={document.name} label="Original"
            path={`${base}/documents/${document.id}/source${fragment ? `?version_id=${fragment.version_id}` : ''}`} /></div>
        {fragment ? <blockquote>{fragment.text}</blockquote> : <p className="muted">Coincidencia de metadatos.</p>}
      </article>)}
    </section>}
  </>;
}

export function JobsPage({ api, base, audit }: PageContext) {
  const [error, setError] = useState('');
  return <><Heading title="Procesamientos" subtitle="Cola documental, intentos e incidencias de extracción." />
    {error && <Message value={error} />}
    <Remote<Job[]> api={api} path={`${base}/jobs`}>{(jobs, refresh) => <section className="card">
      <header className="card-header"><div><h2>Trabajos de esta auditoría</h2><p>{jobs.length} registrados</p></div>
        <button className="button secondary compact" onClick={refresh}><RefreshCw size={15} />Actualizar</button></header>
      <Table headings={['Documento', 'Estado', 'Avance', 'Intentos', 'Incidencias', 'Acción']} rows={jobs.map((job) => [
        <strong>{job.document_name}</strong>, <Badge value={job.status} />, `${job.progress}%`, job.attempts,
        job.errors.length ? <details><summary>{job.errors.length} incidencias</summary><ul>{job.errors.map((error, index) => <li key={index}>{error}</li>)}</ul></details> : '—',
        canWrite(audit) && ['error', 'parcial', 'pendiente'].includes(job.status) ? <button className="link-button" onClick={async () => {
          setError('');
          try {
            const result = await api<Job>(`${base}/jobs/${job.id}/retry`, { method: 'POST' });
            if (result.queue_error) setError(result.queue_error);
            refresh();
          } catch (reason) { setError((reason as Error).message); }
        }}>Reintentar</button> : '—',
      ])} />
    </section>}</Remote>
  </>;
}
