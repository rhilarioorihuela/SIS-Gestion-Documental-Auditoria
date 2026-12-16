export interface User {
  id: string; name: string; email: string; is_admin: boolean; active: boolean; must_change_password: boolean;
  last_login?: string | null; created?: string;
  cgr_code?: string | null; career?: string | null; birth_date?: string | null; phone?: string | null;
}
export interface Person { id: string; name: string; email: string; cgr_code: string; career: string }
export interface Health { status: string; demo: boolean; auth_mode: string; version: string }
export interface SecurityEvent { id: string; event: string; email: string | null; ip: string | null; created: string }
export type Role = 'supervisor' | 'jefe' | 'integrante' | 'admin';
export interface Audit {
  id: string; code: string; name: string; entity: string; period: string; stage: string; stage_label: string; part: 1 | 2;
  role: Role | null; os_part1: string | null; os_part2: string | null; created?: string;
  /** Jefatura, supervisión o administración: corrigen lo registrado (los integrantes lo solicitan). */
  can_correct?: boolean;
}
export interface Milestone {
  id: string; stage: string; deliverable: string; number: string | null; approved_on: string; document_id: string | null;
  notified_on: string | null; notification_document_id: string | null; notes: string;
}
export interface StageView {
  id: string; label: string; part: 1 | 2; deliverable: string | null; milestone: Milestone | null;
  status: 'completada' | 'en_curso' | 'pendiente';
}
export interface CommissionEntry { part: 1 | 2; user_id: string; role: Exclude<Role, 'admin'>; name: string; cgr_code: string | null }
export interface Overview { audit: Audit; stages: StageView[]; commission: CommissionEntry[]; summary?: SupervisionSummary }
export interface CommissionInput { supervisor_id: string; chief_id: string; member_ids: string[] }
export interface Receipt { id: string; received: string | null; channel: string; sgd_codes: string[]; completeness: string; late?: boolean | null; late_days?: number }
export interface Letter {
  id: string; direction: string; kind: string; number: string | null; issued: string | null;
  entity: string; recipient_name?: string | null; recipient_role?: string | null; subject: string; paper_code: string | null; comment: string; unit?: string | null; reference?: string | null; receipts?: Receipt[];
  part?: 1 | 2 | null; seq?: number | null; legacy_paper_code?: string | null; annulled?: boolean; annulled_code?: string | null;
  annulled_reason?: string | null; files?: LetterFile[]; links?: { kind: string; target_id: string }[];
}
export type LetterType = 'requerimiento' | 'ampliacion' | 'comunicacion' | 'acreditacion' | 'otro';
export interface OutgoingPoint { numeral: string; text: string; summary: string; reiterates?: string | null; reiterates_item_id?: string | null }
export interface OutgoingProposal {
  kind: string; number: string | null; issued: string | null; subject: string; entity: string | null; recipient_name?: string | null; recipient_role?: string | null; letter_type: LetterType; letter_type_other?: string | null;
  related?: ProposedRelated[]; extension?: ExtensionProposal | null; reference?: string | null;
  reiterates?: string[]; requests_info: boolean; business_days: number | null; points: OutgoingPoint[];
  references: string[]; notes: string;
}
/** Vínculo entre documentos: reitera, amplía el plazo, responde o antecedente. */
export type RelationKind = 'reitera' | 'concede_ampliacion' | 'responde' | 'referencia' | 'solicita_ampliacion' | 'complementa';
/** Documento citado que propone la IA; letter_id es null si aún no está registrado. */
export interface ProposedRelated { cited?: string | null; kind: RelationKind; letter_id: string | null }
export type ExtensionDecision = 'concedida' | 'parcial' | 'denegada';
export interface ExtensionProposal { decision: ExtensionDecision; days: number | null; requested_days: number | null }
export interface LetterDraft {
  id: string; status: 'lista' | 'error' | 'aceptada' | 'descartada'; source: 'texto' | 'ocr' | 'imagen' | 'manual';
  proposal: OutgoingProposal; notes: string; model: string | null; created: string; usage?: { cost_usd?: number };
  document: { id: string; name: string; size: number };
}
export interface DraftList { items: LetterDraft[]; ai: boolean; types: Record<LetterType, string> }
/** Propuesta de registro de un documento recibido de la entidad (documento principal del envío). */
export interface IncomingProposal {
  kind: string; number: string | null; issued: string | null; subject: string; entity: string | null; unit: string | null;
  related: ProposedRelated[]; extension_request: { days: number | null } | null; received: string | null; channel: string | null;
  sgd_codes: string[]; answered_points: string[]; completeness: 'parcial' | 'completa'; listed_attachments: string[];
  references: string[]; reference: string | null; notes: string;
}
/** Anexo subido al envío: toma su código (C2.p.n.m) al aceptar. duplicate_of indica si ya estaba registrado. */
export interface DraftAttachment { document_id: string; name: string; size: number; path?: string; duplicate_of: string | null }
/** Relación de un archivo con un punto del requerimiento (evidencia). */
export type AnnexRelationType = 'DIRECTA' | 'PARCIAL' | 'COMPLEMENTARIA' | 'REFERENCIAL' | 'NO_DETERMINADA';
export interface AnnexRelation {
  id: string; request_id: string; item_id: string | null; relation_type: AnnexRelationType | null; confidence: string | null;
  state: 'propuesta' | 'confirmada' | 'rechazada'; source: string; justification: string; covers: string | null;
}
export interface AnnexFile {
  occurrence_id: string; document_id: string; paper_code: string | null; path: string; name: string; size: number; mime: string;
  status: string; main: boolean; description: string | null; relations: AnnexRelation[];
  /** Datos propios del archivo (no los del oficio que lo remite); kind vacío = la IA aún no los leyó. */
  kind: string | null; doc_number: string | null; doc_date: string | null; issuer: string | null; period: string | null;
  /** Archivo del mismo documento que este anexo amplía o detalla. */
  complements: { occurrence_id: string; paper_code: string | null } | null;
  /** PDF de más de 200 MB: copias por rango de páginas para que una IA pueda leerlas (el original no cambia). */
  reading_parts: ReadingParts | null;
}

export type ReadingPart = { n: number; first: number; last: number; size: number };
export type ReadingParts = { state: 'listo' | 'generando' | 'pendiente' | 'error' | 'no_requiere'; pages?: number; parts?: ReadingPart[]; detail?: string };
export interface AnnexRequest { id: string; letter_id: string; code: string; label: string; items: { id: string; numeral: string; summary: string; text: string }[] }
export interface AnnexPanel {
  letter: { id: string; paper_code: string; kind: string; number: string | null; subject: string; annulled: boolean };
  requests: AnnexRequest[]; files: AnnexFile[]; ai: boolean; estimate: { files: number; usd: number };
  /** Anexos ya relacionados a los que les falta el tipo, la fecha o el periodo en el índice. */
  incomplete: { files: number; usd: number };
}
export interface IncomingDraft extends Omit<LetterDraft, 'proposal'> { proposal: IncomingProposal; attachments: DraftAttachment[] }
export interface IncomingDraftList { items: IncomingDraft[]; ai: boolean; kinds: string[]; channels: string[] }
export interface LetterFile { id: string; document_id: string; paper_code: string | null; name: string; main?: boolean }
export interface LetterSummary {
  id: string; paper_code: string | null; kind: string; number: string | null; subject: string; direction: string; annulled: boolean;
}
export interface HistoryEntry {
  id: string; action: string; created: string; actor: string;
  details: {
    reason?: string; numeral?: string; text?: string; changes?: Record<string, { antes: unknown; ahora: unknown }> | { punto: string; antes: string | null; ahora: string | null }[];
    by?: string; decision?: string; days?: number | null; granted_due?: string | null; targets?: string[];
    texto?: string; nota?: string;
  };
}
/** Ficha de una comunicación: datos, archivos, vínculos, requerimiento con sus puntos e historial. */
export interface LetterSheet extends Letter {
  letter_type?: LetterType | null; letter_type_other?: string | null; files: LetterFile[]; receipts: Receipt[];
  related: RelatedEntry[]; related_by: RelatedEntry[]; extension: ExtensionView | null;
  request: RequestRecord | null; history: HistoryEntry[];
  /** Documento recibido: días hábiles que pidió de ampliación (si la pidió). */
  requested_days?: number | null;
  /** Documento recibido: si llegó dentro del plazo de cada oficio que responde. */
  timeliness?: (LetterSummary & { due: string | null; received: string | null; late_days: number })[];
}
export type RelatedEntry = LetterSummary & { relation: RelationKind | string };
/** Ampliación que concede un oficio: decisión, días y, por oficio ampliado, vencimiento anterior y nuevo. */
export interface ExtensionView {
  decision: ExtensionDecision; days: number | null; requested_days: number | null; effective: string | null;
  targets: (LetterSummary & { base_due: string | null; granted_due: string | null })[];
}
export interface SupervisionSummary {
  parts: Record<'1' | '2', { emitida: number; recibida: number; anulada: number }>;
  request_counts: { sin_respuesta: number; parcial: number; completa: number; vencidos: number; ampliaciones_por_responder?: number };
  requests: { id: string; paper_code: string | null; number: string | null; subject: string | null; part: number | null;
    due: string | null; deadline: string; response: 'sin_respuesta' | 'parcial' | 'completa'; overdue: boolean;
    extension_pending?: PendingExtension | null }[];
}
export interface Notification { effective: string; channel: string; reference: string; document_id: string | null }
export interface Extension {
  id: string; reference: string; decision: string; effective: string | null; granted_due: string | null;
  letter_id?: string | null; days?: number | null; requested_days?: number | null; base_due?: string | null;
}
export interface RequestRecord {
  id: string; letter: Letter; due: string | null; original_due: string | null; deadline: string;
  notification: Notification | null; business_days: number; items?: Item[]; responses?: Letter[]; extensions: Extension[];
  /** Pedido de ampliación de la entidad que la comisión aún no responde. */
  extension_pending?: PendingExtension | null;
}
export interface PendingExtension { letter_id: string | null; reference: string; effective: string | null; requested_days: number | null }
export interface Item {
  id: string; request_id: string; parent_id: string | null; numeral: string; text: string; requirements: string[];
  description?: string | null; legacy_status?: string | null; reiterates_item_id?: string | null;
}
export interface Assessment {
  id: string; coverage: string; missing: string; limitations: string; stale: boolean; number: number; origin: string;
}
export interface MatrixRow extends Item {
  letter_number: string; request_code: string | null; due: string | null; deadline: string; assessment: Assessment | null;
  evidence_count: number; proposed_count: number; imported_count: number; rejected_count: number;
}
export interface Dashboard {
  issued: number; received: number; requests: number; items: number; documents: number; indexed: number;
  historic_documents: number; pending_jobs: number; exceptions: number; overdue: number; coverage: Record<string, number>;
  historic_status: Record<string, number>; relations: Record<string, number>;
  recent: Letter[]; deadlines: RequestRecord[];
}
export interface Occurrence {
  id: string; path: string; letter_id: string | null; receipt_id: string | null; package_id: string | null;
  legacy_code?: string | null; organized_path?: string | null;
}
export interface DocumentRecord {
  id: string; name: string; sha256: string | null; size: number; group: string; code: string | null;
  status: string; created: string; occurrences?: Occurrence[]; origin?: string; kind?: string | null;
  doc_number?: string | null; issuer?: string | null; description?: string | null;
}
export interface Fragment { id: string; version_id: string; text: string; anchor: string; method: string; quality: string | null }
export interface DocumentDetail extends DocumentRecord { fragments: Fragment[] }
export interface Evidence {
  id: string; document_id: string; document_name: string; document_code?: string | null; justification: string; state: string;
  chunk: Fragment | null; relation_type?: string | null; confidence?: string | null; legacy_code?: string | null; legacy_state?: string | null;
}
export interface SearchResult { document: DocumentRecord; fragment: Fragment | null; occurrences: Occurrence[] }
export interface Job { id: string; document_name: string; status: string; errors: string[]; attempts: number; progress: number; updated: string; queue_error?: string }
export interface Settings {
  holidays: string[]; calendar_version: number; role: string; groups: string[];
  storage_mode: string; drive_status: string; ai_status: string; auth_mode: string; region: string | null; claude_status?: string;
}
export interface Holiday { id: string; day: string; name: string; kind: 'feriado' | 'no_laborable'; region: string | null }
export interface HolidayList { items: Holiday[]; years: number[]; regions: string[]; can_edit: boolean }
export interface Member {
  id: string; user_id: string; email: string; name: string; role: Exclude<Role, 'admin'>; active: boolean;
  cgr_code: string | null; career: string | null; birth_date?: string | null; phone?: string | null;
}
export type ImportCounts = { filas: number; incidencias: number; advertencias?: number; confirmado: boolean } & Record<string, number | boolean | undefined>;
export interface ImportBatch {
  id: string; kind: string; filename: string; created: string; counts: ImportCounts; reused?: boolean;
}
export interface ImportRow {
  id: string; sheet: string; row: number; values: Record<string, unknown>; issues: string[]; warnings: string[];
  proposed: Record<string, unknown>;
}

export type Client = <T,>(path: string, options?: RequestInit) => Promise<T>;
export type Downloader = (path: string, filename: string) => Promise<void>;
/** Obtiene un archivo protegido (con la sesión) como Blob, para verlo o guardarlo. */
export type FileFetcher = (path: string) => Promise<Blob>;

/** Límite por archivo acordado con el usuario (igual que MAX_UPLOAD_MB en el servidor): evita llenar el disco. */
export const MAX_UPLOAD_MB = 750;
const TOO_LARGE = `El archivo supera el límite de ${MAX_UPLOAD_MB} MB por archivo. Divídalo (por ejemplo, el PDF por tomos) y súbalo en partes.`;

/** Mensaje del servidor; si el rechazo viene del proxy (sin JSON), uno en español según el código. */
async function failure(response: Response, fallback: string) {
  const data = await response.json().catch(() => null);
  if (typeof data?.detail === 'string') return new Error(data.detail);
  return new Error(response.status === 413 ? TOO_LARGE : fallback);
}

export function client(token: string, onExpired: () => void): Client {
  return async <T,>(path: string, options: RequestInit = {}): Promise<T> => {
    const response = await request(path, token, options);
    if (response.status === 401 && token) onExpired();
    if (!response.ok) throw await failure(response, 'No se pudo completar la operación.');
    return response.json() as Promise<T>;
  };
}

function request(path: string, token: string, options: RequestInit) {
  // Se avisa antes de enviar: así el auditor no espera la subida completa de un archivo que se rechazará.
  if (options.body instanceof FormData) {
    for (const value of options.body.values()) {
      if (value instanceof File && value.size > MAX_UPLOAD_MB * 1024 * 1024) {
        return Promise.reject(new Error(`«${value.name}»: ${TOO_LARGE}`));
      }
    }
  }
  const headers = new Headers(options.headers);
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (typeof options.body === 'string') headers.set('Content-Type', 'application/json');
  return fetch(`/api/v1${path}`, { ...options, headers }).catch((reason) => {
    // El pedido no llegó al servidor: el navegador no pudo leer el archivo o se cortó la conexión.
    throw new NetworkError(reason instanceof Error ? reason.message : String(reason));
  });
}

export class NetworkError extends Error {
  constructor(detail: string) {
    super('No llegó al servidor: el navegador no pudo leer el archivo o se cortó la conexión. Si el archivo está en Google Drive '
      + 'u OneDrive, verifique que esté descargado en el equipo; que no se haya movido, renombrado ni esté abierto en otro programa.');
    this.name = 'NetworkError';
    this.cause = detail;
  }
}

/** Reintenta un envío que no llegó al servidor (hasta 3 intentos, con pausa creciente). Los rechazos del servidor no se reintentan. */
export async function withRetry<T>(send: () => Promise<T>, attempts = 3): Promise<T> {
  for (let attempt = 1; ; attempt += 1) {
    try { return await send(); }
    catch (reason) {
      if (!(reason instanceof NetworkError) || attempt >= attempts) throw reason;
      await new Promise((resolve) => setTimeout(resolve, 1500 * attempt));
    }
  }
}

export function fileFetcher(token: string, onExpired: () => void): FileFetcher {
  return async (path) => {
    const response = await request(path, token, {});
    if (response.status === 401) onExpired();
    if (!response.ok) throw await failure(response, 'No fue posible obtener el archivo.');
    return response.blob();
  };
}

export function downloader(fetchFile: FileFetcher): Downloader {
  return async (path, filename) => {
    const url = URL.createObjectURL(await fetchFile(path));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
}

export function json(method: string, value: unknown): RequestInit {
  return { method, body: JSON.stringify(value) };
}

/** Cadena de un pedido: oficio original y reiterativos, por punto. */
export interface ChainPointRef { id: string; letter_id: string; paper_code: string | null; number: string | null; numeral: string; summary: string; text: string }
export interface ChainReceived {
  item_id: string; file_code: string | null; letter_code: string | null; letter_id: string; name: string;
  relation_type: AnnexRelationType | null; state: 'propuesta' | 'confirmada'; document_id: string;
}
export interface ChainPoint extends ChainPointRef {
  requested_in: { letter_id: string; paper_code: string | null; numeral: string; item_id: string; text: string | null }[];
  received: (ChainReceived & { received: string | null; late_days?: number })[]; extension_pending?: PendingExtension | null; counts: Record<'DIRECTA' | 'PARCIAL' | 'COMPLEMENTARIA' | 'REFERENCIAL', number>;
  status: 'sin_documentos' | 'propuestas_sin_confirmar' | 'con_documentos';
  due: string | null; deadline: string; due_letter: string | null;
}
export interface Chain {
  letters: { id: string; paper_code: string | null; number: string | null; issued: string | null; root: boolean; due: string | null; deadline: string; points: number }[];
  points: ChainPoint[]; unpaired: ChainPointRef[];
}
export interface Pairing {
  letter: { id: string; paper_code: string | null; number: string | null };
  reiterated: { id: string; paper_code: string | null; number: string | null }[];
  points: (ChainPointRef & { reiterates_item_id: string | null; proposed_item_id: string | null })[];
  candidates: ChainPointRef[];
}

/** Evaluación por punto con apoyo de una IA externa (ChatGPT por MCP o paquete ZIP). */
export type Coverage = 'completa' | 'parcial' | 'sin_evidencia' | 'no_evaluable' | 'no_aplicable_propuesta';
export interface EvaluationCitation { codigo?: string; paginas?: string; cita?: string; document_id?: string; chunk_id?: string | null }
export interface PointAssessment { id: string; number: number; coverage: Coverage; missing: string; limitations: string; origin: string; created: string; citations: EvaluationCitation[] }
export interface AssessmentProposal { id: string; item_id: string; origin: 'mcp' | 'paquete'; coverage: Coverage; missing: string; limitations: string; reasoning: string; citations: EvaluationCitation[]; created: string }
/** Conexión de la auditoría con ChatGPT (MCP): una sola, con dirección fija; path y url solo para jefatura y supervisión. */
export interface AIAccess {
  exists: boolean; tunnel_url: string | null; can_manage: boolean;
  id?: string; created?: string; active?: boolean; last_used?: string | null; calls?: number; key_version?: number;
  path?: string; url?: string | null;
}
export interface Evaluation extends Chain {
  root: { id: string; paper_code: string | null; number: string | null; subject: string };
  points: (ChainPoint & { assessment: PointAssessment | null; proposals: AssessmentProposal[] })[];
  access: AIAccess;
}

/** Pedido de un integrante para que jefatura o supervisión corrija un documento registrado. */
export interface CorrectionRequest {
  id: string; letter_id: string; text: string; status: 'pendiente' | 'atendida'; created: string; requester: string;
  resolver: string; resolved: string | null; resolution: string; letter: LetterSummary;
}

/** Preparación del reiterativo: si se puede hacer, qué lo impide y los puntos que entrarían. */
export interface Reiterative {
  root: Evaluation['root']; ready: boolean; blocked: string | null; unevaluated: string[]; total: number; evaluated: number;
  nothing_received: boolean; warnings: string[]; days: number;
  points: { id: string; numeral: string; summary: string; text: string; coverage: Coverage | null; missing: string; limitations: string;
    details: { paper_code: string | null; numeral: string; text: string }[]; received: { code: string | null; name: string; confirmed: boolean }[]; selected: boolean }[];
  answers: { id: string; paper_code: string | null; kind: string; number: string | null; issued: string | null; unit: string | null; received: string | null }[];
}

// --- Preguntas de auditoría ---
export interface QuestionCost { label: string; warm: boolean; first_usd: number; next_usd: number; cost_usd: number }
export interface QuestionIndex {
  version: string; points: number; documents: number; without_description: number; ai: boolean;
  estimate: { tokens: number; standard: QuestionCost; advanced: QuestionCost };
}
export interface QuestionBrief {
  id: string; code: string; text: string; created: string; author: string | null; analyzed: string | null; selected: number; points: number;
  cost_usd: number | null; model: string | null; reviewed: boolean; suggest_advanced: boolean;
}
export interface QuestionDocument {
  opinion?: 'ambos' | 'agrega' | 'no_elegido' | null;
  document_id: string; code: string; available: boolean; selected?: boolean; group?: 'B' | 'C' | 'M';
  priority?: 'imprescindible' | 'complementario'; reason?: string; name?: string; kind?: string | null; date?: string | null;
  period?: string | null; description?: string | null; attends?: { point: string; type: string; confirmed: boolean }[];
}
export interface AuditQuestion extends QuestionBrief {
  hints: string; index: QuestionIndex; index_version: string | null; stale: boolean; can_review: boolean; text_changed: boolean; new_documents?: string[]; prompt: string | null;
  usage: { cost_usd?: number; total_usd?: number; runs?: number; input_tokens?: number; output_tokens?: number; cache_read_tokens?: number };
  analysis: {
    interpretation: string; gaps: { aspect: string; ask: string }[]; documents: QuestionDocument[];
    points: { id: string; reason: string; summary: string; text: string; office: string | null; added?: boolean }[];
    complexity: { level: 'baja' | 'media' | 'alta'; reason: string } | null;
    review: { interpretation: string; usage: { cost_usd?: number } } | null;
  } | null;
}

/** Tablero de entregables: partes con peso, tareas por persona y bitácora. */
export type BoardStatus = 'por_iniciar' | 'en_proceso' | 'en_revision' | 'observada' | 'terminada';
export interface BoardSummary {
  stage: string; label: string; deliverable: string; parts: number; weight: number; progress: number; expected: number;
  to_validate: number; open: boolean; current: boolean; closed: boolean;
}
export interface BoardTask {
  id: string; part_id: string; title: string; assignee_id: string | null; assignee: string | null;
  start: string | null; end: string | null; done_on: string | null; late: boolean;
}
export interface BoardPart {
  id: string; stage: string; title: string; weight: number; status: BoardStatus; responsible_id: string | null; responsible: string | null;
  responsible_left: boolean; start: string | null; end: string | null; first_start: string | null; first_end: string | null; rescheduled: boolean;
  progress: number; expected: number; alert: 'vencida' | 'atrasada' | null; validated_by: string | null; validated_at: string | null;
  last_report: string | null; limitations: number; comments: number; tasks: BoardTask[]; can_report: boolean; is_responsible: boolean;
}
export interface BoardPerson { id: string; name: string; role: string }
export interface BoardCompliance extends BoardPerson {
  parts: number; weight: number; parts_progress: number | null; parts_late: number;
  tasks: number; tasks_done: number; tasks_on_time: number; tasks_late: number; last_report: string | null;
}
export interface Board {
  summary: BoardSummary; today: string; threshold: number; parts: BoardPart[]; commission: BoardPerson[]; people: BoardCompliance[];
  me: string; can_manage: boolean; can_validate: boolean;
}
export interface BoardEntry {
  id: string; part_id: string; kind: 'avance' | 'comentario' | 'observacion' | 'conformidad' | 'reprogramacion'; day: string;
  progress: number | null; text: string; limitation: string; resolution: string; resolved_by: string | null; resolved_at: string | null;
  author_id: string; author: string | null; created: string; part?: string; stage?: string; deliverable?: string;
}
export interface BoardMeeting {
  day: string; today: string; workday: boolean; people: (BoardPerson & { expected: boolean; entries: BoardEntry[] })[];
  others: BoardEntry[]; limitations: BoardEntry[]; can_decide: boolean;
}
