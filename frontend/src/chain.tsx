import { ArrowRight, Link2, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { Chain, ChainPoint, ChainPointRef, Client, Pairing } from './api';
import { json } from './api';
import { RELATION_TYPES } from './annexes';
import { Badge, Message, Modal, displayDate } from './ui';

const STATUS: Record<ChainPoint['status'], { label: string; tone: string; hint: string }> = {
  sin_documentos: { label: 'Sin documentos', tone: 'rose', hint: 'La entidad aún no envía nada relacionado con este punto' },
  propuestas_sin_confirmar: { label: 'Propuestas sin confirmar', tone: 'amber', hint: 'La IA propuso documentos; falta que los confirme en «Anexos y puntos»' },
  con_documentos: { label: 'Con documentos · por evaluar', tone: 'blue', hint: 'Hay documentos confirmados; la completitud del punto se evalúa aparte' },
};

const pointLabel = (entry: { paper_code: string | null; numeral: string }) => `${entry.paper_code || '—'} · punto ${entry.numeral}`;

/** Selector del punto reiterado, agrupado por oficio. Vacío = sin emparejar. */
export function ReiteratesSelect({ value, candidates, proposed, onChange }: {
  value: string | null | undefined; candidates: ChainPointRef[]; proposed?: boolean; onChange: (value: string | null) => void;
}) {
  const groups = new Map<string, ChainPointRef[]>();
  candidates.forEach((entry) => groups.set(entry.paper_code || entry.letter_id, [...(groups.get(entry.paper_code || entry.letter_id) || []), entry]));
  return <span className="reiterates-select">
    <select value={value || ''} aria-label="Punto que reitera" onChange={(event) => onChange(event.target.value || null)}>
      <option value="">— Sin emparejar —</option>
      {[...groups.entries()].map(([code, entries]) => <optgroup key={code} label={`${code}${entries[0].number ? ` · ${entries[0].number}` : ''}`}>
        {entries.map((entry) => <option key={entry.id} value={entry.id} title={entry.text}>Punto {entry.numeral}. {entry.summary}</option>)}
      </optgroup>)}
    </select>
    {proposed && value && <em className="proposed-tag" title="Propuesto por el sistema según el texto o el numeral: revíselo"><Sparkles size={11} />propuesto</em>}
  </span>;
}

/**
 * Cadena del pedido en la ficha de un oficio: el original y sus reiterativos como un solo pedido por punto.
 * Muestra dónde se pidió cada punto, lo que envió la entidad (en respuesta a cualquiera de ellos) y el plazo que rige.
 */
export function ChainSection({ api, base, letterId, editable, pair, version }: {
  api: Client; base: string; letterId: string; editable: boolean; pair: (letterId: string) => void; version: number;
}) {
  const [chain, setChain] = useState<Chain>();
  const [error, setError] = useState('');
  useEffect(() => {
    api<Chain>(`${base}/correspondence/${letterId}/chain`).then(setChain).catch((reason: Error) => setError(reason.message));
  }, [api, base, letterId, version]);
  if (error) return <Message value={error} />;
  if (!chain || chain.letters.length < 2) return null;
  const unpairedBy = new Map<string, ChainPointRef[]>();
  chain.unpaired.forEach((entry) => unpairedBy.set(entry.letter_id, [...(unpairedBy.get(entry.letter_id) || []), entry]));
  return <section className="card chain-card"><header className="card-header"><div><h2>Cadena del pedido</h2>
    <p className="chain-steps">{chain.letters.map((entry, index) => <span key={entry.id}>
      {index > 0 && <ArrowRight size={13} />}
      {entry.id === letterId ? <strong>{entry.paper_code}</strong> : <a href={`#/emitida/${entry.id}`}>{entry.paper_code}</a>}
      <span className="muted"> {entry.root ? 'original' : 'reiterativo'} · {entry.points} punto(s){entry.due ? ` · vence ${displayDate(entry.due)}` : ''}</span>
    </span>)}</p></div></header>
    {[...unpairedBy.entries()].map(([id, entries]) => <div key={id} className="chain-warning">
      <span>{entries[0].paper_code}: {entries.length} punto(s) sin emparejar con el oficio que reitera ({entries.map((entry) => entry.numeral).join(', ')}).
        Mientras no se emparejen, no se suman al punto original.</span>
      {editable && <button className="button secondary compact" onClick={() => pair(id)}><Link2 size={15} />Emparejar puntos</button>}
    </div>)}
    <div className="table-wrap"><table className="chain-table">
      <thead><tr><th>Punto</th><th>Pedido en</th><th>Lo que envió la entidad</th><th>Plazo que rige</th><th>Estado</th></tr></thead>
      <tbody>{chain.points.map((entry) => <tr key={entry.id}>
        <td><strong>{entry.numeral}.</strong> <span title={entry.text}>{entry.summary}</span></td>
        <td><span className="stack-sm">{entry.requested_in.map((step) => <span key={step.item_id} title={step.text || entry.text}
          className={step.item_id === entry.id ? '' : 'chain-reiterated'}>{pointLabel(step)}{step.item_id !== entry.id && ' (reitera)'}</span>)}</span></td>
        <td>{entry.received.length ? <span className="stack-sm">{entry.received.map((received, index) => <span key={index} title={received.name}>
          <a href={`#/recibida/${received.letter_id}`} className="mono">{received.file_code}</a>{' '}
          <em>{received.relation_type ? RELATION_TYPES[received.relation_type].label : ''}{received.state === 'propuesta' ? ' · propuesta' : ''}</em>
          {received.late_days ? <em className="danger-text"> · fuera de plazo ({received.late_days} d.h.)</em> : null}
        </span>)}</span> : <span className="muted">—</span>}</td>
        <td>{entry.due ? <>{displayDate(entry.due)} <Badge value={entry.deadline} /></> : <span className="muted">Sin notificar</span>}
          <span className="muted block">de {entry.due_letter}</span>
          {entry.extension_pending && <span className="warning-text block">Ampliación pedida · por responder</span>}</td>
        <td><span className={`badge badge-${STATUS[entry.status].tone}`} title={STATUS[entry.status].hint}><span />{STATUS[entry.status].label}</span></td>
      </tr>)}</tbody>
    </table></div>
    <p className="muted chain-note">«Con documentos · por evaluar» no significa que el punto esté completo: varios documentos parciales pueden
      completarlo, y eso lo decide la evaluación del punto.</p>
  </section>;
}

/** Emparejar los puntos de un reiterativo con los del oficio que reitera. Cambiar uno ya guardado pide motivo. */
export function PairingDialog({ api, base, letterId, close, onSaved }: {
  api: Client; base: string; letterId: string; close: () => void; onSaved: (message: string) => void;
}) {
  const [data, setData] = useState<Pairing>();
  const [choices, setChoices] = useState<Record<string, string | null>>({});
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<Pairing>(`${base}/correspondence/${letterId}/pairing`).then((result) => {
      setData(result);
      setChoices(Object.fromEntries(result.points.map((entry) => [entry.id, entry.reiterates_item_id || entry.proposed_item_id])));
    }).catch((reason: Error) => setError(reason.message));
  }, [api, base, letterId]);
  if (!data) return <Modal title="Emparejar puntos" close={close}><div className="modal-body">{error ? <Message value={error} /> : 'Cargando…'}</div></Modal>;
  const corrected = data.points.some((entry) => entry.reiterates_item_id && choices[entry.id] !== entry.reiterates_item_id);
  async function save() {
    setBusy(true); setError('');
    try {
      await api(`${base}/correspondence/${letterId}/pairing`, json('PUT', {
        pairs: data!.points.map((entry) => ({ item_id: entry.id, reiterates_item_id: choices[entry.id] || null })), reason }));
      onSaved('Se guardó el emparejamiento de los puntos.');
    } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
  }
  return <Modal size="wide" title={`Emparejar puntos de ${data.letter.paper_code}`} close={close}>
    <div className="modal-body">
      {!data.reiterated.length ? <Message value="Este oficio no figura como reiterativo de otro. Indíquelo en «Corregir datos» → Documentos relacionados (reitera)." />
        : <p className="muted">Reitera a {data.reiterated.map((entry) => entry.paper_code).join(', ')}. Elija qué punto repite cada uno; un reiterativo
          puede usar otra numeración («1. En el punto 22…»). Las propuestas salen del texto o del mismo numeral: revíselas.</p>}
      <table className="pairing-table"><thead><tr><th>Punto del reiterativo</th><th>Reitera el punto</th></tr></thead>
        <tbody>{data.points.map((entry) => <tr key={entry.id}>
          <td><strong>{entry.numeral}.</strong> <span className="pre-line">{entry.text}</span></td>
          <td><ReiteratesSelect value={choices[entry.id]} candidates={data.candidates}
            proposed={!entry.reiterates_item_id && choices[entry.id] === entry.proposed_item_id}
            onChange={(value) => setChoices((current) => ({ ...current, [entry.id]: value }))} /></td>
        </tr>)}</tbody></table>
      {corrected && <label className="field"><span>Motivo de la corrección (cambia un emparejamiento ya guardado)</span>
        <textarea rows={2} value={reason} minLength={5} maxLength={1000} onChange={(event) => setReason(event.target.value)} /></label>}
      {error && <Message value={error} />}
    </div>
    <footer className="form-actions"><span className="spacer" />
      <button className="button secondary" onClick={close}>Cancelar</button>
      <button className="button primary" disabled={busy || !data.reiterated.length || (corrected && reason.trim().length < 5)} onClick={save}>
        {busy ? 'Guardando…' : 'Guardar emparejamiento'}</button></footer>
  </Modal>;
}
