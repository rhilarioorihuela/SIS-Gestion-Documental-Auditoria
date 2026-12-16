import { Binary, Coins, FileSpreadsheet, FileText, Hash } from 'lucide-react';
import { useState } from 'react';
import type { Client, Downloader } from './api';
import { DownloadButton } from './repository';
import { Field, Heading, Message, Remote, Table, displayDate } from './ui';

interface Totals { calls: number; failed: number; pages: number; input_tokens: number; output_tokens: number; cost_usd: number; cost_pen: number }
interface Group extends Totals { key: string; label: string }
interface UsageItem {
  id: string; created: string; audit_code: string | null; user: string | null; action: string; action_label: string; document: string;
  pages: number | null; model: string; model_label: string; cache_read_tokens: number; input_tokens: number; output_tokens: number; cost_usd: number; rate: number | null;
  cost_pen: number | null; request_id: string | null;
  ok: boolean; error: string;
}
interface CostDashboard {
  totals: Totals; months: (Totals & { month: string })[]; by_action: Group[]; by_model: Group[]; by_audit: Group[]; by_user: Group[];
  items: UsageItem[]; page: number; pages: number; prices: { model: string; input: number; output: number }[];
  audits: { id: string; code: string }[];
  exchange: { rate: number | null; day: string | null; source: string; warning: string };
}

const integer = new Intl.NumberFormat('es-PE');
const amount = (value: number) => value.toLocaleString('es-PE', { minimumFractionDigits: 2, maximumFractionDigits: value < 1 ? 4 : 2 });
const money = (value: number) => `US$ ${amount(value)}`;
const soles = (value: number | null) => value === null ? '—' : `S/ ${amount(value)}`;
const MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'setiembre', 'octubre', 'noviembre', 'diciembre'];
const monthLabel = (value: string) => `${MONTHS[Number(value.slice(5, 7)) - 1]} ${value.slice(0, 4)}`;
const dateTime = new Intl.DateTimeFormat('es-PE', { dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Lima' });

function groupRows(groups: Group[]) {
  return groups.map((group) => [group.label || '—', integer.format(group.calls) + (group.failed ? ` (${group.failed} fallidas)` : ''),
    integer.format(group.pages), integer.format(group.input_tokens + group.output_tokens), money(group.cost_usd), <strong>{soles(group.cost_pen)}</strong>]);
}

function GroupCard({ title, subtitle, first, groups }: { title: string; subtitle: string; first: string; groups: Group[] }) {
  return <section className="card"><header className="card-header"><div><h2>{title}</h2><p>{subtitle}</p></div></header>
    <Table headings={[first, 'Consultas', 'Hojas', 'Tokens', 'Costo US$', 'Costo S/']} rows={groupRows(groups)} pageSize={8} empty="Sin consultas en el periodo." /></section>;
}

/** Tablero «Costos de IA» (solo administración): cada consulta a Claude con sus hojas, tokens y costo, para cotejar la factura. */
export function CostsPage({ api, download }: { api: Client; download: Downloader }) {
  const [filters, setFilters] = useState({ desde: '', hasta: '', auditoria: '' });
  const [page, setPage] = useState(1);
  const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString();
  const set = (change: Partial<typeof filters>) => { setFilters({ ...filters, ...change }); setPage(1); };
  return <>
    <Heading title="Costos de IA" subtitle="Consultas a Claude registradas por el sistema: acción, hojas procesadas, tokens y costo según la tarifa pública."
      actions={<DownloadButton download={download} path={`/admin/ai-costs.xlsx${query ? `?${query}` : ''}`}
        filename={`COSTOS_IA${filters.desde ? `_${filters.desde}` : ''}${filters.hasta ? `_a_${filters.hasta}` : ''}.xlsx`}
        label="Exportar a Excel" icon={FileSpreadsheet} />} />
    <Remote<CostDashboard> api={api} path={`/admin/ai-costs?${query}${query ? '&' : ''}page=${page}`}>{(data) => <>
      <section className="card costs-filters"><div className="form-grid three">
        <Field label="Desde"><input type="date" value={filters.desde} onChange={(event) => set({ desde: event.target.value })} /></Field>
        <Field label="Hasta"><input type="date" value={filters.hasta} onChange={(event) => set({ hasta: event.target.value })} /></Field>
        <Field label="Auditoría"><select value={filters.auditoria} onChange={(event) => set({ auditoria: event.target.value })}>
          <option value="">Todas</option>{data.audits.map((audit) => <option key={audit.id} value={audit.id}>{audit.code}</option>)}</select></Field>
      </div></section>

      <div className="metrics-grid">
        {[
          { label: 'Costo del periodo', value: soles(data.totals.cost_pen), note: `${money(data.totals.cost_usd)} con la tarifa pública de Anthropic`, icon: Coins, tone: 'teal' },
          { label: 'Consultas a Claude', value: integer.format(data.totals.calls), note: `${data.totals.failed} fallidas (también se cobran si se procesaron)`, icon: Hash, tone: 'blue' },
          { label: 'Hojas procesadas', value: integer.format(data.totals.pages), note: 'Páginas de documentos enviadas a la IA', icon: FileText, tone: 'amber' },
          { label: 'Tokens usados', value: integer.format(data.totals.input_tokens + data.totals.output_tokens),
            note: `${integer.format(data.totals.input_tokens)} de entrada · ${integer.format(data.totals.output_tokens)} de salida`, icon: Binary, tone: 'violet' },
        ].map(({ label, value, note, icon: Icon, tone }) => <div className="card metric" key={label}>
          <div className="metric-head"><span className={`metric-icon ${tone}`}><Icon size={19} /></span></div>
          <span className="metric-label">{label}</span><strong>{value}</strong><span className="metric-note">{note}</span></div>)}
      </div>

      {data.exchange.warning && <Message value={data.exchange.warning} />}
      <Message kind="info" value={`Soles: tipo de cambio SBS venta que publica el BCRP (el mismo que usa SUNAT), del día de cada consulta o el último publicado antes `
        + `(fines de semana, feriados y el día en curso). Último disponible: ${data.exchange.rate ? `S/ ${data.exchange.rate.toFixed(3)} del ${displayDate(data.exchange.day)}` : 'aún no descargado'}.`} />
      <Message kind="info" value={'Para cotejar con la factura: en la consola de Anthropic (Usage / Cost) compare el total del mes con «Por mes». '
        + 'Cada fila del detalle tiene el número de solicitud de Anthropic. El costo es una estimación con la tarifa vigente; '
        + 'la factura puede diferir por impuestos o descuentos.'} />

      <div className="costs-grid">
        <section className="card"><header className="card-header"><div><h2>Por mes</h2><p>Hora de Lima</p></div></header>
          <Table headings={['Mes', 'Consultas', 'Hojas', 'Tokens', 'Costo US$', 'Costo S/']} pageSize={12} empty="Sin consultas en el periodo."
            rows={data.months.map((month) => [monthLabel(month.month), integer.format(month.calls), integer.format(month.pages),
              integer.format(month.input_tokens + month.output_tokens), money(month.cost_usd), <strong>{soles(month.cost_pen)}</strong>])} /></section>
        <GroupCard title="Por acción" subtitle="Qué funciones del sistema consultan a Claude" first="Acción" groups={data.by_action} />
        <GroupCard title="Por auditoría" subtitle="Gasto de cada auditoría" first="Auditoría" groups={data.by_audit} />
        <GroupCard title="Por usuario" subtitle="Quién hizo la consulta" first="Usuario" groups={data.by_user} />
        <GroupCard title="Por modelo" subtitle="Haiku (lectura), Sonnet (preguntas) y Opus (casos complejos)" first="Modelo" groups={data.by_model} />
        <section className="card"><header className="card-header"><div><h2>Tarifa usada</h2><p>US$ por millón de tokens</p></div></header>
          <Table headings={['Modelo', 'Entrada', 'Salida']} rows={data.prices.map((price) => [price.model, money(price.input), money(price.output)])} /></section>
      </div>

      <section className="card"><header className="card-header"><div><h2>Detalle de consultas</h2>
        <p>Página {data.page} de {data.pages} · las más recientes primero</p></div></header>
        <Table pageSize={50} empty="Todavía no hay consultas registradas en este periodo."
          headings={['Fecha y hora', 'Auditoría', 'Usuario', 'Acción', 'Documento', 'Hojas', 'Modelo', 'Tokens (entrada / salida)', 'Costo', 'Resultado']}
          rows={data.items.map((item) => [dateTime.format(new Date(item.created)), item.audit_code || '—', item.user || 'Proceso automático',
            item.action_label, <span className="costs-document" title={item.request_id ? `Solicitud ${item.request_id}` : undefined}>{item.document || '—'}</span>,
            item.pages ?? '—', <span title={item.model}>{item.model_label}</span>, <span title={item.cache_read_tokens ? `${integer.format(item.cache_read_tokens)} de entrada se leyeron de la memoria temporal, a menor tarifa` : undefined}>{`${integer.format(item.input_tokens)} / ${integer.format(item.output_tokens)}`}</span>,
            <div className="stack-sm"><strong>{soles(item.cost_pen)}</strong>
              <span className="muted">{money(item.cost_usd)}{item.rate ? ` × ${item.rate.toFixed(3)}` : ''}</span></div>, item.ok ? 'Correcta' : <span className="text-danger" title={item.error}>Falló</span>])} />
        {data.pages > 1 && <div className="row-actions costs-pager">
          <button className="button secondary compact" disabled={page <= 1} onClick={() => setPage(page - 1)}>Anterior</button>
          <span className="muted">Página {data.page} de {data.pages}</span>
          <button className="button secondary compact" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Siguiente</button>
        </div>}
      </section>
      <p className="muted">Actualizado al {displayDate(new Date().toISOString())}.</p>
    </>}</Remote>
  </>;
}
