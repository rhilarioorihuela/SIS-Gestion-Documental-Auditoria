import { CalendarPlus, Pencil, Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';
import type { Client, Holiday, HolidayList } from './api';
import { json } from './api';
import { Field, Form, Heading, Message, Modal, Remote, Table, value } from './ui';

const weekday = new Intl.DateTimeFormat('es-PE', { weekday: 'long', timeZone: 'America/Lima' });
const fullDate = new Intl.DateTimeFormat('es-PE', { day: '2-digit', month: 'long', year: 'numeric', timeZone: 'America/Lima' });
const at = (day: string) => new Date(`${day}T12:00:00-05:00`);

function scopeLabel(entry: Holiday) {
  return entry.region ? `Regional · ${entry.region}` : 'Nacional';
}

function kindLabel(entry: Holiday) {
  return entry.kind === 'no_laborable' ? 'Día no laborable' : 'Feriado';
}

/** Feriados y días no laborables compartidos por todas las auditorías (descuentan los plazos en días hábiles). */
export function HolidaysPage({ api }: { api: Client }) {
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [scope, setScope] = useState('');
  const [editing, setEditing] = useState<Holiday | 'new'>();
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  return <Remote<HolidayList> api={api} path={`/holidays?year=${year}`}>{(data, refresh) => {
    const years = [...new Set([...data.years, thisYear, thisYear + 1, year])].sort();
    const rows = data.items.filter((entry) => !scope || (scope === 'nacional' ? !entry.region
      : scope === 'no_laborable' ? entry.kind === 'no_laborable' : entry.region === scope));
    const regions = [...new Set(data.items.map((entry) => entry.region).filter(Boolean))] as string[];
    async function loadNational() {
      setError(''); setNotice('');
      try {
        const result = await api<{ added: number }>('/holidays/national', json('POST', { year }));
        setNotice(result.added ? `Se agregaron ${result.added} feriados nacionales de ${year}.` : `Los feriados nacionales de ${year} ya estaban registrados.`);
        refresh();
      } catch (reason) { setError((reason as Error).message); }
    }
    async function remove(entry: Holiday) {
      if (!confirm(`¿Eliminar "${entry.name}" del ${fullDate.format(at(entry.day))}? Los plazos se recalcularán sin este día.`)) return;
      setError(''); setNotice('');
      try { await api(`/holidays/${entry.id}`, { method: 'DELETE' }); refresh(); } catch (reason) { setError((reason as Error).message); }
    }
    return <>
      <Heading title="Feriados y días no laborables"
        subtitle="Días que no se cuentan en los plazos de los requerimientos. Se aplican a todas las auditorías."
        actions={data.can_edit && <>
          <button className="button secondary" onClick={loadNational}><CalendarPlus size={17} />Cargar feriados nacionales {year}</button>
          <button className="button primary" onClick={() => setEditing('new')}><Plus size={17} />Agregar día</button></>} />
      {notice && <Message kind="info" value={notice} />}
      {error && <Message value={error} />}
      <section className="card">
        <div className="toolbar">
          <select aria-label="Año" value={year} onChange={(event) => setYear(Number(event.target.value))}>
            {years.map((entry) => <option key={entry} value={entry}>{entry}</option>)}</select>
          <select aria-label="Ámbito" value={scope} onChange={(event) => setScope(event.target.value)}>
            <option value="">Todos los días</option><option value="nacional">Nacionales</option>
            <option value="no_laborable">Días no laborables</option>
            {regions.map((region) => <option key={region} value={region}>Regional · {region}</option>)}</select>
          <span className="muted">{rows.length} {rows.length === 1 ? 'día' : 'días'} en {year}</span>
        </div>
        <Table pageSize={20} empty={`No hay días registrados para ${year}.`}
          headings={['Fecha', 'Día', 'Nombre', 'Tipo', 'Ámbito', ...(data.can_edit ? ['Acciones'] : [])]}
          rows={rows.map((entry) => [
            <strong>{fullDate.format(at(entry.day))}</strong>,
            <span className="capitalize">{weekday.format(at(entry.day))}</span>,
            entry.name,
            <span className={`badge ${entry.kind === 'no_laborable' ? 'badge-amber' : 'badge-rose'}`}><span />{kindLabel(entry)}</span>,
            <span className={`badge ${entry.region ? 'badge-violet' : 'badge-blue'}`}><span />{scopeLabel(entry)}</span>,
            ...(data.can_edit ? [<div className="actions">
              <button className="icon-button" aria-label={`Editar ${entry.name}`} title="Editar" onClick={() => setEditing(entry)}><Pencil size={16} /></button>
              <button className="icon-button" aria-label={`Eliminar ${entry.name}`} title="Eliminar" onClick={() => remove(entry)}><Trash2 size={16} /></button>
            </div>] : []),
          ])} />
        <div className="holiday-help">
          <strong>Cómo se cuentan los plazos</strong>
          <ul>
            <li>El plazo empieza a contarse el <b>día siguiente</b> de la notificación del oficio.</li>
            <li>Solo cuentan los días hábiles: de lunes a viernes, sin feriados ni días no laborables.</li>
            <li>Los feriados regionales se aplican a las auditorías cuya entidad está en esa región (se elige en Configuración).</li>
            <li>Al agregar, cambiar o quitar un día, los vencimientos se recalculan automáticamente.</li>
          </ul>
        </div>
      </section>
      {editing && <Modal title={editing === 'new' ? 'Agregar día' : 'Editar día'} close={() => setEditing(undefined)}>
        <Form close={() => setEditing(undefined)} label={editing === 'new' ? 'Agregar' : 'Guardar cambios'} onSave={async (form) => {
          const body = { day: value(form, 'day'), name: value(form, 'name'), kind: value(form, 'kind'), region: value(form, 'region') || null };
          if (editing === 'new') await api('/holidays', json('POST', body));
          else await api(`/holidays/${editing.id}`, json('PUT', body));
          setNotice(''); setError(''); setEditing(undefined);
          if (Number(body.day.slice(0, 4)) !== year) setYear(Number(body.day.slice(0, 4))); else refresh();
        }}>
          <div className="form-grid">
            <Field label="Fecha"><input name="day" type="date" required defaultValue={editing === 'new' ? '' : editing.day} /></Field>
            <Field label="Tipo"><select name="kind" defaultValue={editing === 'new' ? 'feriado' : editing.kind}>
              <option value="feriado">Feriado</option><option value="no_laborable">Día no laborable (decretado por el Estado)</option></select></Field>
          </div>
          <Field label="Nombre o motivo"><input name="name" required minLength={3} maxLength={150} placeholder="Ej. Día no laborable para el sector público"
            defaultValue={editing === 'new' ? '' : editing.name} /></Field>
          <Field label="Ámbito"><select name="region" defaultValue={editing === 'new' ? '' : editing.region || ''}>
            <option value="">Nacional (todas las auditorías)</option>
            {data.regions.map((region) => <option key={region} value={region}>Regional · {region}</option>)}</select></Field>
        </Form>
      </Modal>}
    </>;
  }}</Remote>;
}
