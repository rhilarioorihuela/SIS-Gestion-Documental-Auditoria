import { Download, ExternalLink, FileSearch, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { FileFetcher } from './api';
import { Message, Modal } from './ui';

/** Archivo que se puede abrir en el visor. */
export interface ViewableFile { documentId: string; name: string; code?: string | null }

/** Formatos que se muestran en el sistema (los mismos que acepta el servidor); el resto solo se descarga. */
const PREVIEWABLE = /\.(pdf|png|jpe?g|gif|webp|txt)$/i;
export const canPreview = (name: string) => PREVIEWABLE.test(name);

const inlineSource = (base: string, documentId: string) => `${base}/documents/${documentId}/source?inline=true`;

/**
 * Visor del documento original dentro del sistema. El archivo se pide con la sesión del usuario (no hay enlaces
 * públicos) y el navegador lo muestra con su visor de PDF o de imágenes.
 */
export function DocumentViewer({ fetchFile, base, file, close }: {
  fetchFile: FileFetcher; base: string; file: ViewableFile; close: () => void;
}) {
  const [state, setState] = useState<{ url?: string; type?: string; error?: string }>({});
  useEffect(() => {
    let url = '';
    let active = true;
    fetchFile(inlineSource(base, file.documentId)).then((blob) => {
      url = URL.createObjectURL(blob);
      if (active) setState({ url, type: blob.type });
    }).catch((reason: Error) => { if (active) setState({ error: reason.message }); });
    return () => { active = false; if (url) URL.revokeObjectURL(url); };
  }, [fetchFile, base, file.documentId]);
  const title = file.code ? `${file.code} · ${file.name}` : file.name;
  return <Modal size="viewer" title={title} close={close}>
    <div className="viewer-toolbar">
      {state.url && <a className="button secondary compact" href={state.url} target="_blank" rel="noopener">
        <ExternalLink size={15} />Abrir en pestaña nueva</a>}
      {state.url && <a className="button secondary compact" href={state.url} download={file.name}><Download size={15} />Descargar</a>}
      <a className="button secondary compact" href={`#/repositorio/${file.documentId}`} onClick={close}>
        <FileSearch size={15} />Ficha del documento</a>
    </div>
    <div className="viewer-frame">
      {state.error ? <Message value={state.error} />
        : !state.url ? <div className="loading"><Loader2 className="spin" size={20} /> Abriendo el documento…</div>
          : state.type?.startsWith('image/') ? <img src={state.url} alt={file.name} />
            : <iframe title={title} src={state.url} />}
    </div>
  </Modal>;
}

/**
 * Abre el documento en una pestaña nueva del navegador. La pestaña se abre antes de pedir el archivo para que el
 * navegador no la bloquee como ventana emergente.
 */
export async function openInNewTab(fetchFile: FileFetcher, base: string, documentId: string) {
  const tab = window.open('', '_blank');
  if (!tab) throw new Error('El navegador bloqueó la pestaña nueva. Permita las ventanas emergentes para este sistema.');
  try {
    const url = URL.createObjectURL(await fetchFile(inlineSource(base, documentId)));
    tab.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 10 * 60 * 1000);
  } catch (reason) {
    tab.close();
    throw reason;
  }
}
