import { ArrowLeft, Bot, ClipboardCopy, FileSpreadsheet, MessageCircleQuestion, PencilLine, Plus, RefreshCw, Search, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { AuditQuestion, QuestionBrief, QuestionDocument, QuestionIndex } from './api';
import { json } from './api';
import type { PageContext } from './pages';
import { DownloadButton } from './repository';
import { Field, Form, Heading, Message, Modal, Remote, Table, canCorrect, canWrite, displayDate, value } from './ui';

const usd = (amount: number | null | undefined) => amount == null ? '—' : `US$ ${amount.toLocaleString('es-PE', { minimumFractionDigits: 2, maximumFractionDigits: amount < 0.1 ? 3 : 2 })}`;
const number = new Intl.NumberFormat('es-PE');
const GROUPS: { key: QuestionDocument['group']; title: string; text: string }[] = [
  { key: 'B', title: 'B. Documentos que atienden esos puntos', text: 'La entidad los envió en respuesta a los puntos relacionados.' },
  { key: 'C', title: 'C. Otros documentos que pueden servir', text: 'No atienden esos puntos, pero su descripción o su nombre se relaciona con la pregunta.' },
  { key: 'M', title: 'Agregados por el auditor', text: 'Documentos que usted sumó a la lista.' },
];

function QuestionFields({ question }: { question?: { text: string; hints: string } }) {
  return <>
    <Field label="Pregunta de auditoría"><textarea name="text" rows={4} required minLength={10} maxLength={4000} defaultValue={question?.text}
      placeholder="Por ejemplo: ¿En qué medida la entidad cumplió las medidas de control programadas en su plan de acción anual?" /></Field>
    <Field label="Indicaciones para la búsqueda (opcional)"><textarea name="hints" rows={3} maxLength={4000} defaultValue={question?.hints}
      placeholder="Periodo, dependencia, criterio o documento que interesa" /></Field>
  </>;
}

function IndexSummary({ index, download, base }: { index: QuestionIndex } & Pick<PageContext, 'download' | 'base'>) {
  const { estimate } = index;
  return <section className="card question-index">
    <p>Claude Opus lee el índice, no los archivos: <strong>{number.format(index.points)} puntos</strong> y <strong>{number.format(index.documents)} documentos</strong> (unos {number.format(estimate.tokens)} tokens, versión <span className="mono">{index.version}</span>).</p>
    <p>Costo estimado: <strong>{usd(estimate.first_usd)}</strong> la primera pregunta y <strong>{usd(estimate.next_usd)}</strong> cada una que analice antes de 5 minutos, porque el índice queda en la memoria temporal de Claude.</p>
    {index.without_description > 0 && <p className="warning-text">{number.format(index.without_description)} documentos no tienen descripción y solo se conocen por su nombre. Complételos antes en «Anexos y puntos» → «Completar datos del índice».</p>}
    <DownloadButton download={download} path={`${base}/exports/indice`} filename={`indice_documental_${index.version}.xlsx`} label="Índice en Excel" icon={FileSpreadsheet} />
  </section>;
}

export function QuestionsPage(props: PageContext) {
  return props.detail ? <QuestionDetail {...props} /> : <QuestionList {...props} />;
}

function QuestionList({ api, base, download, audit }: PageContext) {
  const [creating, setCreating] = useState(false);
  return <>
    <Heading title="Preguntas de auditoría" subtitle="Escriba la pregunta: Claude elige en el índice qué puntos y documentos sirven, usted ajusta la lista y ChatGPT lee solo esos documentos."
      actions={canWrite(audit) && <button className="button primary" onClick={() => setCreating(true)}><Plus size={16} />Nueva pregunta</button>} />
    <Remote<{ items: QuestionBrief[]; index: QuestionIndex }> api={api} path={`${base}/questions`}>{(data) => <>
      <IndexSummary index={data.index} download={download} base={base} />
      <section className="card"><Table headings={['N.°', 'Pregunta', 'Estado', 'Costo real', 'Registrada']} pageSize={15} empty="Aún no hay preguntas registradas."
        rows={data.items.map((item) => [<span className="mono">{item.code}</span>, <a className="table-title" href={`#/preguntas/${item.id}`}>{item.text}</a>,
          item.analyzed ? <span className="badge badge-green"><span />{item.selected} documento(s) por leer</span> : <span className="badge badge-slate"><span />Sin analizar</span>,
          usd(item.cost_usd), <>{displayDate(item.created)}<span className="muted block">{item.author}</span></>])} /></section>
      {creating && <Modal title="Nueva pregunta de auditoría" close={() => setCreating(false)}>
        <Form label="Guardar pregunta" close={() => setCreating(false)} onSave={async (form) => {
          const created = await api<AuditQuestion>(`${base}/questions`, json('POST', { text: value(form, 'text'), hints: value(form, 'hints') }));
          location.hash = `#/preguntas/${created.id}`;
        }}><QuestionFields /></Form></Modal>}
    </>}</Remote>
  </>;
}

function QuestionDetail(props: PageContext) {
  return <Remote<AuditQuestion> api={props.api} path={`${props.base}/questions/${props.detail}`}>
    {(data) => <QuestionView {...props} initial={data} />}</Remote>;
}

function DocumentRow({ entry, busy, editable, toggle }: { entry: QuestionDocument; busy: boolean; editable: boolean; toggle: () => void }) {
  return <li className={entry.selected ? 'is-selected' : ''}><label>
    <input type="checkbox" checked={Boolean(entry.selected) && entry.available} disabled={busy || !editable || !entry.available} onChange={toggle} />
    <span><strong><span className="mono">{entry.code}</span> {entry.name || '(archivo retirado)'}</strong>
      {entry.priority === 'imprescindible' && <span className="badge badge-teal"><span />Imprescindible</span>}
      {entry.available && !entry.description && <span className="badge badge-amber"><span />Sin descripción</span>}
      {entry.reason && <span className="block">{entry.reason}</span>}
      <span className="muted block">{[entry.kind, displayDateOrNull(entry.date), entry.period && `periodo ${entry.period}`,
        entry.attends?.length ? `atiende ${entry.attends.map((link) => `${link.point}${link.confirmed ? '' : ' (por confirmar)'}`).join(', ')}` : 'sin punto relacionado'].filter(Boolean).join(' · ')}</span>
      {entry.description && <span className="muted block">{entry.description}</span>}</span>
  </label></li>;
}
const displayDateOrNull = (date?: string | null) => date ? displayDate(date) : null;

function QuestionView({ api, base, download, audit, initial }: PageContext & { initial: AuditQuestion }) {
  const [data, setData] = useState(initial);
  const [busy, setBusy] = useState<'' | 'analyze' | 'select'>('');
  const [error, setError] = useState('');
  const [dialog, setDialog] = useState<'' | 'edit' | 'add' | 'again' | 'remove'>('');
  const [copied, setCopied] = useState(false);
  const editable = canWrite(audit);
  const { analysis, index } = data;
  const path = `${base}/questions/${data.id}`;
  const selected = analysis?.documents.filter((entry) => entry.selected && entry.available) || [];

  async function analyze() {
    setDialog(''); setBusy('analyze'); setError(''); setCopied(false);
    try { setData(await api<AuditQuestion>(`${path}/analyze`, json('POST', {}))); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(''); }
  }
  async function select(documents: string[]) {
    setBusy('select'); setError(''); setCopied(false);
    try { setData(await api<AuditQuestion>(`${path}/selection`, json('PUT', { documents }))); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(''); }
  }
  const toggle = (entry: QuestionDocument) => select(entry.selected ? selected.filter((other) => other.document_id !== entry.document_id).map((other) => other.document_id)
    : [...selected.map((other) => other.document_id), entry.document_id]);
  async function copy() {
    try { await navigator.clipboard.writeText(data.prompt || ''); setCopied(true); }
    catch { setError('El navegador no permitió copiar. Seleccione el texto de la indicación y cópielo con Ctrl+C.'); }
  }

  return <>
    <a className="back-link" href="#/preguntas"><ArrowLeft size={15} />Volver a las preguntas</a>
    <Heading title={`Pregunta ${data.code}`} subtitle={`Registrada por ${data.author || '—'} el ${displayDate(data.created)}`}
      actions={editable && <><button className="button secondary" disabled={Boolean(busy)} onClick={() => setDialog('edit')}><PencilLine size={15} />Modificar</button>
        <button className="button secondary" disabled={Boolean(busy)} onClick={() => setDialog('remove')}><Trash2 size={15} />Retirar</button></>} />
    {error && <Message value={error} />}
    <section className="card question-text"><p><MessageCircleQuestion size={18} /><strong>{data.text}</strong></p>{data.hints && <p className="muted">Indicaciones: {data.hints}</p>}</section>

    {!analysis && <IndexSummary index={index} download={download} base={base} />}
    {data.stale && <Message kind="info" value={`El índice cambió desde el análisis${data.new_documents?.length ? `: hay ${data.new_documents.length} documento(s) nuevo(s) (${data.new_documents.slice(0, 8).join(', ')}${data.new_documents.length > 8 ? '…' : ''})` : ''}. Si el cambio puede importar, vuelva a analizar la pregunta.`} />}
    {!index.ai && <Message kind="info" value="La lectura con IA no está configurada en el servidor." />}

    {editable && <div className="question-run">
      <button className={`button ${analysis ? 'secondary' : 'primary'}`} disabled={Boolean(busy) || !index.ai || !index.documents} onClick={() => analysis ? setDialog('again') : analyze()}>
        {analysis ? <RefreshCw size={16} /> : <Bot size={16} />}{busy === 'analyze' ? 'Analizando el índice…' : analysis ? 'Volver a analizar' : 'Analizar con Claude Opus'}</button>
      <span className="muted" aria-live="polite">{busy === 'analyze' ? 'Puede tardar uno o dos minutos. No cierre esta página.' : `Costo estimado: ${usd(index.estimate.cost_usd)}${index.estimate.warm ? ' (el índice está en memoria)' : ''}`}</span>
    </div>}

    {analysis && <>
      <section className="card question-cost"><p>Costo real del último análisis: <strong>{usd(data.usage.cost_usd)}</strong>
        {(data.usage.runs || 0) > 1 && <> · total de esta pregunta: <strong>{usd(data.usage.total_usd)}</strong> en {data.usage.runs} análisis</>}</p>
        <p className="muted">{number.format(data.usage.input_tokens || 0)} tokens de entrada{data.usage.cache_read_tokens ? ` (${number.format(data.usage.cache_read_tokens)} desde la memoria temporal)` : ''} y {number.format(data.usage.output_tokens || 0)} de salida.</p></section>

      <section className="card question-section"><h2>Qué hay que sustentar</h2><p>{analysis.interpretation}</p>
        <h2>A. Puntos que se relacionan</h2>
        {analysis.points.length ? <ul className="question-points">{analysis.points.map((point) => <li key={point.id}><strong><span className="mono">{point.id}</span> {point.summary}</strong>
          <span className="block">{point.reason}</span>{point.text && <details><summary>Ver lo solicitado</summary><p>{point.text}</p></details>}</li>)}</ul>
          : <p className="muted">Ningún punto de los oficios trata esta pregunta.</p>}
        {analysis.gaps.length > 0 && <><h2>Lo que aún no tiene sustento</h2><ul className="question-points">{analysis.gaps.map((gap, position) => <li key={position}><strong>{gap.aspect}</strong>
          {gap.ask && <span className="block">Convendría pedir: {gap.ask}</span>}</li>)}</ul></>}
      </section>

      <section className="card question-section"><header className="question-head"><div><h2>Documentos que leerá ChatGPT: {selected.length}</h2>
        <p className="muted">Marque o desmarque. Los que solo se conocen por su nombre llegan sin marcar.</p></div>
        {editable && <button className="button secondary compact" disabled={Boolean(busy)} onClick={() => setDialog('add')}><Plus size={15} />Agregar documento</button>}</header>
        {GROUPS.map((group) => {
          const entries = analysis.documents.filter((entry) => entry.group === group.key);
          if (!entries.length) return null;
          return <div key={group.key}><h3>{group.title}</h3><p className="muted">{group.text}</p>
            <ul className="question-documents">{entries.map((entry) => <DocumentRow key={entry.document_id} entry={entry} busy={Boolean(busy)} editable={editable} toggle={() => toggle(entry)} />)}</ul></div>;
        })}
        {!analysis.documents.length && <p className="muted">Claude no encontró documentos para esta pregunta. Puede agregarlos usted.</p>}
      </section>

      <section className="card question-section"><header className="question-head"><div><h2>Indicación para ChatGPT</h2>
        <p className="muted">Péguela en un chat nuevo con el conector «SADE evaluación» activo. Lleva solo la pregunta, los puntos y los documentos marcados.</p></div>
        {data.prompt && <button className="button primary compact" disabled={Boolean(busy)} onClick={copy}><ClipboardCopy size={15} />{copied ? 'Copiada' : 'Copiar indicación'}</button>}</header>
        {data.prompt ? <textarea className="question-prompt" readOnly rows={16} value={data.prompt} aria-label="Indicación para ChatGPT" />
          : <p className="muted">Marque al menos un documento para generar la indicación.</p>}
      </section>
    </>}

    {dialog === 'edit' && <Modal title={`Modificar la pregunta ${data.code}`} close={() => setDialog('')}><Form close={() => setDialog('')} onSave={async (form) => {
      setData(await api<AuditQuestion>(path, json('PUT', { text: value(form, 'text'), hints: value(form, 'hints') }))); setDialog(''); setCopied(false);
    }}><QuestionFields question={data} />{analysis && <p className="muted">La lista de documentos no cambia hasta que vuelva a analizar.</p>}</Form></Modal>}
    {dialog === 'again' && <Modal title="Volver a analizar" close={() => setDialog('')}><div className="editor"><p>La nueva propuesta reemplaza la lista actual, incluidos los documentos que marcó o agregó. Costo estimado: <strong>{usd(index.estimate.cost_usd)}</strong>.</p>
      <div className="form-actions"><button className="button secondary" onClick={() => setDialog('')}>Cancelar</button><button className="button primary" onClick={analyze}>Volver a analizar</button></div></div></Modal>}
    {dialog === 'remove' && <Modal title={`Retirar la pregunta ${data.code}`} close={() => setDialog('')}><Form label="Retirar" close={() => setDialog('')} onSave={async () => {
      await api(path, { method: 'DELETE' }); location.hash = '#/preguntas';
    }}><p>Deja de aparecer en la lista y ChatGPT ya no podrá consultarla. Solo la retira quien la registró, la jefatura, la supervisión o la administración.</p></Form></Modal>}
    {dialog === 'add' && <AddDocument api={api} base={base} chosen={new Set(selected.map((entry) => entry.document_id))} close={() => setDialog('')}
      add={(id) => { setDialog(''); select([...selected.map((entry) => entry.document_id), id]); }} />}
  </>;
}

function AddDocument({ api, base, chosen, add, close }: Pick<PageContext, 'api' | 'base'> & { chosen: Set<string>; add: (id: string) => void; close: () => void }) {
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<QuestionDocument[]>();
  const [error, setError] = useState('');
  useEffect(() => {
    if (query.trim().length < 3) { setFound(undefined); return; }
    const controller = new AbortController();
    const timer = setTimeout(() => api<QuestionDocument[]>(`${base}/index-search?q=${encodeURIComponent(query.trim())}`, { signal: controller.signal })
      .then((rows) => { setFound(rows); setError(''); }).catch((reason: Error) => { if (!controller.signal.aborted) setError(reason.message); }), 400);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [api, base, query]);
  return <Modal title="Agregar documento" size="wide" close={close}><div className="editor">
    <Field label="Código, nombre o tema"><span className="icon-input"><Search size={18} /><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="C2.1.3.15 o plan de acción" /></span></Field>
    {error && <Message value={error} />}
    {found && !found.length && <p className="muted">Ningún documento del índice coincide.</p>}
    {found && <ul className="question-documents">{found.map((entry) => <li key={entry.document_id}><div><span><strong><span className="mono">{entry.code}</span> {entry.name}</strong>
      <span className="muted block">{entry.description || 'Sin descripción'}</span></span>
      <button className="button secondary compact" disabled={chosen.has(entry.document_id)} onClick={() => add(entry.document_id)}>{chosen.has(entry.document_id) ? 'Ya está' : 'Agregar'}</button></div></li>)}</ul>}
  </div></Modal>;
}
