import { ArrowLeft, Bot, Check, ClipboardCopy, ClipboardPaste, Download, KeyRound, MessageSquareText, Pause, PencilLine, Play, RefreshCw, X } from 'lucide-react';
import { useState } from 'react';
import type { AIAccess, AssessmentProposal, Coverage, Evaluation, EvaluationCitation } from './api';
import { json } from './api';
import { RELATION_TYPES } from './annexes';
import type { PageContext } from './pages';
import { Field, Heading, Message, Modal, Remote, canWrite, displayDate } from './ui';

export const COVERAGE: Record<Coverage, { label: string; tone: string }> = {
  completa: { label: 'Completa', tone: 'green' },
  parcial: { label: 'Parcial', tone: 'amber' },
  sin_evidencia: { label: 'Sin evidencia', tone: 'rose' },
  no_evaluable: { label: 'No evaluable', tone: 'slate' },
  no_aplicable_propuesta: { label: 'No aplicable', tone: 'slate' },
};
const ORIGIN: Record<string, string> = { manual: 'auditor', ia_externa_revisada: 'propuesta de IA revisada por el auditor' };
type EvaluationPoint = Evaluation['points'][number];
const RELATION_NAMES: Record<string, string> = { DIRECTA: 'directa', PARCIAL: 'parcial', COMPLEMENTARIA: 'complementaria', REFERENCIAL: 'referencial', NO_DETERMINADA: 'no determinada' };

/** Indicación para ChatGPT de UN numeral: oficio, lo pedido, documentos, copias en el chat, evaluación focalizada y el
 *  resultado con los campos de la ventana «Revisar propuesta de la IA» (completitud, qué falta, limitaciones). */
function pointPrompt(data: Evaluation, point: EvaluationPoint) {
  const pedido = data.root.paper_code || data.root.number || '';
  const root = data.letters.find((entry) => entry.root);
  const reiterations = data.letters.filter((entry) => !entry.root);
  const also = point.requested_in.filter((step) => step.item_id !== point.id);
  const related = point.received.map((entry) => `- ${entry.file_code} · ${entry.name} (${entry.relation_type ? RELATION_NAMES[entry.relation_type] || entry.relation_type : 'sin tipo'}${entry.state === 'propuesta' ? ', sin confirmar' : ''})`);
  return `Evalúa SOLO el numeral ${point.numeral} del pedido ${pedido} con el conector «SADE evaluación». Objetivo: decidir si lo que envió la entidad atiende lo pedido y qué falta. No resumas los documentos: verifica lo pedido.

OFICIO: ${data.root.number || 'sin número'} (${pedido})${root?.issued ? `, del ${displayDate(root.issued)}` : ''}. Asunto: ${data.root.subject}.${reiterations.length ? ` Reiterativos: ${reiterations.map((entry) => `${entry.number || ''} (${entry.paper_code})`).join('; ')}.` : ''} Plazo: ${point.due ? displayDate(point.due) : 'sin plazo registrado'}.

LO PEDIDO (numeral ${point.numeral}):
«${point.text}»
${also.length ? `Precisiones de los reiterativos:\n${also.map((step) => `- ${step.paper_code} punto ${step.numeral}${step.text ? `: «${step.text}»` : ' (repite el pedido)'}`).join('\n')}\n` : ''}
DOCUMENTOS
A) Relacionados en SADE con este numeral (revisar todos):
${related.length ? related.join('\n') : '- Ninguno aún.'}
B y C) Los demás archivos del pedido (sin relacionar o de otros numerales): los lista indice_punto.

FASE 1 · COPIAS EN ESTE CHAT (solo si aún no están adjuntas)
1) Si los documentos del grupo A no están adjuntos en este chat, usa guardar_copias con pedido = ${pedido} y punto = ${point.numeral}, y DETENTE hasta que te escriba «listo» (yo pulsaré «Guardar y usar en este chat»; si no quedan adjuntas, las agregaré con «+» → Biblioteca). Si te escribo «sin copias», sigue leyendo los originales en SADE.

FASE 2 · EVALUACIÓN (sé eficiente)
2) Desglosa lo pedido en 3 a 8 elementos verificables (documento, periodo o años, versión o modificación, acto de aprobación, formato, unidad).
3) Grupo A: usa las copias adjuntas en este chat (su nombre empieza con el código SADE) y no las pidas de nuevo a SADE. De cada archivo identifica qué es: título, periodo, versión y el documento que lo aprueba. Basta con la portada, el índice y las páginas que respondan a cada elemento; no leas el documento completo salvo que un elemento lo exija. Si un archivo no está adjunto, usa leer_paginas solo en esas páginas (modo imagen si es escaneado).
4) Grupos B y C: llama a indice_punto (pedido = ${pedido}, punto = ${point.numeral}) y revisa la lista por nombre y descripción, siguiendo «siguiente» si lo hay. Abre solo los archivos que puedan aportar un elemento que aún falte.
5) Concluye cuando todos los elementos estén verificados o cuando lo revisado baste para decidir.

RESULTADO (con esta forma; es lo que se registra en SADE)
- Completitud: completa, parcial, sin evidencia o no evaluable.
- Elementos: tabla «Elemento | Atendido (sí, parcial, no) | Sustento (código y página)».
- ¿Qué falta?: con precisión (años, versiones, actos de aprobación, formatos); vacío si está completa.
- Limitaciones u observaciones (opcional): archivos ilegibles o pendientes de verificación, documentos fuera del periodo pedido, relaciones que conviene corregir en SADE, archivos de los grupos B o C que atienden el numeral.
- Revisado: en una línea, los archivos abiertos y las páginas consultadas.

6) No uses proponer_evaluacion hasta que yo lo confirme; después regístralo con punto = ${point.numeral}, completitud, que_falta, limitaciones, sustento (códigos tal como figuran en SADE) y un razonamiento breve.`;
}
// Ubicación citada: «3-4» es página; «POI 2024!A4:E14» es hoja y rango y se muestra tal cual.
const place = (value: string) => ` (${/^\d/.test(value) ? 'pág. ' : ''}${value})`;

function CoverageBadge({ value }: { value: Coverage }) {
  return <span className={`badge badge-${COVERAGE[value].tone}`}><span />{COVERAGE[value].label}</span>;
}

function Citations({ value }: { value: EvaluationCitation[] }) {
  const cited = value.filter((entry) => entry.codigo);
  if (!cited.length) return null;
  return <span className="muted block">Sustento: {cited.map((entry, index) => <span key={index} title={entry.cita || ''}>
    {index > 0 && '; '}<span className="mono">{entry.codigo}</span>{entry.paginas ? place(entry.paginas) : ''}</span>)}</span>;
}

const copy = (text: string) => navigator.clipboard?.writeText(text);

/** Evaluación por punto: con todo lo recibido en la cadena (original + reiterativos), ¿el punto está completo? */
export function EvaluationPage(props: PageContext) {
  const { api, base, detail } = props;
  return <Remote<Evaluation> api={api} path={`${base}/correspondence/${detail}/evaluation`}>
    {(data, refresh) => <EvaluationView {...props} data={data} refresh={refresh} />}
  </Remote>;
}

type Target = { point: Evaluation['points'][number]; proposal?: AssessmentProposal };

function EvaluationView({ api, base, download, audit, detail, data, refresh }: PageContext & { data: Evaluation; refresh: () => void }) {
  const [target, setTarget] = useState<Target>();
  const [instructed, setInstructed] = useState<EvaluationPoint>();
  const [access, setAccess] = useState(false);
  const [paste, setPaste] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const editable = canWrite(audit);
  const pending = data.points.reduce((total, point) => total + point.proposals.length, 0);
  const evaluated = data.points.filter((point) => point.assessment).length;
  const done = (message: string) => { setTarget(undefined); setPaste(false); setNotice(message); refresh(); };
  async function discard(proposal: AssessmentProposal) {
    setError('');
    try { await api(`${base}/assessment-proposals/${proposal.id}/discard`, json('POST', {})); done('Se descartó la propuesta.'); }
    catch (reason) { setError((reason as Error).message); }
  }
  const connection = data.access;
  return <>
    <a className="back-link" href={`#/emitida/${detail}`}><ArrowLeft size={15} />Volver a la ficha del oficio</a>
    <Heading title={`Evaluación por punto · ${data.root.paper_code || ''}`} subtitle={`${data.root.number || ''} · ${data.root.subject}`} />
    {notice && <Message kind="info" value={notice} />}
    {error && <Message value={error} />}

    <section className="card evaluation-ai"><header className="card-header"><div><h2><Bot size={18} /> Evaluar con ChatGPT</h2>
      <p>La IA lee los puntos pedidos (original y reiterativos) y todo lo que envió la entidad, y <strong>propone</strong> la evaluación.
        Usted la acepta, la corrige o la descarta: la evaluación vigente siempre es la del auditor. Cada consulta de la IA queda en la bitácora.</p></div></header>
      <div className="evaluation-options">
        <div><h3>1. Conexión directa (recomendada)</h3>
          <p className="muted">La auditoría tiene <strong>una sola dirección</strong> para ChatGPT: se registra una vez como conector y sirve para todos
            sus pedidos (en el chat se indica cuál evaluar).</p>
          {connection.exists ? <p><KeyRound size={14} /> Conexión {connection.active ? <strong>activa</strong> : <strong className="danger-text">pausada</strong>}
            {' · '}{connection.calls || 0} consulta(s){connection.last_used ? `, la última el ${new Date(connection.last_used).toLocaleString('es-PE')}` : ''}</p>
            : <p className="muted">Aún no se creó la conexión de esta auditoría.</p>}
          {connection.can_manage && <button className="button primary compact" onClick={() => setAccess(true)}><KeyRound size={15} />
            {connection.exists ? 'Ver conexión para ChatGPT' : 'Crear conexión para ChatGPT'}</button>}
          {!connection.can_manage && connection.exists && <p className="muted">Pida la dirección del conector a la jefatura o la supervisión.</p>}
        </div>
        <div><h3>2. Paquete (si no hay conexión)</h3>
          <p className="muted">Descargue el ZIP (instrucciones, matriz de puntos y documentos con su texto), adjúntelo en ChatGPT y pegue aquí la tabla que devuelva.</p>
          <div className="actions">
            <button className="button secondary compact" onClick={() => download(`${base}/correspondence/${detail}/evaluation/package`,
              `evaluacion_${data.root.paper_code || 'pedido'}.zip`).catch((reason: Error) => setError(reason.message))}><Download size={15} />Descargar paquete</button>
            {editable && <button className="button secondary compact" onClick={() => setPaste(true)}><ClipboardPaste size={15} />Pegar resultado de la IA</button>}
          </div>
        </div>
      </div>
    </section>

    <section className="card"><header className="card-header"><div><h2>Puntos del pedido ({data.points.length})</h2>
      <p>{evaluated} evaluado(s) · {pending} propuesta(s) de la IA por revisar{data.letters.length > 1 ? ` · incluye ${data.letters.length - 1} reiterativo(s)` : ''}</p></div></header>
      {data.unpaired.length > 0 && <Message value={`Hay ${data.unpaired.length} punto(s) de reiterativos sin emparejar: emparéjelos en la ficha para que se sumen a su punto original.`} />}
      <div className="table-wrap"><table className="evaluation-table">
        <thead><tr><th>Punto</th><th>Lo que envió la entidad</th><th>Evaluación vigente</th><th>Propuesta de la IA</th></tr></thead>
        <tbody>{data.points.map((point) => <tr key={point.id}>
          <td><strong>{point.numeral}.</strong> <span className="pre-line">{point.text}</span>
            {point.requested_in.filter((step) => step.text).map((step) => <span key={step.item_id} className="muted block">
              {step.paper_code} punto {step.numeral} (reitera): {step.text}</span>)}
            <button className="link-button block" onClick={() => setInstructed(point)}><MessageSquareText size={14} />Indicación para ChatGPT</button></td>
          <td>{point.received.length ? <span className="stack-sm">{point.received.map((entry, index) => <span key={index} title={entry.name}>
            <span className="mono">{entry.file_code}</span> <em>{entry.relation_type ? RELATION_TYPES[entry.relation_type].label : ''}
              {entry.state === 'propuesta' ? ' · sin confirmar' : ''}</em></span>)}</span> : <span className="muted">Nada relacionado aún</span>}</td>
          <td>{point.assessment ? <span className="stack-sm"><CoverageBadge value={point.assessment.coverage} />
            {point.assessment.missing && <span><strong>Falta:</strong> {point.assessment.missing}</span>}
            <Citations value={point.assessment.citations} />
            <span className="muted">Versión {point.assessment.number} · {ORIGIN[point.assessment.origin] || point.assessment.origin} · {displayDate(point.assessment.created)}</span></span>
            : <span className="muted">Sin evaluar</span>}
            {editable && <button className="link-button block" onClick={() => setTarget({ point })}><PencilLine size={14} />
              {point.assessment ? 'Nueva evaluación' : 'Evaluar'}</button>}</td>
          <td>{point.proposals.length ? point.proposals.map((proposal) => <div key={proposal.id} className="ai-proposal">
            <span><CoverageBadge value={proposal.coverage} /> <span className="muted">{proposal.origin === 'mcp' ? 'ChatGPT (conexión)' : 'Paquete'} · {displayDate(proposal.created)}</span></span>
            {proposal.missing && <span><strong>Falta:</strong> {proposal.missing}</span>}
            {proposal.limitations && <span><strong>Limitaciones:</strong> {proposal.limitations}</span>}
            {proposal.reasoning && <span className="muted">{proposal.reasoning}</span>}
            <Citations value={proposal.citations} />
            {editable && <span className="actions">
              <button className="button primary compact" onClick={() => setTarget({ point, proposal })}><Check size={14} />Revisar y aceptar</button>
              <button className="button secondary compact" onClick={() => discard(proposal)}><X size={14} />Descartar</button></span>}
          </div>) : <span className="muted">—</span>}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="muted chain-note">Para registrar un punto como completo o parcial debe haber al menos un archivo confirmado para él en «Anexos y puntos»
        (del oficio original o de sus reiterativos).</p>
    </section>

    {instructed && <PromptDialog text={pointPrompt(data, instructed)} numeral={instructed.numeral} pedido={data.root.paper_code || ''} close={() => setInstructed(undefined)} />}
    {target && <EvaluateDialog {...{ api, base }} target={target} close={() => setTarget(undefined)} done={done} />}
    {access && <AccessDialog {...{ api, base }} initial={connection} close={() => { setAccess(false); refresh(); }} />}
    {paste && <PasteDialog {...{ api, base, detail: detail! }} close={() => setPaste(false)} done={done} />}
  </>;
}

function PromptDialog({ text, numeral, pedido, close }: { text: string; numeral: string; pedido: string; close: () => void }) {
  const [copied, setCopied] = useState(false);
  return <Modal title={`Indicación para ChatGPT · ${pedido} numeral ${numeral}`} close={close} size="wide">
    <div className="modal-body">
      <p className="muted">Abra un chat nuevo en ChatGPT, elija el conector «SADE evaluación» y pegue este texto. Úselo solo para este numeral;
        para otro numeral, copie su propia indicación en otro chat.</p>
      <textarea className="prompt-text" rows={20} readOnly value={text} />
      {copied && <p className="muted">Se copió la indicación.</p>}
    </div>
    <footer className="form-actions"><span className="spacer" />
      <button className="button secondary" onClick={close}>Cerrar</button>
      <button className="button primary" onClick={() => { copy(text); setCopied(true); }}><ClipboardCopy size={15} />Copiar indicación</button></footer>
  </Modal>;
}

function EvaluateDialog({ api, base, target, close, done }: { api: PageContext['api']; base: string; target: Target; close: () => void; done: (message: string) => void }) {
  const { point, proposal } = target;
  const [coverage, setCoverage] = useState<Coverage>(proposal?.coverage || point.assessment?.coverage || 'parcial');
  const [missing, setMissing] = useState(proposal?.missing ?? point.assessment?.missing ?? '');
  const [limitations, setLimitations] = useState(proposal ? proposal.limitations || '' : point.assessment?.limitations || '');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const citations = (proposal?.citations || []).filter((entry) => entry.codigo);
  async function save() {
    setBusy(true); setError('');
    try {
      await api(`${base}/request-items/${point.id}/evaluation`, json('POST', {
        coverage, missing, limitations, proposal_id: proposal?.id || null,
        citations: citations.map((entry) => ({ codigo: entry.codigo, paginas: entry.paginas || '', cita: entry.cita || '' })) }));
      done(`Se registró la evaluación del punto ${point.numeral}.`);
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Modal title={`${proposal ? 'Revisar propuesta de la IA' : 'Evaluar'} · punto ${point.numeral}`} close={close} size="wide">
    <div className="modal-body">
      <p className="pre-line">{point.text}</p>
      {proposal?.reasoning && <Message kind="info" value={`Razonamiento de la IA: ${proposal.reasoning}`} />}
      <Field label="Completitud del punto (con todo lo recibido)"><select value={coverage} onChange={(event) => setCoverage(event.target.value as Coverage)}>
        {(Object.keys(COVERAGE) as Coverage[]).map((key) => <option key={key} value={key}>{COVERAGE[key].label}</option>)}</select></Field>
      <Field label="¿Qué falta? (sea preciso: años, unidades, proyectos, formatos)">
        <textarea rows={4} maxLength={6000} value={missing} onChange={(event) => setMissing(event.target.value)} /></Field>
      <Field label="Limitaciones u observaciones (opcional)">
        <textarea rows={2} maxLength={6000} value={limitations} onChange={(event) => setLimitations(event.target.value)} /></Field>
      {citations.length > 0 && <p className="muted">Sustento propuesto: {citations.map((entry) => `${entry.codigo}${entry.paginas ? place(entry.paginas) : ''}`).join('; ')}.
        Se guarda junto con los archivos confirmados del punto.</p>}
      {error && <Message value={error} />}
    </div>
    <footer className="form-actions"><span className="spacer" />
      <button className="button secondary" onClick={close}>Cancelar</button>
      <button className="button primary" disabled={busy} onClick={save}>{busy ? 'Guardando…' : proposal ? 'Aceptar con estos datos' : 'Guardar evaluación'}</button></footer>
  </Modal>;
}

function AccessDialog({ api, base, initial, close }: { api: PageContext['api']; base: string; initial: AIAccess; close: () => void }) {
  const [connection, setConnection] = useState<AIAccess>(initial);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState('');
  const [confirmRotate, setConfirmRotate] = useState(false);
  async function act(path: string, body: object = {}) {
    setError(''); setCopied('');
    try { setConnection(await api<AIAccess>(`${base}/ai-access${path}`, json('POST', body))); }
    catch (reason) { setError((reason as Error).message); }
  }
  const doCopy = (text: string, what: string) => { copy(text); setCopied(what); };
  return <Modal title="Conexión de la auditoría con ChatGPT" close={close} size="wide">
    <div className="modal-body">
      {!connection.exists ? <>
        <p>Se creará <strong>una sola dirección</strong> para esta auditoría. Se registra una vez en ChatGPT como conector y sirve para todos
          los pedidos: en cada chat se indica qué pedido evaluar. La IA solo puede leer y proponer evaluaciones; no cambia nada en SADE.
          Usted puede pausarla o cambiarle la clave cuando quiera.</p>
        {error && <Message value={error} />}
      </> : <>
        {!connection.active && <Message value="La conexión está pausada: ChatGPT no puede consultar SADE hasta que la reanude." />}
        {connection.url ? <label className="field"><span>Dirección del conector (MCP) · la misma para todos los pedidos</span>
          <span className="copy-row"><input readOnly value={connection.url} onFocus={(event) => event.target.select()} />
            <button className="button secondary compact" onClick={() => doCopy(connection.url!, 'dirección')}><ClipboardCopy size={15} />Copiar</button></span></label>
          : <Message value={'La conexión está creada, pero ChatGPT no puede llegar a este equipo: falta la dirección pública (túnel). '
            + 'La red de la oficina bloquea los túneles; conéctese a otra red (casa o datos del celular) y ejecute «Iniciar conexión para ChatGPT» '
            + '(iniciar-chatgpt.ps1). Al volver a abrir esta ventana aparecerá la dirección completa. Mientras tanto, use la opción «Paquete».'} />}
        {connection.url && <ol className="steps">
          <li>En ChatGPT: <strong>Configuración → Aplicaciones y conectores → Configuración avanzada</strong> y active el <strong>modo desarrollador</strong> (una sola vez).</li>
          <li><strong>Crear</strong> conector (una sola vez): nombre «SADE evaluación», pegue la dirección y elija <strong>Sin autenticación</strong> (la clave va en la dirección).</li>
          <li>Para cada punto: en la tabla «Puntos del pedido» pulse <strong>«Indicación para ChatGPT»</strong> del numeral, cópiela, abra un chat nuevo,
            elija el conector «SADE evaluación» y péguela. Un chat por punto, para una revisión exhaustiva.</li>
          <li>Revise lo que responda; cuando le pida registrar, las propuestas aparecerán aquí para aceptarlas o descartarlas.</li>
        </ol>}
        <span className="actions">
          {connection.active
            ? <button className="button secondary compact" onClick={() => act('/pause', { paused: true })}><Pause size={15} />Pausar conexión</button>
            : <button className="button secondary compact" onClick={() => act('/pause', { paused: false })}><Play size={15} />Reanudar conexión</button>}
          <button className="button secondary compact danger-text" onClick={() => setConfirmRotate(true)}><RefreshCw size={15} />Cambiar clave</button>
        </span>
        {confirmRotate && <div className="confirm-box">
          <Message value="Al cambiar la clave, la dirección actual deja de funcionar y tendrá que editar el conector en ChatGPT con la nueva. Úselo solo si la dirección se compartió por error." />
          <span className="actions"><button className="button secondary compact" onClick={() => setConfirmRotate(false)}>No cambiar</button>
            <button className="button primary compact" onClick={() => { setConfirmRotate(false); act('/rotate'); }}>Sí, cambiar la clave</button></span>
        </div>}
        {copied && <p className="muted">Se copió el {copied}.</p>}
        {error && <Message value={error} />}
      </>}
    </div>
    <footer className="form-actions"><span className="spacer" />
      <button className="button secondary" onClick={close}>{connection.exists ? 'Listo' : 'Cancelar'}</button>
      {!connection.exists && <button className="button primary" onClick={() => act('')}><KeyRound size={15} />Crear conexión</button>}</footer>
  </Modal>;
}

function PasteDialog({ api, base, detail, close, done }: { api: PageContext['api']; base: string; detail: string; close: () => void; done: (message: string) => void }) {
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [problems, setProblems] = useState<string[]>([]);
  async function save() {
    setError(''); setProblems([]);
    try {
      const result = await api<{ created: number; problems: string[] }>(`${base}/correspondence/${detail}/evaluation/import`, json('POST', { text }));
      if (result.problems.length) setProblems(result.problems);
      if (result.created && !result.problems.length) done(`Se registraron ${result.created} propuesta(s) para revisar.`);
      else if (result.created) setError(`Se registraron ${result.created} propuesta(s); revise los puntos que no se pudieron leer.`);
    } catch (reason) { setError((reason as Error).message); }
  }
  return <Modal title="Pegar resultado de la IA" close={close} size="wide">
    <div className="modal-body">
      <p className="muted">Copie la respuesta de ChatGPT (el bloque con la tabla en formato JSON que piden las instrucciones del paquete) y péguela aquí.
        Se guarda como <strong>propuestas</strong>: luego acepte o descarte cada una.</p>
      <textarea rows={12} value={text} onChange={(event) => setText(event.target.value)} placeholder='[{"punto": "1", "completitud": "parcial", "que_falta": "…", "sustento": [{"codigo": "C2.1.1.2", "paginas": "3"}]}]' />
      {error && <Message value={error} />}
      {problems.length > 0 && <ul className="detail-list">{problems.map((problem) => <li key={problem} className="danger-text">{problem}</li>)}</ul>}
    </div>
    <footer className="form-actions"><span className="spacer" />
      <button className="button secondary" onClick={problems.length ? () => done('Se registraron las propuestas válidas.') : close}>{problems.length ? 'Cerrar' : 'Cancelar'}</button>
      <button className="button primary" disabled={text.trim().length < 2} onClick={save}>Registrar propuestas</button></footer>
  </Modal>;
}

