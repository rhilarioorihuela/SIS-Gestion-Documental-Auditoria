import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { chromium } from 'playwright';

const site = process.env.SIGEDA_TEST_URL || 'http://127.0.0.1:3000';
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.SIGEDA_CHROMIUM || undefined,
});
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const open = async (title) => {
    await page.getByRole('navigation', { name: 'Módulos de SIGEDA' }).getByRole('link', { name: title, exact: true }).click();
  };
  const heading = (title) => page.getByRole('heading', { name: title, exact: true }).waitFor();
  await page.goto(site);
  await page.getByRole('button', { name: /Jefa de comisión/ }).click();
  await page.getByRole('button', { name: 'Ingresar a SIGEDA' }).click();
  await heading('Panel de control');
  await heading('Cobertura documental');
  if (process.env.SIGEDA_SCREENSHOT) await page.screenshot({ path: process.env.SIGEDA_SCREENSHOT, fullPage: true });
  await open('Buscador inteligente');
  await page.getByRole('textbox', { name: 'Consulta de evidencia' }).fill('2456789');
  await page.getByRole('button', { name: 'Buscar evidencia' }).click();
  await page.getByRole('heading', { name: /resultados para/ }).waitFor();
  assert((await page.locator('.search-result').count()) > 0);
  const original = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Original', exact: true }).first().click();
  assert((await original).suggestedFilename().endsWith('.txt'));

  await open('Auditorías');
  await page.getByRole('button', { name: 'Nueva auditoría' }).click();
  const suffix = randomBytes(4).toString('hex');
  const form = page.getByRole('dialog');
  await form.getByLabel('Código').fill(`UI-${suffix}`);
  await form.getByLabel('Periodo').fill('2026');
  await form.getByLabel('Nombre de la auditoría').fill('Auditoría de prueba de interfaz');
  await form.getByLabel('Entidad auditada').fill('Entidad ficticia');
  await form.getByRole('button', { name: 'Guardar', exact: true }).click();
  await page.getByText('Auditoría de prueba de interfaz', { exact: true }).waitFor();

  await page.getByRole('link', { name: 'Nuevo requerimiento' }).click();
  await form.getByLabel('Número de documento').fill(`UI-${suffix}`);
  await form.getByLabel('Entidad', { exact: true }).fill('Entidad ficticia');
  await form.getByLabel('Asunto').fill('Prueba de flujo UI');
  await form.getByRole('button', { name: 'Guardar', exact: true }).click();
  await heading(`Oficio UI-${suffix}`);
  await page.getByRole('button', { name: 'Agregar numeral' }).click();
  await form.getByLabel('Numeral literal').fill('1');
  await form.getByLabel('Texto literal del oficio').fill('Remitir el informe de prueba.');
  await form.getByRole('button', { name: 'Guardar', exact: true }).click();
  await page.getByText('Remitir el informe de prueba.', { exact: true }).waitFor();
  await page.getByRole('button', { name: 'Registrar cargo' }).click();
  await form.getByLabel('Fecha efectiva').fill('2026-10-09');
  await form.getByLabel('Referencia del cargo').fill('Cargo de prueba');
  await form.getByRole('button', { name: 'Guardar', exact: true }).click();
  await page.getByText('Cargo de prueba', { exact: true }).waitFor();

  await open('Correspondencia recibida');
  await page.getByRole('button', { name: 'Registrar respuesta' }).click();
  await form.getByLabel('Tipo de documento').selectOption('Informe');
  await form.getByLabel('Entidad', { exact: true }).fill('Entidad ficticia');
  await form.getByLabel('Asunto').fill('Respuesta para la prueba de interfaz');
  await form.getByLabel('Recepción efectiva').fill('2026-10-13');
  await form.getByRole('checkbox', { name: new RegExp(`UI-${suffix}`) }).check();
  await form.getByRole('button', { name: 'Guardar', exact: true }).click();
  await page.getByRole('button', { name: 'Adjuntar a esta recepción' }).click();
  await form.getByLabel('Archivo', { exact: true }).setInputFiles({
    name: 'Acta de prueba UI.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('Acta sintetica de comprobacion. Evidencia UI verificable.'),
  });
  await form.getByRole('button', { name: 'Cargar y procesar' }).click();
  await form.getByRole('link', { name: 'Ver procesamientos' }).click();
  await heading('Procesamientos');
  for (let attempt = 0; attempt < 8; attempt++) {
    if (await page.getByText('Procesado', { exact: true }).isVisible()) break;
    await page.getByRole('button', { name: 'Actualizar' }).click();
    await page.getByText('Procesado', { exact: true }).waitFor({ timeout: 1200 }).catch(() => {});
  }
  await page.getByText('Procesado', { exact: true }).waitFor({ timeout: 2000 });
  await open('Matriz de seguimiento');
  await page.getByText('Remitir el informe de prueba.', { exact: true }).waitFor();
  await page.getByRole('button', { name: 'Revisar', exact: true }).click();
  await form.getByLabel('Documento del repositorio').selectOption({ label: 'Acta de prueba UI.txt' });
  await form.getByLabel('Ancla de evidencia').selectOption({ index: 1 });
  await form.getByLabel('Estado de relación').selectOption('confirmada');
  await form.getByRole('button', { name: 'Vincular documento' }).click();
  await form.getByRole('link', { name: 'Acta de prueba UI.txt' }).waitFor();
  await form.getByLabel('Cobertura documental').selectOption('completa');
  await form.getByRole('button', { name: 'Guardar evaluación manual' }).click();
  await form.getByText(/Versión 1/).waitFor();
  await form.getByRole('button', { name: 'Cerrar', exact: true }).click();
  const exported = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Exportar XLSX' }).click();
  assert.equal((await exported).suggestedFilename(), 'matriz.xlsx');

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Abrir menú' }).click();
  await open('Dashboard');
  await heading('Panel de control');
  assert(await page.getByRole('button', { name: 'Abrir menú' }).isVisible());
  assert.deepEqual(errors, []);
  console.log('Playwright: login, búsqueda, descarga, auditoría, oficio, numeral, cargo, respuesta, carga, evidencia, evaluación, matriz y navegación móvil verificados.');
} finally {
  await browser.close();
}
