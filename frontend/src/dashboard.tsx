import { ArrowDownLeft, ArrowRight, ArrowUpRight, CalendarClock, ClipboardList, FileStack, FolderOpen, MessageSquareWarning, Plus, Send } from 'lucide-react';
import type { CorrectionRequest, Dashboard as Metrics } from './api';
import type { PageContext } from './pages';
import { Badge, Empty, Heading, Remote, Table, displayDate, displayMonth, letterTitle, canCorrect, canWrite } from './ui';

const coverage = [
  { id: 'completa', label: 'Completa', color: '#08766e' },
  { id: 'parcial', label: 'Parcial', color: '#e9a23b' },
  { id: 'sin_evidencia', label: 'Sin evidencia', color: '#d77472' },
  { id: 'no_evaluable', label: 'No evaluable', color: '#5877a1' },
  { id: 'no_aplicable_propuesta', label: 'No aplicable · propuesta', color: '#9a7ab4' },
  { id: 'desactualizada', label: 'Por actualizar (nueva entrega)', color: '#c9a86a' },
  { id: 'pendiente', label: 'Pendiente de evaluación', color: '#dce5e9' },
];

function Coverage({ data }: { data: Metrics }) {
  const entries = coverage.map((category) => ({ ...category, count: data.coverage[category.id] || 0 }));
  let angle = 0;
  const segments = entries.filter((entry) => entry.count).map(({ color, count }) => {
    const start = angle;
    angle += count * 100 / data.items;
    return `${color} ${start}% ${angle}%`;
  });
  return <section className="card coverage-card">
    <header className="card-header"><div><h2>Cobertura documental</h2><p>Estado actual de los numerales</p></div><ClipboardList size={19} className="muted-icon" /></header>
    <div className="coverage-body">
      <div className="donut" style={{ background: segments.length ? `conic-gradient(${segments.join(', ')})` : '#e4ebee' }}>
        <div><strong>{data.items}</strong><span>numerales</span></div>
      </div>
      <ul className="legend">{entries.filter(({ id, count }) => count || !['no_aplicable_propuesta', 'desactualizada'].includes(id)).map((entry) => <li key={entry.id}>
        <span className="legend-dot" style={{ background: entry.color }} /><span>{entry.label}</span><strong>{entry.count}</strong>
      </li>)}</ul>
    </div>
    {Object.keys(data.historic_status).some((key) => key !== 'sin_estado') && <p className="muted" style={{ padding: '0 18px' }}>
      Estado histórico importado (no verificado): {Object.entries(data.historic_status).filter(([key]) => key !== 'sin_estado')
        .map(([key, count]) => `${key.toLowerCase().replace(/-/g, ' ')} ${count}`).join(' · ')}</p>}
    <footer className="card-footer"><a href="#/matriz">Abrir matriz de seguimiento <ArrowRight size={15} /></a></footer>
  </section>;
}

function Deadlines({ data }: { data: Metrics }) {
  return <section className="card deadline-card">
    <header className="card-header"><div><h2>Plazos de requerimientos</h2><p>{data.overdue} {data.overdue === 1 ? 'oficio vencido' : 'oficios vencidos'} en esta auditoría</p></div><CalendarClock size={20} className="muted-icon" /></header>
    {data.deadlines.length ? <div className="deadline-list">{data.deadlines.slice(0, 3).map((entry) =>
      <a key={entry.id} className="deadline-row" href={`#/requerimientos/${entry.id}`}>
        <div className="date-tile"><strong>{entry.due?.slice(-2)}</strong><span>{displayMonth(entry.due)}</span></div>
        <div className="deadline-title"><strong>{entry.letter.number}</strong><span>{entry.letter.subject}</span></div>
        <Badge value={entry.deadline} />
      </a>
    )}</div> : <Empty title="Sin vencimientos registrados" text="Los plazos aparecen al registrar el cargo." />}
    <footer className="card-footer"><a href="#/requerimientos">Ver requerimientos <ArrowRight size={15} /></a></footer>
  </section>;
}

export function DashboardPage({ api, base, audit }: PageContext) {
  return <>
    <Heading title="Panel de control" subtitle="Seguimiento de correspondencia, plazos y evidencia de la auditoría activa."
      actions={canWrite(audit) && <a className="button primary" href="#/requerimientos/nuevo"><Plus size={18} /> Nuevo requerimiento</a>} />
    {canCorrect(audit) && <Remote<CorrectionRequest[]> api={api} path={`${base}/correction-requests?status=pendiente`}>{(entries) => entries.length
      ? <section className="card correction-requests"><header className="card-header"><div>
        <h2><MessageSquareWarning size={18} /> Correcciones solicitadas por los integrantes ({entries.length})</h2>
        <p>Abra cada documento, corrija lo que corresponda y marque la solicitud como atendida.</p></div></header>
        <Table headings={['Documento', 'Qué corregir', 'Solicitó', 'Fecha']} pageSize={5} rows={entries.map((entry) => [
          <a className="table-title" href={`#/${entry.letter.direction}/${entry.letter.id}`}>{entry.letter.paper_code || [entry.letter.kind, entry.letter.number].filter(Boolean).join(" ")}</a>,
          <span className="pre-line">{entry.text}</span>, entry.requester, displayDate(entry.created),
        ])} />
      </section> : null}</Remote>}
    <Remote<Metrics> api={api} path={`${base}/dashboard`}>{(data) => <>
      <div className="metrics-grid">
        {[
          { label: 'Oficios emitidos', value: data.issued, note: `${data.requests} requerimientos registrados`, icon: Send, tone: 'teal', link: 'emitida' },
          { label: 'Respuestas recibidas', value: data.received, note: 'Comunicaciones de la entidad', icon: ArrowDownLeft, tone: 'blue', link: 'recibida' },
          { label: 'Puntos solicitados', value: data.items, note: 'Numerales y subnumerales', icon: ClipboardList, tone: 'amber', link: 'matriz' },
          { label: 'Documentos registrados', value: data.documents, note: `${data.indexed} procesados${data.historic_documents ? ` · ${data.historic_documents} históricos sin original` : ''}`, icon: FileStack, tone: 'violet', link: 'repositorio' },
        ].map(({ label, value, note, icon: Icon, tone, link }) => <a href={`#/${link}`} className="card metric" key={label}>
          <div className="metric-head"><span className={`metric-icon ${tone}`}><Icon size={19} /></span><ArrowUpRight size={16} className="metric-arrow" /></div>
          <span className="metric-label">{label}</span><strong>{value}</strong><span className="metric-note">{note}</span>
        </a>)}
      </div>
      <div className="dashboard-grid"><Coverage data={data} /><Deadlines data={data} /></div>
      <section className="card recent-card">
        <header className="card-header"><div><h2>Correspondencia reciente</h2><p>Últimas comunicaciones registradas</p></div>
          <a className="button secondary compact" href="#/recibida">Ver correspondencia <ArrowRight size={15} /></a></header>
        <Table headings={['Documento', 'Asunto', 'Emisión', 'Dirección']} pageSize={5}
          rows={data.recent.map((letter) => [
            <a href={`#/${letter.direction}`} className="table-title">{letterTitle(letter)}</a>,
            letter.subject, displayDate(letter.issued), <Badge value={letter.direction} />,
          ])} />
      </section>
      <a href="#/procesamientos" className="processing-summary"><FolderOpen size={18} />
        <span><strong>Procesamientos</strong> · {data.pending_jobs} pendientes · {data.exceptions} con observaciones</span><ArrowRight size={16} />
      </a>
    </>}</Remote>
  </>;
}
