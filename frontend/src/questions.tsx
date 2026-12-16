import { ArrowLeft, Bot, ClipboardCopy, FileSpreadsheet, ListChecks, MessageCircleQuestion, PencilLine, Plus, RefreshCw, Search, Sparkles, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { AuditQuestion, QuestionBrief, QuestionCost, QuestionDocument, QuestionIndex } from './api';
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
    <p>Claude lee el índice, no los archivos: <strong>{number.format(index.points)} puntos</strong> y <strong>{number.format(index.documents)} documentos</strong> (unos {number.format(estimate.tokens)} tokens, versión <span className="mono">{index.version}</span>).</p>
    <p>Costo estimado con {estimate.standard.label}: <strong>{usd(estimate.standard.first_usd)}</strong> la primera pregunta y <strong>{usd(estimate.standard.next_usd)}</strong> cada una que analice antes de 5 minutos, porque el índice queda en la memoria temporal de Claude. Con {estimate.advanced.label}: {usd(estimate.advanced.first_usd)} y {usd(estimate.advanced.next_usd)}.</p>
    {index.without_description > 0 && <p className="warning-text">{number.format(index.without_description)} documentos no tienen descripción y solo se conocen por su nombre. Complételos antes en «Anexos y puntos» → «Completar datos del índice».</p>}
    <DownloadButton download={download} path={`${base}/exports/indice`} filename={`indice_documental_${index.version}.xlsx`} label="Índice en Excel" icon={FileSpreadsheet} />
  </section>;
}

export function QuestionsPage(props: PageContext) {
  return props.detail ? <QuestionDetail {...props} /> : <QuestionList {...props} />;
}

const batchCost = (cost: QuestionCost, count: number) => cost.cost_usd + cost.next_usd * (count - 1);

/** Analiza seguidas las preguntas pendientes: la primera guarda el índice en la memoria de Claude y las demás lo aprovechan. */
function BatchModal({ api, base, pending, index, close }: Pick<PageContext, 'api' | 'base'> & { pending: QuestionBrief[]; index: QuestionIndex; close: () => void }) {
  const [advanced, setAdvanced] = useState(false);
  const [done, setDone] = useState(0);
  const [spent, setSpent] = useState(0);
  const [state, setState] = useState<'ready' | 'running' | 'stopping' | 'finished'>('ready');
  const [error, setError] = useState('');
  const stop = useRef(false);
  const running = state === 'running' || state === 'stopping';
  useEffect(() => { stop.current = false; return () => { stop.current = true; }; }, []);
  async function run() {
    setState('running'); setError('');
    for (const [position, question] of pending.entries()) {
      if (stop.current) break;
      try {
        const result = await api<AuditQuestion>(`${base}/questions/${question.id}/analyze`, json('POST', { advanced }));
        setSpent((total) => total + (result.usage.cost_usd || 0)); setDone(position + 1);
      } catch (reason) { setError(`${question.code}: ${(reason as Error).message} Las siguientes no se analizaron.`); break; }
    }
    setState('finished');
  }
  return <Modal title="Analizar las preguntas pendientes" close={() => { if (!running) close(); }}><div className="editor">
    {state === 'ready' && <><p>Se analizarán {pending.length} preguntas, una tras otra: {pending.map((question) => question.code).join(', ')}.</p>
      {(['standard', 'advanced'] as const).map((level) => <label key={level} className="question-choice"><input type="radio" name="level" checked={advanced === (level === 'advanced')} onChange={() => setAdvanced(level === 'advanced')} />
        <span><strong>{index.estimate[level].label}</strong>{level === 'standard' && ' (recomendado)'} · costo estimado {usd(batchCost(index.estimate[level], pending.length))}</span></label>)}</>}
    {state !== 'ready' && <><p aria-live="polite">Analizadas: <strong>{done} de {pending.length}</strong>. Costo real: <strong>{usd(spent)}</strong>.</p>
      <progress max={pending.length} value={done} />{running && <p className="muted">{state === 'stopping' ? 'Se detendrá al terminar la pregunta en curso.' : 'No cierre esta página. Cada pregunta puede tardar uno o dos minutos.'}</p>}</>}
    {error && <Message value={error} />}
    <div className="form-actions">{state === 'ready' && <><button className="button secondary" onClick={close}>Cancelar</button><button className="button primary" onClick={run}>Analizar {pending.length}</button></>}
      {running && <button className="button secondary" disabled={state === 'stopping'} onClick={() => { stop.current = true; setState('stopping'); }}>Detener</button>}
      {state === 'finished' && <button className="button primary" onClick={close}>Ver resultados</button>}</div>
  </div></Modal>;
}

function QuestionList({ api, base, download, audit }: PageContext) {
  const [creating, setCreating] = useState(false);
  const [batch, setBatch] = useState<QuestionBrief[]>();
  return <>
    <Heading title="Preguntas de auditoría" subtitle="Escriba la pregunta: Claude elige en el índice qué puntos y documentos sirven, usted ajusta la lista y ChatGPT lee solo esos documentos."
      actions={canWrite(audit) && <button className="button primary" onClick={() => setCreating(true)}><Plus size={16} />Nueva pregunta</button>} />
    <Remote<{ items: QuestionBrief[]; index: QuestionIndex }> api={api} path={`${base}/questions`}>{(data, refresh) => <>
      <IndexSummary index={data.index} download={download} base={base} />
      {canWrite(audit) && data.index.ai && data.items.filter((item) => !item.analyzed).length > 1 && <div className="question-run">
        <button className="button secondary" onClick={() => setBatch(data.items.filter((item) => !item.analyzed).reverse())}><ListChecks size={16} />Analizar las {data.items.filter((item) => !item.analyzed).length} pendientes</button>
        <span className="muted">Analizarlas seguidas cuesta menos que una por una en distintos momentos.</span></div>}
      {batch && <BatchModal api={api} base={base} pending={batch} index={data.index} close={() => { setBatch(undefined); refresh(); }} />}
      <section className="card"><Table headings={['N.°', 'Pregunta', 'Estado', 'Costo real', 'Registrada']} pageSize={15} empty="Aún no hay preguntas registradas."
        rows={data.items.map((item) => [<span className="mono">{item.code}</span>, <a className="table-title" href={`#/preguntas/${item.id}`}>{item.text}</a>,
          item.analyzed ? <><span className="badge badge-green"><span />{item.selected} documento(s) por leer</span>{item.suggest_advanced && <span className="badge badge-amber"><span />Conviene revisar con Opus</span>}<span className="muted block">{item.model}{item.reviewed ? ' · revisada con Opus' : ''}</span></> : <span className="badge badge-slate"><span />Sin analizar</span>,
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
      {entry.opinion === 'agrega' && <span className="badge badge-blue"><span />Lo agrega Opus</span>}
      {entry.opinion === 'no_elegido' && <span className="badge badge-slate"><span />Opus no lo eligió</span>}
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
  const [busy, setBusy] = useState<'' | 'analyze' | 'review' | 'select'>('');
  const [error, setError] = useState('');
  const [dialog, setDialog] = useState<'' | 'edit' | 'add' | 'again' | 'review' | 'remove'>('');
  const [copied, setCopied] = useState(false);
  const editable = canWrite(audit);
  const { analysis, index } = data;
  const path = `${base}/questions/${data.id}`;
  const selected = analysis?.documents.filter((entry) => entry.selected && entry.available) || [];

  async function analyze(advanced: boolean, review = false) {
    setDialog(''); setBusy(review ? 'review' : 'analyze'); setError(''); setCopied(false);
    try { setData(await api<AuditQuestion>(`${path}/analyze`, json('POST', { advanced, review }))); }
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
  const { standard, advanced } = index.estimate;
  const analyzing = busy === 'analyze' || busy === 'review';
  const added = analysis?.documents.filter((entry) => entry.opinion === 'agrega') || [];
  const dropped = analysis?.documents.filter((entry) => entry.opinion === 'no_elegido') || [];
  const addable = added.filter((entry) => !entry.selected && entry.available && entry.description);
  const applyReview = () => select([...selected.filter((entry) => entry.opinion !== 'no_elegido'), ...addable].map((entry) => entry.document_id));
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
      {!analysis && <button className="button primary" disabled={Boolean(busy) || !index.ai || !index.documents} onClick={() => analyze(false)}><Bot size={16} />{`Analizar con ${standard.label} · ${usd(standard.cost_usd)}`}</button>}
      {!analysis && <button className="button secondary" disabled={Boolean(busy) || !index.ai || !index.documents} onClick={() => analyze(true)}><Sparkles size={16} />{`Analizar con ${advanced.label} · ${usd(advanced.cost_usd)}`}</button>}
      {data.can_review && <button className={`button ${data.suggest_advanced ? 'primary' : 'secondary'}`} disabled={Boolean(busy) || !index.ai} onClick={() => setDialog('review')}><Sparkles size={16} />{analysis?.review ? 'Repetir la revisión con Opus' : 'Revisar con Opus'}</button>}
      {analysis && <button className="button secondary" disabled={Boolean(busy) || !index.ai} onClick={() => setDialog('again')}><RefreshCw size={16} />Volver a analizar</button>}
      <span className="muted" aria-live="polite">{analyzing ? 'Analizando el índice. Puede tardar uno o dos minutos; no cierre esta página.' : !analysis ? 'Los costos son estimados. Use Opus directo solo en las preguntas principales.' : ''}</span>
    </div>}

    {analysis && <>
      {data.text_changed && <Message kind="info" value="La pregunta se modificó después del análisis: la lista corresponde al texto anterior. Vuelva a analizarla." />}
      {data.suggest_advanced && <div className="pending-extension"><strong>Conviene revisar esta pregunta con Opus</strong><span>{analysis.complexity?.reason}</span></div>}
      {analysis.review && <section className="card question-section"><header className="question-head"><div><h2>Revisión de Opus</h2>
        <p>{added.length || dropped.length ? `Agrega ${added.length} documento(s) y no eligió ${dropped.length} de la primera lista. Están señalados abajo; su selección cambia solo si usted lo decide.` : 'Eligió los mismos documentos que el primer análisis.'}</p></div>
        {editable && (dropped.some((entry) => entry.selected) || addable.length > 0) && <button className="button secondary compact" disabled={Boolean(busy)} onClick={applyReview}><ListChecks size={15} />Aplicar los cambios de Opus</button>}</header></section>}
      <section className="card question-cost"><p>Costo real del análisis con {data.model}: <strong>{usd(data.usage.cost_usd)}</strong>{analysis.review && <> · revisión con Opus: <strong>{usd(analysis.review.usage.cost_usd)}</strong></>}
        {(data.usage.runs || 0) > 1 && <> · total de esta pregunta: <strong>{usd(data.usage.total_usd)}</strong> en {data.usage.runs} análisis</>}</p>
        <p className="muted">{number.format(data.usage.input_tokens || 0)} tokens de entrada{data.usage.cache_read_tokens ? ` (${number.format(data.usage.cache_read_tokens)} desde la memoria temporal)` : ''} y {number.format(data.usage.output_tokens || 0)} de salida.</p></section>

      <section className="card question-section"><h2>Qué hay que sustentar</h2><p>{analysis.interpretation}</p>
        <h2>A. Puntos que se relacionan</h2>
        {analysis.points.length ? <ul className="question-points">{analysis.points.map((point) => <li key={point.id}><strong><span className="mono">{point.id}</span> {point.summary}</strong>{point.added && <span className="badge badge-blue"><span />Lo agrega Opus</span>}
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
    {dialog === 'again' && <Modal title="Volver a analizar" close={() => setDialog('')}><div className="editor"><p>La nueva propuesta reemplaza la lista actual, incluidos los documentos que marcó o agregó. Los costos son estimados.</p>
      <div className="form-actions"><button className="button secondary" onClick={() => setDialog('')}>Cancelar</button><button className="button secondary" onClick={() => analyze(true)}>{`Con ${advanced.label} · ${usd(advanced.cost_usd)}`}</button><button className="button primary" onClick={() => analyze(false)}>{`Con ${standard.label} · ${usd(standard.cost_usd)}`}</button></div></div></Modal>}
    {dialog === 'review' && <Modal title="Revisar con Opus" close={() => setDialog('')}><div className="editor"><p>Opus analiza la pregunta por su cuenta y SADE le muestra qué documentos agrega y cuáles no eligió. Su lista no cambia hasta que usted lo decida.</p>
      <div className="form-actions"><button className="button secondary" onClick={() => setDialog('')}>Cancelar</button><button className="button primary" onClick={() => analyze(true, true)}>{`Revisar · ${usd(advanced.cost_usd)} estimado`}</button></div></div></Modal>}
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
