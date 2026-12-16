import { Check, ChevronRight, CornerDownRight, Download, Eraser, ExternalLink, FileText, Folder, FolderUp, Link2, Loader2, Paperclip, Pencil, Plus, RefreshCw, Scissors, Sparkles, Square, Trash2, Undo2, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { AnnexFile, AnnexPanel, AnnexRelation, AnnexRelationType, Client, FileFetcher, ReadingParts, Receipt } from './api';
import { json, withRetry } from './api';
import { fileSize } from './incoming';
import { Message, Modal, displayDate } from './ui';
import { openInNewTab } from './viewer';

export const RELATION_TYPES: Record<AnnexRelationType, { label: string; hint: string }> = {
  DIRECTA: { label: 'Directa', hint: 'Es lo que el punto pide' },
  PARCIAL: { label: 'Parcial', hint: 'Atiende solo una parte del punto' },
  COMPLEMENTARIA: { label: 'Complementaria', hint: 'Sustenta o amplía lo pedido' },
  REFERENCIAL: { label: 'Referencial', hint: 'Solo menciona el tema' },
  NO_DETERMINADA: { label: 'No determinada', hint: 'No se puede ubicar en un punto' },
};
const STATES = { propuesta: 'Propuesta de la IA', confirmada: 'Confirmada', rechazada: 'Rechazada' };
type Filter = 'todos' | 'sin' | 'propuestas' | 'confirmados' | 'no_determinados';
const PARALLEL = 3;  // anexos que la IA lee a la vez

const folderOf = (file: AnnexFile) => file.path.includes('/') ? file.path.slice(0, file.path.lastIndexOf('/')) : '';
const live = (file: AnnexFile) => file.relations.filter((relation) => relation.state !== 'rechazada');

const ownData = (file: AnnexFile) => file.main ? '' : [[file.kind, file.doc_number].filter(Boolean).join(' '), file.doc_date && displayDate(file.doc_date),
  file.issuer, file.period && `Periodo: ${file.period}`].filter(Boolean).join(' · ');

function matches(file: AnnexFile, filter: Filter, text: string) {
  const relations = live(file);
  const ok = filter === 'todos' || (filter === 'sin' && !relations.length && !file.main && !file.complements)
    || (filter === 'propuestas' && relations.some((relation) => relation.state === 'propuesta'))
    || (filter === 'confirmados' && relations.some((relation) => relation.state === 'confirmada'))
    || (filter === 'no_determinados' && relations.some((relation) => relation.relation_type === 'NO_DETERMINADA'));
  const needle = text.trim().toLowerCase();
  return ok && (!needle || `${file.paper_code} ${file.path} ${file.description || ''} ${ownData(file)}`.toLowerCase().includes(needle));
}

/**
 * Anexos de un documento recibido: el árbol de carpetas con que llegó y a qué punto del requerimiento responde cada archivo.
 * La IA propone (lectura escalonada) y el auditor confirma, rechaza o relaciona a mano.
 */
export function AnnexDialog({ api, base, fetchFile, letterId, receipt, readOnly, corrector = false, close }: {
  api: Client; base: string; fetchFile: FileFetcher; letterId: string; receipt?: Receipt; readOnly: boolean;
  /** Jefatura, supervisión o administración: retiran o reemplazan archivos y cambian relaciones confirmadas. */
  corrector?: boolean; close: () => void;
}) {
  const path = `${base}/correspondence/${letterId}/annexes`;
  const [panel, setPanel] = useState<AnnexPanel>();
  const [error, setError] = useState('');
  const [view, setView] = useState<'archivos' | 'puntos'>('archivos');
  const [filter, setFilter] = useState<Filter>('todos');
  const [text, setText] = useState('');
  const [progress, setProgress] = useState<{ done: number; total: number; cost: number; current: string }>();
  const [uploading, setUploading] = useState('');
  const [notice, setNotice] = useState('');
  const [failed, setFailed] = useState<File[]>([]);
  const stop = useRef(false);
  const load = () => api<AnnexPanel>(path).then(setPanel).catch((reason: Error) => setError(reason.message));
  useEffect(() => { load(); }, [path]);  // eslint-disable-line react-hooks/exhaustive-deps

  const points = useMemo(() => new Map((panel?.requests || []).flatMap((request) => request.items.map((item) =>
    [item.id, { ...item, code: request.code }] as const))), [panel]);
  if (!panel) return <Modal size="wide" title="Anexos" close={close}><div className="modal-body analyzing">
    {error ? <Message value={error} /> : <><Loader2 className="spin" size={26} /><span>Cargando anexos…</span></>}</div></Modal>;

  const files = panel.files;
  const replace = (file: AnnexFile) => setPanel((current) => current && { ...current, files: current.files.map((entry) => entry.document_id === file.document_id ? file : entry) });
  const pending = files.filter((file) => !file.main && !live(file).length && !file.complements);
  const incomplete = files.filter((file) => !file.main && file.relations.length > 0 && !file.kind);
  const proposals = files.flatMap((file) => file.relations.filter((relation) => relation.state === 'propuesta'));
  const sure = proposals.filter((relation) => relation.confidence === 'alta' && relation.relation_type !== 'NO_DETERMINADA');
  const confirmed = files.filter((file) => file.relations.some((relation) => relation.state === 'confirmada')).length;
  const canRelate = !readOnly && !panel.letter.annulled && panel.requests.some((request) => request.items.length);
  const canEdit = !readOnly && !panel.letter.annulled;

  /** Sube archivos o una carpeta completa, uno por uno; lo que ya estaba no se duplica (solo recupera su carpeta). */
  async function addFiles(list: FileList | File[] | null) {
    if (!list?.length) return;
    const chosen = Array.from(list).filter((file) => !file.name.startsWith('.') && !['desktop.ini', 'thumbs.db'].includes(file.name.toLowerCase()))
      .sort((a, b) => (a.webkitRelativePath || a.name).localeCompare(b.webkitRelativePath || b.name, 'es', { numeric: true }));
    const count = { agregado: 0, ruta_actualizada: 0, ya_estaba: 0 } as Record<string, number>;
    const problems: string[] = [];
    const retry: File[] = [];
    setError(''); setNotice(''); setFailed([]);
    for (const [index, file] of chosen.entries()) {
      setUploading(`Subiendo ${index + 1} de ${chosen.length}: ${file.webkitRelativePath || file.name}`);
      try {
        const body = new FormData(); body.append('file', file); body.append('path', file.webkitRelativePath || file.name);
        if (receipt) body.append('receipt_id', receipt.id);  // la recepción elegida; si no, la más reciente
        const result = await withRetry(() => api<{ status: string }>(`${path}/files`, { method: 'POST', body }));
        count[result.status] = (count[result.status] || 0) + 1;
      } catch (reason) { problems.push(`${file.name}: ${(reason as Error).message}`); retry.push(file); }
    }
    setUploading(''); setFailed(retry);
    setNotice([count.agregado && `${count.agregado} archivo(s) agregados con código nuevo`,
      count.ruta_actualizada && `${count.ruta_actualizada} ya estaban y recuperaron su carpeta`,
      count.ya_estaba && `${count.ya_estaba} ya estaban sin cambios`].filter(Boolean).join(' · ') + '.');
    if (problems.length) setError(`No se subieron ${problems.length} archivo(s). ${problems.slice(0, 3).join(' · ')}`);
    await load();
  }
  async function fileAction(action: () => Promise<{ paper_code?: string; before?: string }>, message: (result: { paper_code?: string; before?: string }) => string) {
    setError(''); setNotice('');
    try { const result = await action(); setNotice(message(result)); await load(); }
    catch (reason) { setError((reason as Error).message); }
  }

  /** Lee los anexos con la IA. onlyData: completa su descripción, tipo, fecha y periodo sin cambiar relaciones. */
  async function classifyAll(onlyData = false) {
    const queue = onlyData ? [...incomplete] : [...pending];
    if (!queue.length) return;
    if (!confirm((onlyData ? 'Se completarán la descripción, el tipo, la fecha, el emisor y el periodo de cada archivo para el índice. '
      + 'Las relaciones con los puntos no cambian.\n\n' : '') + `La IA (Claude Haiku) leerá el nombre, las carpetas y las primeras páginas de ${queue.length} anexo(s).\n`
      + `Costo aproximado: US$ ${(queue.length * 0.001).toFixed(3)}. ¿Continuar?`)) return;
    stop.current = false; setError('');
    let done = 0, cost = 0;
    const problems: string[] = [];
    setProgress({ done, total: queue.length, cost, current: '' });
    const worker = async () => {
      while (queue.length && !stop.current) {
        const file = queue.shift()!;
        setProgress((current) => current && { ...current, current: file.name });
        try {
          const result = await api<{ file: AnnexFile; cost_usd: number }>(`${path}/${file.document_id}/classify${onlyData ? '?solo_datos=true' : ''}`, { method: 'POST' });
          replace(result.file); cost += result.cost_usd || 0;
        } catch (reason) { problems.push(`${file.paper_code || file.name}: ${(reason as Error).message}`); }
        done += 1;
        setProgress((current) => current && { ...current, done, cost });
      }
    };
    await Promise.all(Array.from({ length: PARALLEL }, worker));
    setProgress(undefined);
    if (problems.length) setError(`No se pudieron leer ${problems.length} anexo(s). ${problems.slice(0, 3).join(' · ')}`);
  }
  async function clearAll() {
    const all = files.flatMap((file) => file.relations);
    const sureCount = all.filter((relation) => relation.state === 'confirmada').length;
    if (!all.length || !confirm(`¿Está seguro de quitar todas las relaciones de ${panel!.letter.paper_code} con los puntos?\n\n`
      + `Se quitarán ${all.length} relación(es), de ellas ${sureCount} confirmada(s). Los archivos no se borran; `
      + 'queda constancia en la bitácora. Esta acción no se puede deshacer.')) return;
    setError(''); setNotice('');
    try {
      const result = await api<{ removed: number; confirmed: number }>(`${path}/relations/clear`, { method: 'POST' });
      setNotice(`Se quitaron ${result.removed} relación(es) (${result.confirmed} confirmada(s)).`); await load();
    } catch (reason) { setError((reason as Error).message); }
  }
  async function review(relations: AnnexRelation[], state: AnnexRelation['state']) {
    if (!relations.length) return;
    setError('');
    try { await api(`${path}/review`, json('POST', { ids: relations.map((relation) => relation.id), state })); await load(); }
    catch (reason) { setError((reason as Error).message); }
  }

  const shown = files.filter((file) => matches(file, filter, text));
  const folders = new Map<string, AnnexFile[]>();
  shown.forEach((file) => folders.set(folderOf(file), [...(folders.get(folderOf(file)) || []), file]));

  return <Modal size="wide" title={`Anexos de ${panel.letter.paper_code} · ${[panel.letter.kind, panel.letter.number].filter(Boolean).join(' ')}`} close={close}>
    <div className="modal-body annex-panel">
      <p className="muted annex-subject">{panel.letter.subject}</p>
      <div className="annex-summary">
        <span><strong>{files.length}</strong> archivos</span>
        <span><strong>{confirmed}</strong> con relación confirmada</span>
        <span><strong>{proposals.length}</strong> propuestas por revisar</span>
        <span><strong>{pending.length}</strong> sin relacionar</span>
        <span className="muted">Responde a: {panel.requests.length ? panel.requests.map((request) => `${request.code} (${request.items.length} puntos)`).join(', ') : 'ningún requerimiento con puntos'}</span>
      </div>
      {!panel.requests.length && <Message kind="info" value="Este documento no está vinculado como «Responde a» de un oficio con puntos. Vincúlelo desde su ficha («Corregir datos») para relacionar los anexos." />}
      {error && <Message value={error} />}
      {notice && <Message kind="info" value={notice} />}

      {canEdit && <div className="annex-toolbar">
        {uploading ? <p className="annex-progress"><Loader2 className="spin" size={15} /> {uploading}</p> : <>
          <label className="button secondary compact"><Paperclip size={15} />Agregar archivos
            <input type="file" multiple hidden onChange={(event) => { addFiles(event.target.files); event.target.value = ''; }} /></label>
          <label className="button secondary compact"><FolderUp size={15} />Agregar carpeta
            <input type="file" multiple hidden {...{ webkitdirectory: '' }} onChange={(event) => { addFiles(event.target.files); event.target.value = ''; }} /></label>
          {failed.length > 0 && <button className="button primary compact" onClick={() => addFiles(failed)}>
            <RefreshCw size={15} />Reintentar los {failed.length} que fallaron</button>}
          <span className="muted annex-hint">{receipt ? `Se agregan a la recepción del ${displayDate(receipt.received)}${receipt.channel ? ` (${receipt.channel})` : ''}. ` : ''}Los nuevos toman el siguiente código. Si vuelve a subir una carpeta, lo que ya estaba no se duplica: solo recupera su ruta.</span>
        </>}
      </div>}

      {canRelate && !uploading && <div className="annex-toolbar">
        {progress ? <div className="annex-progress-bar">
          <Loader2 className="spin" size={16} /><span>Leyendo con IA {progress.done} de {progress.total}{progress.current && `: ${progress.current}`} · US$ {progress.cost.toFixed(3)}</span>
          <progress max={progress.total} value={progress.done} />
          <button className="button secondary compact" onClick={() => { stop.current = true; }}><Square size={13} />Detener</button>
        </div> : <>
          {panel.ai && pending.length > 0 && <button className="button primary compact" onClick={() => classifyAll()}>
            <Sparkles size={15} />Relacionar con IA ({pending.length} sin relacionar · aprox. US$ {panel.estimate.usd.toFixed(3)})</button>}
          {panel.ai && incomplete.length > 0 && <button className="button secondary compact" onClick={() => classifyAll(true)}
            title="Descripción, tipo, fecha, emisor y periodo propios de cada archivo, para el índice documental. No cambia las relaciones.">
            <FileText size={15} />Completar datos del índice ({incomplete.length} · aprox. US$ {panel.incomplete.usd.toFixed(3)})</button>}
          {sure.length > 0 && <button className="button secondary compact" onClick={() => review(sure, 'confirmada')}>
            <Check size={15} />Confirmar las {sure.length} propuestas de confianza alta</button>}
          {files.some((file) => file.relations.length) && (corrector || !files.some((file) => file.relations.some((relation) => relation.state === 'confirmada')))
            && <button className="button secondary compact danger-text annex-clear" onClick={clearAll}><Eraser size={15} />Quitar todas las relaciones</button>}
        </>}
      </div>}

      <div className="annex-filters">
        <div className="segmented">
          <button className={view === 'archivos' ? 'active' : ''} onClick={() => setView('archivos')}>Por carpeta y archivo</button>
          <button className={view === 'puntos' ? 'active' : ''} onClick={() => setView('puntos')}>Por punto del requerimiento</button>
        </div>
        {view === 'archivos' && <>
          <input className="annex-search" placeholder="Buscar por código, carpeta, nombre o descripción" value={text} onChange={(event) => setText(event.target.value)} />
          <select value={filter} onChange={(event) => setFilter(event.target.value as Filter)} aria-label="Filtrar">
            <option value="todos">Todos</option><option value="sin">Sin relacionar</option><option value="propuestas">Propuestas por revisar</option>
            <option value="confirmados">Confirmados</option><option value="no_determinados">No determinados</option></select>
        </>}
      </div>

      {view === 'archivos' ? <div className="annex-tree">
        {[...folders.entries()].map(([folder, entries]) => <details key={folder || '_'} open={folders.size <= 12}>
          <summary>{folder ? <><Folder size={15} /><span className="folder-path">{folder.split('/').join(' / ')}</span></> : <><FileText size={15} /><span>Archivos sin carpeta</span></>}
            <span className="muted">({entries.length})</span></summary>
          {entries.map((file) => <FileRow key={file.document_id} file={file} tools={{ api, base, fetchFile }} panel={panel} points={points} canRelate={canRelate} canEdit={canEdit && !uploading} corrector={corrector}
            replace={(upload) => fileAction(() => {
              const body = new FormData(); body.append('file', upload);
              return api(`${path}/${file.occurrence_id}/replace`, { method: 'POST', body });
            }, (result) => `Se reemplazó el archivo: ${result.paper_code} ahora es «${upload.name}».`)}
            complement={(target) => fileAction(() => api(`${path}/${file.occurrence_id}/complements`, json('PUT', { target_id: target })),
              () => target ? `${file.paper_code} queda como ampliación de ${files.find((entry) => entry.occurrence_id === target)?.paper_code}.`
                : `Se quitó el vínculo de ${file.paper_code}.`)}
            retire={() => confirm(`¿Retirar ${file.paper_code} «${file.name}»? Su código quedará libre para el siguiente archivo.`)
              && fileAction(() => api(`${path}/${file.occurrence_id}/retire`, { method: 'POST' }), (result) => `Se retiró ${result.paper_code}.`)}
            open={() => openInNewTab(fetchFile, base, file.document_id).catch((reason: Error) => setError(reason.message))}
            review={review} add={async (body) => {
              setError('');
              try { await api(`${path}/${file.document_id}/relations`, json('POST', body)); await load(); }
              catch (reason) { setError((reason as Error).message); }
            }} edit={async (relation, body) => {
              setError('');
              try { await api(`${path}/relations/${relation.id}`, json('PUT', body)); await load(); }
              catch (reason) { setError((reason as Error).message); }
            }} />)}
        </details>)}
        {!shown.length && <p className="muted">No hay archivos con ese filtro.</p>}
      </div> : <ByPoint panel={panel} open={(id) => openInNewTab(fetchFile, base, id).catch((reason: Error) => setError(reason.message))} />}
    </div>
    <footer className="form-actions"><span className="spacer" /><button className="button secondary" onClick={close}>Cerrar</button></footer>
  </Modal>;
}

type Points = Map<string, { id: string; numeral: string; summary: string; text: string; code: string }>;

function FileRow({ file, tools, panel, points, canRelate, canEdit, corrector, replace, retire, complement, open, review, add, edit }: {
  file: AnnexFile; tools: PartTools; panel: AnnexPanel; points: Points; canRelate: boolean; canEdit: boolean; corrector: boolean; open: () => void;
  replace: (upload: File) => void; retire: () => void; complement: (target: string | null) => void;
  review: (relations: AnnexRelation[], state: AnnexRelation['state']) => void;
  add: (body: RelationBody) => Promise<void>;
  edit: (relation: AnnexRelation, body: RelationBody) => Promise<void>;
}) {
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<AnnexRelation>();
  const [linking, setLinking] = useState(false);
  const others = panel.files.filter((entry) => entry.occurrence_id !== file.occurrence_id && entry.paper_code);
  return <div className={`annex-row${file.main ? ' main' : ''}`}>
    <span className="mono annex-code">{file.paper_code || '—'}</span>
    <div className="annex-body">
      <button className="link-button annex-name" onClick={open} title="Abrir en pestaña nueva">{file.name}<ExternalLink size={12} /></button>
      <span className="muted annex-meta">{file.main ? 'Documento principal · ' : ''}{fileSize(file.size)}
        {file.status !== 'completo' && ` · lectura de texto: ${file.status}`}
        {canEdit && corrector && !file.main && <span className="annex-file-actions">
          <label className="link-button small-link" title="Cambiar por el archivo correcto (conserva el código)"><RefreshCw size={12} /> Reemplazar
            <input type="file" hidden onChange={(event) => { const upload = event.target.files?.[0]; event.target.value = ''; if (upload) replace(upload); }} /></label>
          <button className="link-button small-link danger-text" onClick={retire} title="Retirar el archivo (libera su código)"><Trash2 size={12} /> Retirar</button>
        </span>}</span>
      {ownData(file) && <span className="annex-description"><strong>{ownData(file)}</strong></span>}
      {file.description && <span className="annex-description">{file.description}</span>}
      {file.reading_parts && <ReadingPartsLine file={file} initial={file.reading_parts} tools={tools} />}
      <div className="annex-chips">
        {file.complements && <span className="annex-chip extends" title="Este anexo amplía o detalla ese archivo del mismo documento">
          <CornerDownRight size={12} />Amplía <strong>{file.complements.paper_code}</strong>
          {others.find((entry) => entry.occurrence_id === file.complements?.occurrence_id)?.main && <em>· documento principal</em>}
          {canEdit && <button aria-label="Quitar vínculo" title="Quitar vínculo" onClick={() => complement(null)}><X size={13} /></button>}
        </span>}
        {file.relations.map((relation) => {
        const point = relation.item_id ? points.get(relation.item_id) : undefined;
        const type = relation.relation_type ? RELATION_TYPES[relation.relation_type] : undefined;
        return <span key={relation.id} className={`annex-chip ${relation.state} ${relation.relation_type === 'NO_DETERMINADA' ? 'undetermined' : ''}`}
          title={`${STATES[relation.state]}${relation.confidence ? ` · confianza ${relation.confidence}` : ''}${relation.covers ? `\nCubre: ${relation.covers}` : ''}${relation.justification ? `\n${relation.justification}` : ''}${point ? `\n${point.numeral}. ${point.text}` : ''}`}>
          {relation.source === 'ia' && relation.state === 'propuesta' && <Sparkles size={12} />}
          {point ? <><strong>{point.code} · {point.numeral}</strong> {point.summary}</> : <strong>Sin punto</strong>}
          <em>{type?.label}{relation.confidence && relation.state === 'propuesta' ? ` · ${relation.confidence}` : ''}</em>
          {canRelate && relation.state === 'propuesta' && <>
            <button aria-label="Confirmar" title="Confirmar tal como está" onClick={() => review([relation], 'confirmada')}><Check size={13} /></button>
            <button aria-label="Rechazar" title="Rechazar" onClick={() => review([relation], 'rechazada')}><X size={13} /></button></>}
          {canRelate && (corrector || relation.state !== 'confirmada') && <button aria-label="Cambiar punto o tipo" title="Cambiar el punto o el tipo (Directa, Parcial…) y confirmar"
            onClick={() => { setAdding(false); setEditing(relation); }}><Pencil size={12} /></button>}
          {canRelate && relation.state === 'rechazada' || (canRelate && corrector && relation.state === 'confirmada') ? <button aria-label="Volver a revisar" title="Volver a propuesta" onClick={() => review([relation], 'propuesta')}><Undo2 size={13} /></button> : null}
        </span>;
      })}
        {canRelate && !adding && <button className="link-button small-link" onClick={() => { setEditing(undefined); setAdding(true); }}><Plus size={13} /> Punto</button>}
        {canEdit && !file.main && !linking && <button className="link-button small-link" title="Este anexo amplía o detalla otro archivo del mismo documento"
          onClick={() => setLinking(true)}><Link2 size={13} /> Relacionar con archivo</button>}
      </div>
      {linking && <div className="annex-add">
        <select defaultValue={file.complements?.occurrence_id || ''} aria-label="Archivo que amplía" onChange={(event) => {
          if (event.target.value) { complement(event.target.value); setLinking(false); } }}>
          <option value="">— Amplía o detalla a… —</option>
          {others.map((entry) => <option key={entry.occurrence_id} value={entry.occurrence_id}>
            {entry.paper_code} · {entry.main ? 'Documento principal · ' : ''}{entry.name}</option>)}
        </select>
        <button className="button secondary compact" onClick={() => setLinking(false)}>Cancelar</button>
      </div>}
      {adding && <RelationEditor panel={panel} label="Guardar" close={() => setAdding(false)} save={add} />}
      {editing && <RelationEditor panel={panel} relation={editing} label="Guardar y confirmar" close={() => setEditing(undefined)}
        save={async (body) => { await edit(editing, body); }} />}
    </div>
  </div>;
}

type RelationBody = { request_id: string; item_id: string | null; relation_type: AnnexRelationType; justification: string };

/** Elegir punto y tipo: para relacionar a mano o para corregir lo que propuso la IA (o lo ya confirmado). */
function RelationEditor({ panel, relation, label, close, save }: {
  panel: AnnexPanel; relation?: AnnexRelation; label: string; close: () => void; save: (body: RelationBody) => Promise<void>;
}) {
  const [choice, setChoice] = useState(relation ? `${relation.request_id}|${relation.item_id || ''}` : '');
  const [kind, setKind] = useState<AnnexRelationType>(relation?.relation_type && relation.relation_type !== 'NO_DETERMINADA'
    ? relation.relation_type : 'DIRECTA');
  const [busy, setBusy] = useState(false);
  const undetermined = choice.endsWith('|');
  return <div className="annex-add">
    {relation && <span className="muted">Corregir relación:</span>}
    <select value={choice} onChange={(event) => setChoice(event.target.value)} aria-label="Punto">
      <option value="">— Elija el punto —</option>
      {panel.requests.map((request) => <optgroup key={request.id} label={`${request.code} · ${request.label}`}>
        {request.items.map((item) => <option key={item.id} value={`${request.id}|${item.id}`}>{item.numeral}. {item.summary}</option>)}
        <option value={`${request.id}|`}>No determinada (sin punto)</option>
      </optgroup>)}
    </select>
    <select value={kind} disabled={undetermined} onChange={(event) => setKind(event.target.value as AnnexRelationType)} aria-label="Tipo de relación">
      {(Object.keys(RELATION_TYPES) as AnnexRelationType[]).filter((key) => key !== 'NO_DETERMINADA').map((key) =>
        <option key={key} value={key} title={RELATION_TYPES[key].hint}>{RELATION_TYPES[key].label} — {RELATION_TYPES[key].hint.toLowerCase()}</option>)}</select>
    <button className="button primary compact" disabled={!choice || busy} onClick={async () => {
      const [request, item] = choice.split('|');
      setBusy(true);
      try { await save({ request_id: request, item_id: item || null, relation_type: item ? kind : 'NO_DETERMINADA', justification: '' }); close(); }
      finally { setBusy(false); }
    }}>{label}</button>
    <button className="button secondary compact" onClick={close}>Cancelar</button>
  </div>;
}

/** Vista por punto: qué archivos responden a cada numeral, y cuáles no tienen ninguno. */
function ByPoint({ panel, open }: { panel: AnnexPanel; open: (documentId: string) => void }) {
  const byItem = new Map<string, { file: AnnexFile; relation: AnnexRelation }[]>();
  panel.files.forEach((file) => live(file).forEach((relation) => {
    const key = relation.item_id || `sin|${relation.request_id}`;
    byItem.set(key, [...(byItem.get(key) || []), { file, relation }]);
  }));
  return <div className="annex-points">{panel.requests.map((request) => <section key={request.id}>
    <h4>{request.code} · {request.label}</h4>
    {request.items.map((item) => {
      const entries = byItem.get(item.id) || [];
      return <details key={item.id} open={entries.length > 0 && entries.length <= 6}>
        <summary><ChevronRight size={14} /><strong>{item.numeral}.</strong> <span title={item.text}>{item.summary}</span>
          <span className={`annex-count ${entries.length ? '' : 'empty'}`}>{entries.length ? `${entries.length} archivo(s)` : 'Sin documentos'}</span></summary>
        <ul>{entries.map(({ file, relation }) => <li key={relation.id}>
          <span className="mono">{file.paper_code}</span>
          <button className="link-button" onClick={() => open(file.document_id)}>{file.path}</button>
          <em>{relation.relation_type ? RELATION_TYPES[relation.relation_type].label : ''} · {STATES[relation.state].toLowerCase()}</em>
        </li>)}</ul>
      </details>;
    })}
    {(byItem.get(`sin|${request.id}`) || []).length > 0 && <p className="muted">No determinados: {(byItem.get(`sin|${request.id}`) || []).length} archivo(s).</p>}
  </section>)}</div>;
}

type PartTools = { api: Client; base: string; fetchFile: FileFetcher };

/** Partes para lectura de un PDF grande: el original queda intacto; estas copias por páginas son las que lee una IA. */
function ReadingPartsLine({ file, initial, tools }: { file: AnnexFile; initial: ReadingParts; tools: PartTools }) {
  const [state, setState] = useState<ReadingParts>(initial);
  const [error, setError] = useState('');
  const path = `${tools.base}/documents/${file.document_id}/reading-parts`;
  useEffect(() => {
    if (state.state !== 'pendiente' && state.state !== 'generando') return;
    const timer = setTimeout(() => tools.api<ReadingParts>(path).then(setState).catch((reason: Error) => setError(reason.message)),
      state.state === 'pendiente' ? 300 : 5000);
    return () => clearTimeout(timer);
  }, [state, path, tools]);
  async function save(n: number, first: number, last: number) {
    setError('');
    try {
      const url = URL.createObjectURL(await tools.fetchFile(`${path}/${n}`));
      const link = document.createElement('a');
      const stem = `${file.paper_code ? `${file.paper_code} - ` : ''}${file.name.replace(/\.pdf$/i, '')}`;
      link.href = url; link.download = `${stem}_parte-${n}-de-${state.parts?.length}_pags-${first}-${last}.pdf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60 * 1000);
    } catch (reason) { setError((reason as Error).message); }
  }
  return <div className="annex-parts">
    <Scissors size={13} /><strong>Partes para lectura</strong>
    {state.state === 'listo' && state.parts ? <>
      <span className="muted">({state.pages} págs.; el original no cambia)</span>
      {state.parts.map((part) => <button key={part.n} className="link-button small-link" title="Descargar esta parte"
        onClick={() => save(part.n, part.first, part.last)}>
        <Download size={12} /> Parte {part.n} · págs. {part.first}–{part.last} · {fileSize(part.size)}</button>)}
    </> : state.state === 'error' ? <>
      <span className="danger-text">No se pudo dividir: {state.detail}</span>
      <button className="link-button small-link" onClick={() => tools.api<ReadingParts>(`${path}/retry`, { method: 'POST' }).then(setState)
        .catch((reason: Error) => setError(reason.message))}>Reintentar</button>
    </> : <span className="muted"><Loader2 size={12} className="spin" /> Preparando partes de menos de 200 MB… (puede tardar unos minutos)</span>}
    {error && <span className="danger-text">{error}</span>}
  </div>;
}
