import { FolderTree } from 'lucide-react';
import { useState } from 'react';
import type { Letter } from './api';
import type { PageContext } from './pages';
import { DownloadButton } from './repository';
import { Heading, Remote, Table, displayDate, letterTitle } from './ui';

const PARTS = [
  { part: 1, title: 'Parte 1 · Planeamiento (Estudio Previo)' },
  { part: 2, title: 'Parte 2 · Planificación, Ejecución e Informe' },
];

/** Índice de papeles de trabajo: todos los códigos C1/C2 de la auditoría, por parte, con sus archivos y vínculos. */
export function WorkPapersPage({ api, base, download }: PageContext) {
  const [query, setQuery] = useState('');
  return <Remote<Letter[]> api={api} path={`${base}/correspondence?order=codigo`}>{(letters) => {
    const codes = Object.fromEntries(letters.map((letter) => [letter.id, letter.paper_code || letterTitle(letter)]));
    const answeredBy: Record<string, string[]> = {};
    letters.forEach((letter) => letter.links?.forEach((link) => {
      (answeredBy[link.target_id] ||= []).push(codes[letter.id]);
    }));
    const match = (letter: Letter) => !query || JSON.stringify([letter.paper_code, letter.number, letter.subject, letter.entity,
      letter.files?.map((file) => [file.paper_code, file.name])]).toLowerCase().includes(query.toLowerCase());
    return <>
      <Heading title="Papeles de trabajo" subtitle="Índice de la auditoría por código: C1 documentos emitidos, C2 documentos recibidos y sus archivos (cuarto nivel)."
        actions={<><DownloadButton download={download} path={`${base}/exports/indice`} filename="indice_documental.xlsx" label="Índice documental" />
          <DownloadButton download={download} path={`${base}/exports/expediente`} filename="expediente.zip" label="Expediente para IA (ZIP)" icon={FolderTree} /></>} />
      <section className="card"><div className="toolbar"><label className="search-input"><input aria-label="Buscar en los papeles de trabajo"
        placeholder="Buscar por código, número, asunto o archivo" value={query} onChange={(event) => setQuery(event.target.value)} /></label></div></section>
      {PARTS.map(({ part, title }) => {
        const rows = letters.filter((letter) => (letter.part || 1) === part && match(letter))
          .sort((a, b) => (a.direction === b.direction ? (a.seq || 0) - (b.seq || 0) : a.direction === 'emitida' ? -1 : 1));
        return <section className="card" key={part}><header className="card-header"><div><h2>{title}</h2>
          <p>{rows.filter((letter) => letter.direction === 'emitida').length} emitidos (C1) · {rows.filter((letter) => letter.direction === 'recibida').length} recibidos (C2)</p></div></header>
          <Table headings={['Código', 'Documento', 'Asunto', 'Fecha', 'Relación', 'Archivos']} rows={rows.map((letter) => [
            <strong className="mono">{letter.paper_code || '—'}</strong>,
            <div className="stack-sm"><span>{letterTitle(letter) || '—'}</span><span className="muted">{letter.direction === 'emitida' ? 'Emitido' : letter.entity}</span></div>,
            letter.subject, displayDate(letter.issued),
            <div className="stack-sm">{letter.links?.length ? <span>Responde a {letter.links.map((link) => codes[link.target_id]).join(', ')}</span> : null}
              {answeredBy[letter.id]?.length ? <span>Respondido por {answeredBy[letter.id].join(', ')}</span> : null}
              {!letter.links?.length && !answeredBy[letter.id]?.length && <span className="muted">—</span>}</div>,
            <div className="stack-sm">{letter.files?.length ? letter.files.map((file) => <a key={file.id} href={`#/repositorio/${file.document_id}`}>
              <span className="mono">{file.paper_code}</span> · {file.name}</a>) : <span className="muted">Sin archivos</span>}</div>,
          ])} />
        </section>;
      })}
    </>;
  }}</Remote>;
}
