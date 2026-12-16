import './style.css';
import './theme-cgr.css';
import {
  Archive, ArrowDownLeft, ArrowRight, Building2, CalendarDays, ChevronDown, ChevronRight, ClipboardList, Database, FileUp, FolderTree,
  Coins, KeyRound, LayoutDashboard, LogOut, Mail, Menu, MessageCircleQuestion, Milestone, ScanSearch, Search, Send, Settings2, ShieldCheck, Users, Workflow, X,
  SquareKanban } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { client, downloader, fileFetcher, json } from './api';
import { CostsPage } from './costs';
import type { Audit, Health, User } from './api';
import { DashboardPage } from './dashboard';
import { HolidaysPage } from './holidays';
import { AuditSheetPage, ROLE_LABELS } from './lifecycle';
import {
  AuditsPage, BoardPage, ChangePassword, CorrespondencePage, ImportsPage, JobsPage, MatrixPage, RepositoryPage,
  EvaluationPage, LetterSheetPage, ReiterativePage, RequestsPage, SearchPage, SettingsPage, UsersPage, WorkPapersPage,
} from './pages';
import { QuestionsPage } from './questions';
import { Field, Form, Heading, Message, Modal, PasswordInput, value } from './ui';

const modules = [
  { group: 'General', items: [{ key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { key: 'auditorias', label: 'Auditorías', icon: Building2 }, { key: 'ficha', label: 'Ficha y etapas', icon: Milestone }, { key: 'tablero', label: 'Tablero de entregables', icon: SquareKanban }] },
  { group: 'Gestión documental', items: [
    { key: 'emitida', label: 'Correspondencia emitida', icon: Send },
    { key: 'recibida', label: 'Correspondencia recibida', icon: ArrowDownLeft },
    { key: 'papeles', label: 'Papeles de trabajo', icon: FolderTree },
    { key: 'requerimientos', label: 'Requerimientos', icon: ClipboardList },
    { key: 'matriz', label: 'Matriz de seguimiento', icon: Workflow },
    { key: 'preguntas', label: 'Preguntas de auditoría', icon: MessageCircleQuestion },
    { key: 'repositorio', label: 'Repositorio documental', icon: Archive },
    { key: 'buscador', label: 'Buscador inteligente', icon: ScanSearch },
  ] },
  { group: 'Administración', items: [
    { key: 'procesamientos', label: 'Procesamientos', icon: Database },
    { key: 'importacion', label: 'Importación y migración', icon: FileUp },
    { key: 'configuracion', label: 'Configuración', icon: Settings2 },
    { key: 'feriados', label: 'Feriados', icon: CalendarDays },
  ] },
];

function route() {
  const [page, detail] = location.hash.replace(/^#\/?/, '').split('/');
  return { page: page || 'dashboard', detail };
}

function Brand() {
  return <div className="brand"><div className="brand-icon"><ShieldCheck size={26} strokeWidth={1.8} /></div>
    <div><strong>SADE</strong><span>Sistema de Auditoría de Desempeño</span></div></div>;
}

/** Espacio reservado para el logo institucional: muestra /img/logo-institucional.png solo si se colocó el archivo autorizado. */
function LogoSlot({ variant = '' }: { variant?: string }) {
  const [missing, setMissing] = useState(false);
  if (missing) return <span className="logo-slot placeholder" aria-hidden="true">Logo</span>;
  return <span className="logo-slot"><img src={`/img/logo-institucional${variant}.png`} alt="Logo institucional" onError={() => setMissing(true)} /></span>;
}

const adminModules = [{ key: 'usuarios', label: 'Usuarios', icon: Users }, { key: 'costos', label: 'Costos de IA', icon: Coins }];

/** Panel rojo institucional de las pantallas de acceso (inicio de sesión y cambio obligatorio de contraseña). */
function LoginSide({ health }: { health?: Health }) {
  return <section className="login-side"><LogoSlot variant="-blanco" />
    <div className="login-mark"><div className="brand-icon"><ShieldCheck size={32} strokeWidth={1.7} /></div>
      <div><strong>SADE</strong><span>Sistema de Auditoría de Desempeño</span></div></div>
    <div className="login-bottom">{health?.demo ? 'Entorno de demostración · datos sintéticos' : `Versión ${health?.version || ''} · Uso exclusivo de la comisión`}</div></section>;
}

function Login({ onLogin, health }: { onLogin: (token: string, user: User) => void; health?: Health }) {
  const demo = health?.demo ?? false;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const authenticate = async (form: FormData) => {
    const response = await client('', () => {})<{ token: string; user: User }>('/auth/login', json('POST', {
      email: value(form, 'email'), password: String(form.get('password') ?? ''),
    }));
    onLogin(response.token, response.user);
  };
  function selectDemo(address: string) { setEmail(address); setPassword('SigedaDemo2026!'); }
  return <main className="login-shell">
    <LoginSide health={health} />
    <section className="login-content"><div className="login-panel">
      <h2>Iniciar sesión</h2>
      <p>{demo ? 'Ingrese con una cuenta de demostración para acceder a su auditoría.' : 'Ingrese con la cuenta asignada por la administración del sistema.'}</p>
      <Form onSave={authenticate} label="Ingresar">
        <Field label="Correo electrónico"><span className="icon-input"><Mail size={18} />
          <input name="email" type="email" autoComplete="username" required placeholder={demo ? 'nombre@sigeda.demo' : 'nombre@entidad.gob.pe'} value={email} onChange={(event) => setEmail(event.target.value)} /></span></Field>
        <Field label="Contraseña"><PasswordInput name="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></Field>
      </Form>
      {demo && <div className="demo-accounts"><strong>Cuentas de prueba</strong>
        <button onClick={() => selectDemo('jefe@sigeda.demo')}><span>Jefa de comisión <small>Auditoría de demostración</small></span><ArrowRight size={16} /></button>
        <button onClick={() => selectDemo('integrante@sigeda.demo')}><span>Integrante <small>Auditoría de demostración</small></span><ArrowRight size={16} /></button>
        <button onClick={() => selectDemo('supervisor@sigeda.demo')}><span>Supervisora <small>Mismas funciones que la jefa</small></span><ArrowRight size={16} /></button>
      </div>}
      <p className="login-help"><strong>¿Olvidó su contraseña?</strong> Solicite el restablecimiento a la administración del sistema.</p>
    </div></section>
  </main>;
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('sigeda.session') ?? '');
  const [user, setUser] = useState<User>();
  const [audits, setAudits] = useState<Audit[]>([]);
  const [selected, setSelected] = useState(() => sessionStorage.getItem('sigeda.audit') ?? '');
  const [current, setCurrent] = useState(route);
  const [menu, setMenu] = useState(false);
  const [auditError, setAuditError] = useState('');
  const [health, setHealth] = useState<Health>();
  const [passwordDialog, setPasswordDialog] = useState(false);
  const signOut = useCallback(() => {
    sessionStorage.removeItem('sigeda.session'); sessionStorage.removeItem('sigeda.audit');
    setToken(''); setUser(undefined); setAudits([]); setSelected('');
  }, []);
  const api = useMemo(() => client(token, signOut), [token, signOut]);
  const logout = useCallback(() => {
    api('/auth/logout', { method: 'POST' }).catch(() => undefined).finally(signOut);
  }, [api, signOut]);
  const replaceSession = useCallback((next: string, person: User) => {
    sessionStorage.setItem('sigeda.session', next); setToken(next); setUser(person); setPasswordDialog(false);
  }, []);
  useEffect(() => {
    client('', () => {})<Health>('/health').then(setHealth).catch(() => undefined);
  }, []);
  const fetchFile = useMemo(() => fileFetcher(token, signOut), [token, signOut]);
  const download = useMemo(() => downloader(fetchFile), [fetchFile]);
  const refreshAudits = useCallback(async () => {
    const entries = await api<Audit[]>('/audits');
    setAudits(entries); setAuditError('');
  }, [api]);
  useEffect(() => {
    const change = () => { setCurrent(route()); setMenu(false); window.scrollTo(0, 0); };
    addEventListener('hashchange', change);
    return () => removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    if (!token) return;
    let active = true;
    api<User>('/auth/me').then(async (person) => {
      if (!active) return;
      setUser(person);
      if (person.must_change_password) return;
      const entries = await api<Audit[]>('/audits');
      if (active) { setAudits(entries); setAuditError(''); }
    }).catch((error: Error) => { if (active) setAuditError(error.message); });
    return () => { active = false; };
  }, [api, token]);
  function selectAudit(id: string) { setSelected(id); sessionStorage.setItem('sigeda.audit', id); location.hash = '/dashboard'; }
  if (!token) return <Login health={health} onLogin={(next, person) => {
    sessionStorage.setItem('sigeda.session', next); setToken(next); setUser(person); location.hash = '/dashboard';
  }} />;
  if (user?.must_change_password) return <main className="login-shell">
    <LoginSide health={health} />
    <section className="login-content"><div className="login-panel">
      <div className="login-icon"><KeyRound size={26} /></div>
      <h2>Cambio de contraseña</h2>
      <p>La contraseña asignada es temporal. Por seguridad, defina una contraseña personal antes de continuar.</p>
      <div className="login-person"><strong>{user.name}</strong><span>{user.email}</span></div>
      <ChangePassword api={api} forced onChanged={replaceSession} />
      <p className="login-help"><button className="link-button" onClick={logout}>Cerrar sesión</button> y volver al inicio.</p>
    </div></section>
  </main>;
  const workable = audits.filter((entry) => entry.role);
  const audit = workable.find((entry) => entry.id === selected) || workable[0];
  const visible = modules;
  const navigation = user?.is_admin ? visible.map((group) => group.group === 'Administración'
    ? { ...group, items: [...group.items, ...adminModules] } : group) : visible;
  const label = navigation.flatMap((group) => group.items).find((entry) => entry.key === (['evaluacion', 'reiterativo'].includes(current.page) ? 'emitida' : current.page))?.label || 'Dashboard';
  const base = `/audits/${audit?.id}`;
  const pageProps = { api, base, download, fetchFile, detail: current.detail, audit };
  let content;
  if (current.page === 'auditorias') content = <AuditsPage api={api} audits={audits} refreshAudits={refreshAudits} selectAudit={selectAudit} user={user} />;
  else if (current.page === 'ficha' && (current.detail || audit)) content = <AuditSheetPage api={api} key={current.detail || audit?.id}
    auditId={(current.detail || audit?.id)!} user={user} onChanged={() => { refreshAudits(); }} />;
  else if (current.page === 'feriados') content = <HolidaysPage api={api} />;
  else if (current.page === 'usuarios' && user?.is_admin) content = <UsersPage api={api} currentUser={user} />;
  else if (current.page === 'costos' && user?.is_admin) content = <CostsPage api={api} download={download} />;
  else if (!audit) content = <><Heading title="Panel de control" />
    <Message kind={auditError ? 'error' : 'info'} value={auditError || (user ? 'Cree o seleccione una auditoría para comenzar.' : 'Cargando auditorías…')} /></>;
  else {
    switch (current.page) {
      case 'evaluacion': content = <EvaluationPage {...pageProps} key={`${base}-eval-${current.detail}`} />; break;
      case 'reiterativo': content = <ReiterativePage {...pageProps} key={`${base}-reit-${current.detail}`} />; break;
      case 'emitida': case 'recibida': content = current.detail
        ? <LetterSheetPage {...pageProps} key={`${base}-${current.detail}`} direction={current.page as 'emitida' | 'recibida'} />
        : <CorrespondencePage {...pageProps} key={`${base}-${current.page}`} direction={current.page as 'emitida' | 'recibida'} />; break;
      case 'tablero': content = <BoardPage {...pageProps} key={`${base}-tablero`} />; break;
      case 'papeles': content = <WorkPapersPage {...pageProps} key={base} />; break;
      case 'requerimientos': content = <RequestsPage {...pageProps} key={`${base}-${current.detail || ''}`} />; break;
      case 'matriz': content = <MatrixPage {...pageProps} key={base} />; break;
      case 'preguntas': content = <QuestionsPage {...pageProps} key={`${base}-preguntas-${current.detail || ''}`} />; break;
      case 'repositorio': content = <RepositoryPage {...pageProps} key={`${base}-${current.detail || ''}`} />; break;
      case 'buscador': content = <SearchPage {...pageProps} key={base} />; break;
      case 'procesamientos': content = <JobsPage {...pageProps} key={base} />; break;
      case 'configuracion': content = <SettingsPage {...pageProps} key={base} />; break;
      case 'importacion': content = <ImportsPage {...pageProps} key={base} />; break;
      default: content = <DashboardPage {...pageProps} key={base} />;
    }
  }
  return <div className="shell"><a className="skip-link" href="#contenido" onClick={(event) => { event.preventDefault(); document.getElementById('contenido')?.focus(); }}>Saltar al contenido</a>
    {menu && <button className="mobile-scrim" aria-label="Cerrar el menú" onClick={() => setMenu(false)} />}
    <aside className={`sidebar ${menu ? 'is-open' : ''}`}>
      <a href="#/dashboard" className="brand-link" aria-label="Inicio de SADE"><Brand /></a>
      <nav aria-label="Módulos de SADE">{navigation.map(({ group, items }) => <div className="nav-group" key={group}>
        <h2>{group}</h2>{items.map(({ key, icon: Icon, label }) => <a className={current.page === key || (key === 'emitida' && ['evaluacion', 'reiterativo'].includes(current.page)) ? 'nav-active' : ''}
          aria-current={current.page === key ? 'page' : undefined} key={key} href={`#/${key}`}><Icon size={18} strokeWidth={1.75} /><span>{label}</span></a>)}
      </div>)}</nav>
      <div className="sidebar-footer"><div className="avatar">{user?.name.split(' ').map((part) => part[0]).slice(0, 2).join('') || 'S'}</div>
        <div><strong>{user?.name || 'Sesión'}</strong><span>{audit?.role ? ROLE_LABELS[audit.role] : 'Sin auditoría'}{user?.is_admin ? ' · Admin' : ''}</span></div>
        <button className="icon-button" title="Cambiar contraseña" aria-label="Cambiar contraseña" onClick={() => setPasswordDialog(true)}><KeyRound size={17} /></button>
        <button className="icon-button" title="Cerrar sesión" aria-label="Cerrar sesión" onClick={logout}><LogOut size={17} /></button></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumb"><button className="icon-button mobile-menu" aria-label="Abrir menú" onClick={() => setMenu(!menu)}>{menu ? <X size={22} /> : <Menu size={22} />}</button>
          <LogoSlot /><span>Espacio de trabajo</span><ChevronRight size={14} /><strong>{label}</strong></div>
        <div className="top-actions"><a href="#/buscador" className="icon-button" aria-label="Buscar evidencia" title="Buscar evidencia"><Search size={20} /></a><span className="top-divider" />
          {health?.demo && <span className="demo-pill"><span /> Modo demo</span>}
          <span className="session-pill">{user?.name || 'Sesión'}<button className="exit" onClick={logout}><LogOut size={14} />Salir</button></span></div>
      </header>
      {audit && <div className="audit-bar"><div className="audit-info"><span className="audit-icon"><Building2 size={20} /></span><div><span>Auditoría activa</span><strong>{audit.name}</strong></div></div>
        <div className="audit-meta"><span>{audit.code}</span><span>{audit.period}</span><a className="audit-stage" href="#/ficha"><span />{audit.stage_label}</a></div>
        <label className="audit-switch"><span className="sr-only">Cambiar auditoría activa</span><select value={audit.id} onChange={(event) => selectAudit(event.target.value)}>
          {workable.map((entry) => <option value={entry.id} key={entry.id}>{entry.code} · {entry.name}</option>)}</select><ChevronDown size={16} /></label>
      </div>}
      <main className="main-content" id="contenido" tabIndex={-1}>{content}</main>
      <footer className="app-footer">SADE · Sistema de Auditoría de Desempeño · Contraloría General de la República</footer>
      {passwordDialog && <Modal title="Cambiar contraseña" close={() => setPasswordDialog(false)}>
        <ChangePassword api={api} onChanged={replaceSession} close={() => setPasswordDialog(false)} /></Modal>}
    </div>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);
