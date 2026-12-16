import { AlertTriangle, CalendarDays, CheckCircle2, ListChecks, MessageSquare, PencilLine, Percent, Plus, Trash2, Undo2, User } from 'lucide-react';
import { useCallback, useState } from 'react';
import type { Board, BoardEntry, BoardMeeting, BoardPart, BoardPerson, BoardStatus, BoardSummary, BoardTask } from './api';
import { json } from './api';
import type { PageContext } from './pages';
import { Empty, Field, Form, Heading, Message, Modal, Remote, Table, displayDate, nullable, value } from './ui';

const COLUMNS: { key: BoardStatus; title: string; text: string }[] = [
  { key: 'por_iniciar', title: 'Por iniciar', text: 'Sin registros' },
  { key: 'en_proceso', title: 'En proceso', text: 'Con avances' },
  { key: 'en_revision', title: 'En revisión', text: 'Al 100 %, espera conformidad' },
  { key: 'observada', title: 'Con observaciones', text: 'Devuelta para ajustes' },
  { key: 'terminada', title: 'Terminada', text: 'Con conformidad' },
];
const STATUS = Object.fromEntries(COLUMNS.map((column) => [column.key, column.title])) as Record<BoardStatus, string>;
const ROLES: Record<string, string> = { supervisor: 'Supervisor', jefe: 'Jefe de comisión', integrante: 'Integrante' };
const KINDS: Record<BoardEntry['kind'], string> = {
  avance: 'Avance', comentario: 'Revisión de pares', observacion: 'Observación de la jefatura', conformidad: 'Conformidad', reprogramacion: 'Cambio de fechas',
};
const ALERTS = { vencida: 'Vencida', atrasada: 'Atrasada' };
const percent = (amount: number) => `${amount.toLocaleString('es-PE', { maximumFractionDigits: 1 })} %`;
const range = (start: string | null, end: string | null) => start ? `${displayDate(start, true)} – ${displayDate(end, true)}` : 'Sin fechas';

type Actions = Pick<PageContext, 'api' | 'base'>;

function Bar({ progress, expected, label }: { progress: number; expected?: number; label: string }) {
  return <div className="board-bar" role="img" aria-label={`${label}: ${percent(progress)}${expected ? `, esperado ${percent(expected)}` : ''}`}>
    <span style={{ width: `${Math.min(100, progress)}%` }} />
    {Boolean(expected) && <i style={{ left: `${Math.min(99.4, expected!)}%` }} title={`Esperado a hoy: ${percent(expected!)}`} />}
  </div>;
}

function Tag({ tone, children }: { tone: string; children: React.ReactNode }) {
  return <span className={`badge badge-${tone}`}><span />{children}</span>;
}

function PersonSelect({ name, people, initial, former }: { name: string; people: BoardPerson[]; initial?: string | null; former?: string | null }) {
  const known = people.some((person) => person.id === initial);
  return <select name={name} defaultValue={initial || ''}><option value="">Sin asignar</option>
    {initial && !known && <option value={initial}>{former || 'Persona'} (ya no está en la comisión)</option>}
    {people.map((person) => <option key={person.id} value={person.id}>{person.name} · {ROLES[person.role]}</option>)}</select>;
}

// --- Organización del tablero (jefatura) ---------------------------------------------------------
function PartForm({ api, base, board, part, close, done }: Actions & { board: Board; part?: BoardPart; close: () => void; done: () => void }) {
  const [start, setStart] = useState(part?.start || '');
  const [end, setEnd] = useState(part?.end || '');
  const moved = Boolean(part?.start) && (start !== part?.start || end !== part?.end);
  return <Modal title={part ? 'Asignar y programar la parte' : 'Agregar parte'} close={close}><Form close={close} onSave={async (form) => {
    await api(part ? `${base}/board/parts/${part.id}` : `${base}/board/${board.summary.stage}/parts`, json(part ? 'PUT' : 'POST', {
      title: value(form, 'title'), responsible_id: nullable(form, 'responsible_id'), start: start || null, end: end || null, reason: value(form, 'reason'),
    }));
    done();
  }}>
    <Field label="Parte del entregable"><input name="title" required minLength={3} maxLength={300} defaultValue={part?.title} /></Field>
    <Field label="Responsable (registra el porcentaje de avance)"><PersonSelect name="responsible_id" people={board.commission} initial={part?.responsible_id} former={part?.responsible} /></Field>
    <div className="form-grid"><Field label="Fecha inicial"><input type="date" value={start} required={Boolean(end)} onChange={(event) => setStart(event.target.value)} /></Field>
      <Field label="Fecha final"><input type="date" value={end} min={start || undefined} required={Boolean(start)} onChange={(event) => setEnd(event.target.value)} /></Field></div>
    {moved && <Field label="Motivo del cambio de fechas (queda en el historial)"><textarea name="reason" rows={2} required minLength={5} maxLength={1000} /></Field>}
    {!part && <p className="muted">La parte entra con peso 0 %. Después use «Pesos» para que el total vuelva a sumar 100 %.</p>}
  </Form></Modal>;
}

function WeightsForm({ api, base, board, close, done }: Actions & { board: Board; close: () => void; done: () => void }) {
  const [weights, setWeights] = useState<Record<string, string>>(() => Object.fromEntries(board.parts.map((part) => [part.id, String(part.weight)])));
  const total = Object.values(weights).reduce((sum, weight) => sum + (Number(weight) || 0), 0);
  return <Modal title={`Pesos del ${board.summary.deliverable}`} close={close}><Form close={close} onSave={async () => {
    if (Math.abs(total - 100) > 0.001) throw new Error(`Los pesos deben sumar 100 %: ahora suman ${percent(total)}.`);
    await api(`${base}/board/${board.summary.stage}/weights`, json('PUT', { weights: board.parts.map((part) => ({ id: part.id, weight: Number(weights[part.id]) || 0 })) }));
    done();
  }}>
    <p className="muted">Cuánto vale cada parte dentro del entregable. Juntas deben sumar 100 %.</p>
    <div className="board-weights">{board.parts.map((part) => <label key={part.id}><span>{part.title}</span>
      <input type="number" min={0} max={100} step={0.5} required value={weights[part.id]} onChange={(event) => setWeights({ ...weights, [part.id]: event.target.value })} /></label>)}
      <p className={Math.abs(total - 100) > 0.001 ? 'text-danger' : ''}><span>Total</span><strong>{percent(total)}</strong></p></div>
  </Form></Modal>;
}

function TaskForm({ api, base, board, part, task, close, done }: Actions & { board: Board; part: BoardPart; task?: BoardTask; close: () => void; done: () => void }) {
  return <Form close={close} label={task ? 'Guardar tarea' : 'Agregar tarea'} onSave={async (form) => {
    await api(task ? `${base}/board/tasks/${task.id}` : `${base}/board/parts/${part.id}/tasks`, json(task ? 'PUT' : 'POST', {
      title: value(form, 'task'), assignee_id: nullable(form, 'assignee_id'), start: nullable(form, 'start'), end: nullable(form, 'end'),
    }));
    done();
  }}>
    <Field label="Tarea"><input name="task" required minLength={3} maxLength={500} defaultValue={task?.title} /></Field>
    <Field label="Persona encargada"><PersonSelect name="assignee_id" people={board.commission} initial={task?.assignee_id} former={task?.assignee} /></Field>
    <div className="form-grid"><Field label="Fecha inicial"><input type="date" name="start" defaultValue={task?.start || ''} /></Field>
      <Field label="Fecha final"><input type="date" name="end" defaultValue={task?.end || ''} /></Field></div>
  </Form>;
}

// --- Detalle de una parte ------------------------------------------------------------------------
function ReportForm({ api, base, board, part, done }: Actions & { board: Board; part: BoardPart; done: () => void }) {
  const [sequence, setSequence] = useState(0);
  const [progress, setProgress] = useState(String(part.progress));
  return <section className="board-section"><h3>Registro del día</h3>
    <Form key={sequence} label="Registrar" onSave={async (form) => {
      await api(`${base}/board/parts/${part.id}/entries`, json('POST', {
        day: value(form, 'day'), text: value(form, 'text'), limitation: value(form, 'limitation'), ...(part.is_responsible ? { progress: Number(progress) } : {}),
      }));
      setSequence(sequence + 1); done();
    }}>
      <div className="form-grid"><Field label="Fecha"><input type="date" name="day" required max={board.today} defaultValue={board.today} /></Field>
        {part.is_responsible && <Field label="Avance total de la parte (%)"><input type="number" min={0} max={100} required value={progress} onChange={(event) => setProgress(event.target.value)} /></Field>}</div>
      <Field label="Actividades realizadas"><textarea name="text" rows={3} required minLength={3} maxLength={4000} /></Field>
      <Field label="Limitación (si la hay)"><textarea name="limitation" rows={2} maxLength={3000} placeholder="Qué impide avanzar y qué necesita" /></Field>
      {!part.is_responsible && <p className="muted">El porcentaje de la parte lo registra {part.responsible || 'la persona responsable'}.</p>}
    </Form></section>;
}

function EntryCard({ entry, children, context }: { entry: BoardEntry; children?: React.ReactNode; context?: boolean }) {
  return <li className={`board-entry entry-${entry.kind}`}>
    <p className="board-entry-head"><strong>{entry.author || 'Persona'}</strong>
      <span>{context ? `${entry.deliverable} · ${entry.part}` : `${KINDS[entry.kind]} · ${displayDate(entry.day)}`}</span>
      {entry.progress != null && <b>{percent(entry.progress)}</b>}</p>
    <p className="board-text">{entry.text}</p>
    {entry.limitation && <p className="board-limitation"><AlertTriangle size={15} /><span><strong>Limitación: </strong>{entry.limitation}</span></p>}
    {entry.resolved_at && <p className="board-text"><strong>{entry.kind === 'comentario' ? 'Atención' : 'Decisión'} de {entry.resolved_by}: </strong>{entry.resolution}</p>}
    {children}
  </li>;
}

/** Decisión sobre una limitación o atención de un comentario de pares. */
function Resolve({ api, base, entry, done }: Actions & { entry: BoardEntry; done: () => void }) {
  const [open, setOpen] = useState(false);
  const comment = entry.kind === 'comentario';
  if (!open) return <button className="button secondary compact" onClick={() => setOpen(true)}><CheckCircle2 size={15} />{comment ? 'Marcar como atendido' : 'Registrar decisión'}</button>;
  return <Form close={() => setOpen(false)} label={comment ? 'Guardar atención' : 'Guardar decisión'} onSave={async (form) => {
    await api(`${base}/board/entries/${entry.id}/resolve`, json('POST', { text: value(form, 'text') })); done();
  }}><Field label={comment ? 'Cómo se atendió' : 'Decisión tomada'}><textarea name="text" rows={2} required minLength={3} maxLength={3000} /></Field></Form>;
}

function PartDetail({ api, base, board, part, close, refresh, edit }: Actions & { board: Board; part: BoardPart; close: () => void; refresh: () => void; edit: () => void }) {
  const [version, setVersion] = useState(0);
  const [task, setTask] = useState<string>();
  const [panel, setPanel] = useState<'observe' | 'comment'>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const organizes = board.can_manage || part.is_responsible;
  const done = () => { setTask(undefined); setPanel(undefined); setVersion((current) => current + 1); refresh(); };
  async function act(path: string, body: unknown = {}) {
    setBusy(true); setError('');
    try { await api(`${base}/board/${path}`, json('POST', body)); done(); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  }
  return <Modal title={part.title} close={close} size="wide">
    <div className="board-detail">
      <section className="board-section">
        <dl className="board-facts">
          <div><dt>Estado</dt><dd>{STATUS[part.status]}{part.alert && <> <Tag tone="rose">{ALERTS[part.alert]}</Tag></>}</dd></div>
          <div><dt>Responsable</dt><dd>{part.responsible || 'Sin asignar'}{part.responsible_left && <span className="text-danger"> · ya no está en la comisión</span>}</dd></div>
          <div><dt>Fechas</dt><dd>{range(part.start, part.end)}{part.rescheduled && <small>Plan inicial: {range(part.first_start, part.first_end)}</small>}</dd></div>
          <div><dt>Peso en el entregable</dt><dd>{percent(part.weight)}</dd></div>
          <div><dt>Avance</dt><dd>{percent(part.progress)}<small>Esperado a hoy: {percent(part.expected)}</small></dd></div>
          {part.validated_at && <div><dt>Conformidad</dt><dd>{part.validated_by}<small>{displayDate(part.validated_at)}</small></dd></div>}
        </dl>
        <Bar progress={part.progress} expected={part.expected} label="Avance" />
        {error && <Message value={error} />}
        <div className="actions board-actions">
          {board.can_validate && part.status === 'en_revision' && <button className="button primary" disabled={busy} onClick={() => act(`parts/${part.id}/validate`)}><CheckCircle2 size={16} />Dar conformidad</button>}
          {board.can_validate && part.progress >= 100 && <button className="button secondary" disabled={busy} onClick={() => setPanel('observe')}><Undo2 size={16} />Devolver con observaciones</button>}
          {board.can_manage && <button className="button secondary" onClick={edit}><PencilLine size={16} />Responsable y fechas</button>}
          <button className="button secondary" onClick={() => setPanel('comment')}><MessageSquare size={16} />Comentario de revisión</button>
          {board.can_manage && part.status === 'por_iniciar' && <button className="button secondary" disabled={busy} onClick={async () => {
            if (!confirm(`¿Retirar «${part.title}» del tablero? Después deberá repartir de nuevo los pesos.`)) return;
            setBusy(true);
            try { await api(`${base}/board/parts/${part.id}/remove`, json('POST', {})); close(); refresh(); } catch (reason) { setError((reason as Error).message); setBusy(false); }
          }}><Trash2 size={16} />Retirar</button>}
        </div>
        {panel === 'observe' && <Form close={() => setPanel(undefined)} label="Devolver" onSave={async (form) => {
          await api(`${base}/board/parts/${part.id}/observe`, json('POST', { text: value(form, 'text'), progress: Number(value(form, 'progress')) })); done();
        }}><Field label="Qué falta o debe corregirse"><textarea name="text" rows={3} required minLength={3} maxLength={3000} /></Field>
          <Field label="Avance en que queda (%)"><input name="progress" type="number" min={0} max={99} defaultValue={90} required /></Field></Form>}
        {panel === 'comment' && <Form close={() => setPanel(undefined)} label="Guardar comentario" onSave={async (form) => {
          await api(`${base}/board/parts/${part.id}/comments`, json('POST', { text: value(form, 'text') })); done();
        }}><Field label="Comentario de revisión de pares"><textarea name="text" rows={3} required minLength={3} maxLength={3000} /></Field></Form>}
      </section>

      {part.can_report && <ReportForm key={part.progress} api={api} base={base} board={board} part={part} done={done} />}

      <section className="board-section"><h3>Tareas por persona</h3>
        <p className="muted">Muestran el cumplimiento de cada persona. No cambian el porcentaje de la parte.</p>
        <ul className="board-tasks">{part.tasks.map((item) => task === item.id
          ? <li key={item.id}><TaskForm api={api} base={base} board={board} part={part} task={item} close={() => setTask(undefined)} done={done} /></li>
          : <li key={item.id}><label><input type="checkbox" checked={Boolean(item.done_on)} disabled={busy || !(organizes || item.assignee_id === board.me)}
            onChange={(event) => act(`tasks/${item.id}/done`, { done: event.target.checked })} />
            <span><strong>{item.title}</strong><small>{item.assignee || 'Sin asignar'} · {range(item.start, item.end)}{item.done_on && ` · cumplida ${displayDate(item.done_on, true)}`}
              {item.late && <b className="text-danger"> · {item.done_on ? 'fuera de fecha' : 'vencida'}</b>}</small></span></label>
            {organizes && <span className="board-task-actions"><button className="icon-button" aria-label={`Editar ${item.title}`} title="Asignar o editar" onClick={() => setTask(item.id)}><PencilLine size={16} /></button>
              <button className="icon-button" aria-label={`Retirar ${item.title}`} title="Retirar" disabled={busy} onClick={() => { if (confirm(`¿Retirar la tarea «${item.title}»?`)) void act(`tasks/${item.id}/remove`); }}><Trash2 size={16} /></button></span>}</li>)}</ul>
        {!part.tasks.length && <p className="muted">Aún no hay tareas.</p>}
        {organizes && (task === 'new' ? <TaskForm api={api} base={base} board={board} part={part} close={() => setTask(undefined)} done={done} />
          : <button className="button secondary compact" onClick={() => setTask('new')}><Plus size={15} />Agregar tarea</button>)}
      </section>

      <section className="board-section"><h3>Historial</h3>
        <Remote<BoardEntry[]> key={version} api={api} path={`${base}/board/parts/${part.id}/entries`}>{(entries) => entries.length
          ? <ul className="board-entries">{entries.map((entry) => <EntryCard key={entry.id} entry={entry}>
            {!entry.resolved_at && ((entry.kind === 'comentario' && organizes) || (entry.limitation && board.can_validate))
              && <Resolve api={api} base={base} entry={entry} done={done} />}</EntryCard>)}</ul>
          : <p className="muted">Todavía no hay registros.</p>}</Remote>
      </section>
    </div>
  </Modal>;
}

// --- Vistas --------------------------------------------------------------------------------------
function PartCard({ part, open }: { part: BoardPart; open: () => void }) {
  const finished = part.tasks.filter((task) => task.done_on).length;
  return <button className={`board-card${part.alert ? ' is-late' : ''}`} onClick={open}>
    <strong>{part.title}</strong>
    <span className="board-line"><User size={14} />{part.responsible || <em>Sin responsable</em>}</span>
    <span className="board-line"><CalendarDays size={14} />{range(part.start, part.end)}</span>
    <Bar progress={part.progress} expected={part.progress < 100 ? part.expected : 0} label={part.title} />
    <span className="board-line board-numbers"><b>{percent(part.progress)}</b><span>Peso {percent(part.weight)}</span>
      {part.tasks.length > 0 && <span title="Tareas cumplidas"><ListChecks size={14} />{finished}/{part.tasks.length}</span>}</span>
    {(part.alert || part.limitations > 0 || part.comments > 0) && <span className="board-tags">
      {part.alert && <Tag tone="rose">{ALERTS[part.alert]}</Tag>}
      {part.limitations > 0 && <Tag tone="amber">{part.limitations === 1 ? '1 limitación' : `${part.limitations} limitaciones`}</Tag>}
      {part.comments > 0 && <Tag tone="blue">{part.comments === 1 ? '1 comentario' : `${part.comments} comentarios`}</Tag>}</span>}
  </button>;
}

function PeopleView({ board }: { board: Board }) {
  return <section className="card"><header className="card-header"><div><h2>Cumplimiento por persona</h2>
    <p>{board.summary.deliverable}: partes a cargo y tareas asignadas.</p></div></header>
    <Table headings={['Persona', 'Partes a cargo', 'Avance de sus partes', 'Tareas cumplidas', 'En fecha', 'Tareas vencidas', 'Último registro']}
      rows={board.people.map((person) => [
        <><strong>{person.name}</strong><br /><span className="muted">{ROLES[person.role]}</span></>,
        person.parts ? `${person.parts} (peso ${percent(person.weight)})` : '—',
        person.parts_progress == null ? '—' : <>{percent(person.parts_progress)}{person.parts_late > 0 && <> <Tag tone="rose">{person.parts_late} con plazo vencido</Tag></>}</>,
        person.tasks ? `${person.tasks_done} de ${person.tasks}` : '—',
        person.tasks_done ? `${person.tasks_on_time} de ${person.tasks_done}` : '—',
        person.tasks_late ? <span className="text-danger">{person.tasks_late}</span> : '0',
        displayDate(person.last_report),
      ])} /></section>;
}

function MeetingView({ api, base }: Actions) {
  const [day, setDay] = useState('');
  return <Remote<BoardMeeting> api={api} path={`${base}/board/meeting${day ? `?day=${day}` : ''}`}>{(meeting, refresh) => {
    const missing = meeting.people.filter((person) => person.expected && !person.entries.length);
    return <>
      <div className="board-toolbar"><label className="board-day">Día <input type="date" max={meeting.today} value={meeting.day} onChange={(event) => setDay(event.target.value)} /></label>
        <span className="muted">{!meeting.workday ? 'Día no laborable: no se esperan registros.'
          : missing.length ? `Falta registrar: ${missing.map((person) => person.name).join(', ')}.` : 'No falta ningún registro.'}</span></div>
      <section className="card board-meeting"><header className="card-header"><div><h2>Limitaciones por decidir ({meeting.limitations.length})</h2>
        <p>De todas las etapas y de días anteriores, hasta que la jefatura registre su decisión.</p></div></header>
        {meeting.limitations.length ? <ul className="board-entries">{meeting.limitations.map((entry) => <EntryCard key={entry.id} entry={entry} context>
          <p className="muted">Registrada el {displayDate(entry.day)}</p>
          {meeting.can_decide && <Resolve api={api} base={base} entry={entry} done={refresh} />}</EntryCard>)}</ul>
          : <p className="muted board-none">No hay limitaciones pendientes.</p>}</section>
      <section className="card board-meeting"><header className="card-header"><div><h2>Qué hizo cada persona</h2><p>{displayDate(meeting.day)}</p></div></header>
        {meeting.people.map((person) => <div className="board-person" key={person.id}>
          <h3>{person.name} <span className="muted">{ROLES[person.role]}</span>{!person.entries.length && (person.expected ? <Tag tone="amber">Sin registro</Tag> : <span className="muted"> · sin tareas en esta fecha</span>)}</h3>
          {person.entries.length > 0 && <ul className="board-entries">{person.entries.map((entry) => <EntryCard key={entry.id} entry={entry} context />)}</ul>}
        </div>)}
        {meeting.others.length > 0 && <div className="board-person"><h3>Anteriores integrantes</h3><ul className="board-entries">{meeting.others.map((entry) => <EntryCard key={entry.id} entry={entry} context />)}</ul></div>}
      </section>
    </>;
  }}</Remote>;
}

function StageBoard({ api, base, stage, view, onChange }: Actions & { stage: string; view: 'tablero' | 'personas'; onChange: () => void }) {
  const [selected, setSelected] = useState<string>();
  const [dialog, setDialog] = useState<'weights' | 'add' | 'edit'>();
  const [person, setPerson] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const closePart = useCallback(() => setSelected(undefined), []);
  const closeDialog = useCallback(() => setDialog(undefined), []);
  return <Remote<Board> api={api} path={`${base}/board/${stage}`}>{(board, reload) => {
    const refresh = () => { reload(); onChange(); };
    const saved = () => { closeDialog(); refresh(); };
    const { summary } = board;
    const part = board.parts.find((entry) => entry.id === selected);
    if (!board.parts.length) return <section className="card board-empty">{error && <Message value={error} />}
      <Empty title={`El ${summary.deliverable} aún no tiene tablero`} text={board.can_manage
        ? 'Comience con la estructura propuesta: partes, pesos y tareas que luego puede cambiar.' : 'El jefe de comisión o el supervisor lo organiza.'} />
      {board.can_manage && <div className="actions"><button className="button primary" disabled={busy} onClick={async () => {
        setBusy(true); setError('');
        try { await api(`${base}/board/${stage}/template`, json('POST', {})); refresh(); } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
      }}>Usar la estructura propuesta</button><button className="button secondary" onClick={() => setDialog('add')}><Plus size={16} />Empezar en blanco</button></div>}
      {dialog === 'add' && <PartForm api={api} base={base} board={board} close={closeDialog} done={saved} />}</section>;
    if (view === 'personas') return <PeopleView board={board} />;
    const shown = board.parts.filter((entry) => !person || entry.responsible_id === person || entry.tasks.some((task) => task.assignee_id === person));
    const unassigned = board.parts.filter((entry) => !entry.responsible_id || !entry.start).length;
    return <>
      {summary.weight !== 100 && <Message value={`Los pesos suman ${percent(summary.weight)}. ${board.can_manage ? 'Use «Pesos» para' : 'La jefatura debe'} completar el 100 %: mientras tanto el avance no es exacto.`} />}
      {board.can_manage && unassigned > 0 && <Message kind="info" value={`${unassigned === 1 ? 'Falta asignar responsable o fechas a 1 parte' : `Falta asignar responsable o fechas a ${unassigned} partes`}. Abra cada tarjeta para completarlo.`} />}
      <div className="board-toolbar">
        <label>Mostrar <select value={person} onChange={(event) => setPerson(event.target.value)}><option value="">Toda la comisión</option>
          {board.commission.map((entry) => <option key={entry.id} value={entry.id}>{entry.id === board.me ? `Lo mío (${entry.name})` : entry.name}</option>)}</select></label>
        {board.can_manage && <div className="actions"><button className="button secondary compact" onClick={() => setDialog('weights')}><Percent size={15} />Pesos</button>
          <button className="button secondary compact" onClick={() => setDialog('add')}><Plus size={15} />Agregar parte</button></div>}</div>
      <div className="board-columns">{COLUMNS.map((column) => {
        const cards = shown.filter((entry) => entry.status === column.key);
        return <section className={`board-column column-${column.key}`} key={column.key}><header><h2>{column.title} <span>{cards.length}</span></h2><p>{column.text}</p></header>
          {cards.map((entry) => <PartCard key={entry.id} part={entry} open={() => setSelected(entry.id)} />)}</section>;
      })}</div>
      {dialog === 'weights' && <WeightsForm api={api} base={base} board={board} close={closeDialog} done={saved} />}
      {dialog === 'add' && <PartForm api={api} base={base} board={board} close={closeDialog} done={saved} />}
      {dialog === 'edit' && part && <PartForm api={api} base={base} board={board} part={part} close={closeDialog} done={saved} />}
      {part && dialog !== 'edit' && <PartDetail api={api} base={base} board={board} part={part} close={closePart} refresh={refresh} edit={() => setDialog('edit')} />}
    </>;
  }}</Remote>;
}

export function BoardPage({ api, base }: PageContext) {
  const [chosen, setChosen] = useState<string>();
  const [view, setView] = useState<'tablero' | 'reunion' | 'personas'>('tablero');
  return <><Heading title="Tablero de entregables" subtitle="Partes del entregable de cada etapa, responsables, avance diario y limitaciones" />
    <Remote<BoardSummary[]> api={api} path={`${base}/board`}>{(boards, refresh) => {
      const stage = chosen || (boards.find((entry) => entry.current) || (boards.every((entry) => entry.closed) ? boards[boards.length - 1] : boards[0])).stage;
      const current = boards.find((entry) => entry.stage === stage)!;
      const before = boards[boards.indexOf(current) - 1];
      return <>
        <div className="board-stages">{boards.map((entry) => <button key={entry.stage} aria-pressed={entry.stage === stage && view !== 'reunion'}
          className={entry.stage === stage && view !== 'reunion' ? 'is-active' : ''} onClick={() => { setChosen(entry.stage); if (view === 'reunion') setView('tablero'); }}>
          <span>{entry.label}{entry.closed ? ' · cerrada' : entry.current ? ' · en curso' : ''}</span><strong>{entry.deliverable}</strong>
          {entry.parts ? <><Bar progress={entry.progress} expected={entry.progress < 100 ? entry.expected : 0} label={entry.deliverable} />
            <span><b>{percent(entry.progress)}</b> · esperado {percent(entry.expected)}{entry.to_validate > 0 && ` · ${entry.to_validate} por dar conformidad`}</span></>
            : <span>{entry.open ? 'Sin organizar' : 'Aún no se abre'}</span>}</button>)}</div>
        <nav className="board-views" aria-label="Vistas del tablero">{([['tablero', 'Tablero'], ['reunion', 'Reunión del día'], ['personas', 'Por persona']] as const).map(([key, label]) =>
          <button key={key} aria-pressed={view === key} className={view === key ? 'is-active' : ''} onClick={() => setView(key)}>{label}</button>)}</nav>
        {view === 'reunion' ? <MeetingView api={api} base={base} />
          : current.open ? <StageBoard key={stage} api={api} base={base} stage={stage} view={view} onChange={refresh} />
            : <Message kind="info" value={`Este tablero se abre cuando el del ${before.deliverable} llegue a 90 % (va en ${percent(before.progress)}) o cuando se cierre esa etapa.`} />}
      </>;
    }}</Remote></>;
}
