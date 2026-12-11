import type { Client, Item } from './api';
import { json } from './api';
import { Field, Form, Message, Modal, ReasonField, list, nullable, value } from './ui';

/** Agregar o corregir un numeral (punto solicitado). Al corregir se pide el motivo. */
export function ItemDialog({ api, base, requestId, items, edit, close, onSaved }: {
  api: Client; base: string; requestId: string; items: Item[]; edit?: Item; close: () => void; onSaved: () => void;
}) {
  return <Modal title={edit ? `Corregir numeral ${edit.numeral}` : 'Agregar numeral'} close={close}>
    <Form close={close} label={edit ? 'Guardar corrección' : 'Agregar numeral'} onSave={async (form) => {
      const body = {
        numeral: value(form, 'numeral'), text: value(form, 'text'), description: nullable(form, 'description'),
        parent_id: nullable(form, 'parent_id'), requirements: list(form, 'requirements'),
        ...(edit ? { reason: value(form, 'reason') } : {}),
      };
      await api(edit ? `${base}/request-items/${edit.id}` : `${base}/requests/${requestId}/items`, json(edit ? 'PUT' : 'POST', body));
      onSaved();
    }}>
      <div className="form-grid"><Field label="Numeral literal"><input name="numeral" required maxLength={40} defaultValue={edit?.numeral} placeholder="Ej. 1.2" /></Field>
        <Field label="Numeral superior"><select name="parent_id" defaultValue={edit?.parent_id || ''}><option value="">Ninguno</option>
          {items.filter((item) => item.id !== edit?.id).map((item) => <option key={item.id} value={item.id}>{item.numeral}</option>)}</select></Field></div>
      <Field label="Resumen (hasta 50 caracteres)"><input name="description" maxLength={50} defaultValue={edit?.description || ''}
        placeholder="Resumen en una línea" /></Field>
      <Field label="Texto literal del oficio"><textarea name="text" required rows={5} defaultValue={edit?.text} /></Field>
      <Field label="Componentes solicitados (uno por línea)"><textarea name="requirements" rows={3} defaultValue={edit?.requirements.join('\n')} /></Field>
      {edit && <ReasonField />}
    </Form>
  </Modal>;
}

/** Quitar un numeral registrado por error. El servidor lo impide si ya tiene evidencia o evaluaciones. */
export function RemoveItemDialog({ api, base, item, close, onSaved }: {
  api: Client; base: string; item: Item; close: () => void; onSaved: () => void;
}) {
  return <Modal title={`Quitar numeral ${item.numeral}`} close={close}>
    <Form close={close} label="Quitar numeral" onSave={async (form) => {
      await api(`${base}/request-items/${item.id}/remove`, json('POST', { reason: value(form, 'reason') }));
      onSaved();
    }}>
      <Message kind="info" value="Úselo solo si el numeral se registró por error. Su texto y el motivo quedan en el historial del oficio." />
      <blockquote className="quoted">{item.text}</blockquote>
      <ReasonField label="Motivo para quitarlo" />
    </Form>
  </Modal>;
}
