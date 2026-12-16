import { ArrowLeft, ClipboardCheck, ClipboardCopy, MessageSquareText } from 'lucide-react';
import { useState } from 'react';
import type { Reiterative } from './api';
import { json } from './api';
import { COVERAGE } from './evaluation';
import type { PageContext } from './pages';
import { Field, Heading, Message, Remote, canWrite, displayDate } from './ui';

type Entry = { selected: boolean; missing: string; office: string; include_limitation: boolean; extension: string };

/** Preparar el reiterativo de un oficio: el auditor define qué se reitera y ChatGPT redacta el Word con la plantilla. */
export function ReiterativePage(props: PageContext) {
  const { api, base, detail } = props;
  return <Remote<Reiterative> api={api} path={`${base}/correspondence/${detail}/reiterative`}>
    {(data) => <>
      <a className="back-link" href={`#/emitida/${detail}`}><ArrowLeft size={15} />Volver a la ficha del oficio</a>
      <Heading title={`Hacer reiterativo · ${data.root.paper_code || ''}`} subtitle={`${data.root.number || ''} · ${data.root.subject}`} />
      {data.ready ? <Preparation {...props} data={data} /> : <Blocked data={data} detail={detail!} />}
    </>}
  </Remote>;
}

function Blocked({ data, detail }: { data: Reiterative; detail: string }) {
  return <section className="card reiterative-blocked"><h2>Todavía no se puede preparar el reiterativo</h2>
    <p>{data.blocked}</p>
    {data.unevaluated.length > 0 && <><p><strong>{data.evaluated} de {data.total}</strong> puntos evaluados. Faltan los numerales:</p>
      <p className="reiterative-missing">{data.unevaluated.map((numeral) => <span key={numeral} className="badge badge-amber"><span />{numeral}</span>)}</p>
      <p className="muted">Una propuesta de ChatGPT sin aceptar no cuenta como evaluación. Si la entidad no envió nada para un punto, evalúelo como «Sin evidencia».</p></>}
    <div className="actions">{data.unevaluated.length > 0
      ? <a className="button primary" href={`#/evaluacion/${detail}`}><ClipboardCheck size={16} />Ir a la evaluación por punto</a>
      : <a className="button secondary" href={`#/emitida/${detail}`}>Volver a la ficha</a>}</div>
  </section>;
}

function Preparation({ api, base, detail, audit, data }: PageContext & { data: Reiterative }) {
  const editable = canWrite(audit);
  const [entries, setEntries] = useState<Record<string, Entry>>(() => Object.fromEntries(data.points.map((point) => [point.id,
    { selected: point.selected, missing: point.missing, office: '', include_limitation: false, extension: '' }])));
  const [days, setDays] = useState(String(data.days));
  const [notes, setNotes] = useState('');
  const [office, setOffice] = useState('');
  const [prompt, setPrompt] = useState('');
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const chosen = data.points.filter((point) => entries[point.id].selected);
  const stale = () => { setPrompt(''); setCopied(false); };
  const change = (id: string, patch: Partial<Entry>) => { setEntries((current) => ({ ...current, [id]: { ...current[id], ...patch } })); stale(); };
  const all = (patch: (id: string) => Partial<Entry>) => { setEntries((current) => Object.fromEntries(Object.entries(current).map(([id, entry]) => [id, { ...entry, ...patch(id) }]))); stale(); };
  const validDays = Number.isInteger(Number(days)) && Number(days) >= 1 && Number(days) <= 60;
  async function build() {
    setBusy(true); setError(''); setCopied(false);
    try {
      const result = await api<{ prompt: string }>(`${base}/correspondence/${detail}/reiterative`, json('POST', { days: Number(days), notes,
        points: chosen.map((point) => { const { selected, ...entry } = entries[point.id]; return { id: point.id, ...entry }; }) }));
      setPrompt(result.prompt);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(prompt); setCopied(true); }
    catch { setError('No se pudo copiar. Seleccione el texto y cópielo manualmente.'); }
  }
  return <>
    {data.nothing_received ? <Message kind="info" value={`La entidad no ha enviado ninguna respuesta: se propone reiterar todo el oficio (${data.total} puntos).`} />
      : <Message kind="info" value={`Los ${data.total} puntos están evaluados. ${data.points.length} no están completos y pueden entrar en un solo oficio reiterativo.`} />}
    {data.warnings.map((warning) => <div key={warning} className="pending-extension"><strong>Revise antes de continuar</strong><span>{warning}</span></div>)}

    <section className="card question-section"><header className="question-head"><div><h2>Puntos que se reiteran: {chosen.length}</h2>
      <p>Precise qué falta en cada uno. La oficina es opcional: si la deja vacía, ChatGPT la sugiere y usted la confirma.</p></div>
      <div className="actions"><button className="button secondary compact" onClick={() => all(() => ({ selected: true }))}>Marcar todos</button>
        <button className="button secondary compact" onClick={() => all(() => ({ selected: false }))}>Desmarcar todos</button></div></header>
      {data.points.length > 1 && <div className="reiterative-office"><input aria-label="Oficina para los puntos marcados" placeholder="Oficina responsable" value={office} maxLength={500} onChange={(event) => setOffice(event.target.value)} />
        <button className="button secondary compact" disabled={!office.trim() || !chosen.length} onClick={() => all((id) => entries[id].selected ? { office: office.trim() } : {})}>Asignar a los {chosen.length} marcados</button></div>}
      {data.points.map((point) => { const entry = entries[point.id]; return <article key={point.id} className={`reiterative-point${entry.selected ? '' : ' is-off'}`}>
        <label className="reiterative-title"><input type="checkbox" checked={entry.selected} onChange={(event) => change(point.id, { selected: event.target.checked })} />
          <strong>{point.numeral}. {point.summary}</strong>
          {point.coverage ? <span className={`badge badge-${COVERAGE[point.coverage].tone}`}><span />{COVERAGE[point.coverage].label}</span> : <span className="badge badge-rose"><span />Sin respuesta</span>}</label>
        <div className="reiterative-body">
          <details><summary>Ver lo pedido</summary><p className="pre-line">{point.text}</p>{point.details.map((step, index) => <p key={index} className="pre-line muted">{step.paper_code} punto {step.numeral}: {step.text}</p>)}</details>
          <p className="muted">{point.received.length ? `Llegó: ${point.received.slice(0, 6).map((file) => `${file.code}${file.confirmed ? '' : ' (sin confirmar)'}`).join(', ')}${point.received.length > 6 ? ` y ${point.received.length - 6} más` : ''}` : 'No llegó ningún archivo para este punto.'}</p>
          {entry.selected && <>
            <Field label="Qué falta"><textarea rows={2} maxLength={6000} value={entry.missing} placeholder="Si lo deja vacío, se pide todo el punto" onChange={(event) => change(point.id, { missing: event.target.value })} /></Field>
            <Field label="Oficina responsable (opcional)"><input maxLength={500} value={entry.office} onChange={(event) => change(point.id, { office: event.target.value })} /></Field>
            {point.limitations && <label className="question-choice"><input type="checkbox" checked={entry.include_limitation} onChange={(event) => change(point.id, { include_limitation: event.target.checked })} />
              <span><strong>Incluir esta limitación en el oficio:</strong> {point.limitations}</span></label>}
            <details open={Boolean(entry.extension) || undefined}><summary>Ampliación del punto (opcional)</summary>
              <Field label="Información nueva que se agrega a este punto"><textarea rows={2} maxLength={3000} value={entry.extension} onChange={(event) => change(point.id, { extension: event.target.value })} /></Field></details>
          </>}
        </div></article>; })}
    </section>

    <section className="card question-section"><h2>Datos del reiterativo</h2>
      <div className="reiterative-data"><Field label="Plazo (días hábiles)"><input type="number" min={1} max={60} value={days} onChange={(event) => { setDays(event.target.value); stale(); }} /></Field>
        <Field label="Indicaciones adicionales (opcional)"><textarea rows={2} maxLength={3000} value={notes} onChange={(event) => { setNotes(event.target.value); stale(); }} /></Field></div>
      {data.answers.length > 0 && <p className="muted">Respuestas que se citarán: {data.answers.map((answer) => `${answer.kind} ${answer.number || 'sin número'}${answer.received ? ` (recibido el ${displayDate(answer.received)})` : ''}`).join('; ')}.</p>}
      {error && <Message value={error} />}
      {editable && <div className="question-run"><button className="button primary" disabled={busy || !chosen.length || !validDays} onClick={build}><MessageSquareText size={16} />{busy ? 'Preparando…' : 'Generar indicación para ChatGPT'}</button>
        <span className="muted">SADE no guarda estos ajustes: copie la indicación antes de salir. No tiene costo de IA.</span></div>}
    </section>

    {prompt && <section className="card question-section"><header className="question-head"><div><h2>Indicación para ChatGPT</h2>
      <p>Péguela en un chat del Proyecto de este oficio, que debe tener la plantilla, el oficio original y las respuestas. Primero le mostrará una tabla; escriba «conforme» para que haga el Word.</p></div>
      <button className="button primary compact" onClick={copy}><ClipboardCopy size={15} />{copied ? 'Copiada' : 'Copiar indicación'}</button></header>
      <textarea className="question-prompt" readOnly rows={18} value={prompt} aria-label="Indicación para ChatGPT" />
      <p className="muted">Cuando el oficio esté firmado, regístrelo en «Correspondencia emitida» como reiterativo de {data.root.number || data.root.paper_code}.</p></section>}
  </>;
}
