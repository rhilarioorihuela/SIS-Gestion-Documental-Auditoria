import '@fontsource-variable/inter';
import './style.css';
import {
  Archive, ArrowDownLeft, ArrowRight, Building2, ChevronDown, ChevronRight, ClipboardList, Database, FileUp, FolderTree,
  KeyRound, LayoutDashboard, LogOut, Menu, Milestone, ScanSearch, Search, Send, Settings2, ShieldCheck, Users, Workflow, X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { client, downloader, json } from './api';
import type { Audit, Health, User } from './api';
import { DashboardPage } from './dashboard';
import { AuditSheetPage, ROLE_LABELS } from './lifecycle';
import {
  AuditsPage, ChangePassword, CorrespondencePage, ImportsPage, JobsPage, MatrixPage, RepositoryPage,
  RequestsPage, SearchPage, SettingsPage, UsersPage, WorkPapersPage,
} from './pages';
import { Field, Form, Heading, Message, Modal, value } from './ui';

const modules = [
  { group: 'General', items: [{ key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { key: 'auditorias', label: 'Auditorías', icon: Building2 }, { key: 'ficha', label: 'Ficha y etapas', icon: Milestone }] },
  { group: 'Gestión documental', items: [
    { key: 'emitida', label: 'Correspondencia emitida', icon: Send },
    { key: 'recibida', label: 'Correspondencia recibida', icon: ArrowDownLeft },
    { key: 'papeles', label: 'Papeles de trabajo', icon: FolderTree },
    { key: 'requerimientos', label: 'Requerimientos', icon: ClipboardList },
    { key: 'matriz', label: 'Matriz de seguimiento', icon: Workflow },
    { key: 'repositorio', label: 'Repositorio documental', icon: Archive },
    { key: 'buscador', label: 'Buscador inteligente', icon: ScanSearch },
  ] },
  { group: 'Administración', items: [
    { key: 'procesamientos', label: 'Procesamientos', icon: Database },
    { key: 'importacion', label: 'Importación y migración', icon: FileUp },
    { key: 'configuracion', label: 'Configuración', icon: Settings2 },
  ] },
];

function route() {
  const [page, detail] = location.hash.replace(/^#\/?/, '').split('/');
  return { page: page || 'dashboard', detail };
}

function Brand() {
  return <div className="brand"><div className="brand-icon"><ShieldCheck size={26} strokeWidth={1.8} /></div>
    <div><strong>SIGEDA</strong><span>Gestión de evidencia</span></div></div>;
}

const adminModule = { key: 'usuarios', label: 'Usuarios', icon: Users };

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
    <section className="login-brand"><Brand /><div className="login-intro">{demo && <span className="demo-pill"><span /> Entorno de demostración</span>}
      <h1>Gestión de evidencia documental de auditoría</h1>
      <p>Registra la correspondencia, controla los plazos y consulta la evidencia de cada numeral en el espacio de tu comisión.</p>
    </div><div className="login-bottom">{demo ? 'SIGEDA · Datos sintéticos de demostración' : `SIGEDA ${health?.version || ''} · Uso exclusivo de la comisión`}</div></section>
    <section className="login-content"><div className="login-panel">
      <div className="login-icon"><ShieldCheck size={27} /></div><h2>Iniciar sesión</h2>
      <p>{demo ? 'Ingresa con una cuenta de demostración para acceder a tu auditoría.' : 'Ingresa con la cuenta asignada por la administración del sistema.'}</p>
      <Form onSave={authenticate} label="Ingresar a SIGEDA">
        <Field label="Correo electrónico"><input name="email" type="email" autoComplete="username" required placeholder={demo ? 'nombre@sigeda.demo' : 'nombre@entidad.gob.pe'} value={email} onChange={(event) => setEmail(event.target.value)} /></Field>
        <Field label="Contraseña"><input name="password" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></Field>
      </Form>
      {demo && <div className="demo-accounts"><strong>Cuentas de prueba</strong>
        <button onClick={() => selectDemo('jefe@sigeda.demo')}><span>Jefa de comisión <small>Auditoría piloto</small></span><ArrowRight size={16} /></button>
        <button onClick={() => selectDemo('integrante@sigeda.demo')}><span>Integrante <small>Segunda auditoría sintética</small></span><ArrowRight size={16} /></button>
      </div>}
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
  const download = useMemo(() => downloader(token, signOut), [token, signOut]);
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
    <section className="login-brand"><Brand /><div className="login-intro"><h1>Cambio de contraseña obligatorio</h1>
      <p>La contraseña asignada es temporal. Defina una contraseña personal para acceder a SIGEDA.</p></div></section>
    <section className="login-content"><div className="login-panel">
      <div className="login-icon"><KeyRound size={27} /></div><h2>{user.name}</h2><p>{user.email}</p>
      <ChangePassword api={api} forced onChanged={replaceSession} />
      <button className="link-button" onClick={logout}>Cerrar sesión</button>
    </div></section>
  </main>;
  const workable = audits.filter((entry) => entry.role);
  const audit = workable.find((entry) => entry.id === selected) || workable[0];
  // El supervisor solo consulta: no ve importación ni configuración de la auditoría.
  const supervisor = audit?.role === 'supervisor' && !user?.is_admin;
  const visible = supervisor ? modules.map((group) => group.group === 'Administración'
    ? { ...group, items: group.items.filter((item) => item.key === 'procesamientos') } : group) : modules;
  const navigation = user?.is_admin ? visible.map((group) => group.group === 'Administración'
    ? { ...group, items: [...group.items, adminModule] } : group) : visible;
  const label = navigation.flatMap((group) => group.items).find((entry) => entry.key === current.page)?.label || 'Dashboard';
  const base = `/audits/${audit?.id}`;
  const pageProps = { api, base, download, detail: current.detail, audit };
  let content;
  if (current.page === 'auditorias') content = <AuditsPage api={api} audits={audits} refreshAudits={refreshAudits} selectAudit={selectAudit} user={user} />;
  else if (current.page === 'ficha' && (current.detail || audit)) content = <AuditSheetPage api={api} key={current.detail || audit?.id}
    auditId={(current.detail || audit?.id)!} user={user} onChanged={() => { refreshAudits(); }} />;
  else if (current.page === 'usuarios' && user?.is_admin) content = <UsersPage api={api} currentUser={user} />;
  else if (!audit) content = <><Heading title="Panel de control" />
    <Message kind={auditError ? 'error' : 'info'} value={auditError || (user ? 'Cree o seleccione una auditoría para comenzar.' : 'Cargando auditorías…')} /></>;
  else {
    switch (current.page) {
      case 'emitida': content = <CorrespondencePage {...pageProps} key={`${base}-emitida`} direction="emitida" />; break;
      case 'recibida': content = <CorrespondencePage {...pageProps} key={`${base}-recibida`} direction="recibida" />; break;
      case 'papeles': content = <WorkPapersPage {...pageProps} key={base} />; break;
      case 'requerimientos': content = <RequestsPage {...pageProps} key={`${base}-${current.detail || ''}`} />; break;
      case 'matriz': content = <MatrixPage {...pageProps} key={base} />; break;
      case 'repositorio': content = <RepositoryPage {...pageProps} key={`${base}-${current.detail || ''}`} />; break;
      case 'buscador': content = <SearchPage {...pageProps} key={base} />; break;
      case 'procesamientos': content = <JobsPage {...pageProps} key={base} />; break;
      case 'configuracion': content = supervisor ? <Message kind="info" value="El supervisor consulta la auditoría; la configuración corresponde a la comisión." /> : <SettingsPage {...pageProps} key={base} />; break;
      case 'importacion': content = supervisor ? <Message kind="info" value="El supervisor consulta la auditoría; la importación corresponde a la comisión." /> : <ImportsPage {...pageProps} key={base} />; break;
      default: content = <DashboardPage {...pageProps} key={base} />;
    }
  }
  return <div className="shell">
    {menu && <button className="mobile-scrim" aria-label="Cerrar el menú" onClick={() => setMenu(false)} />}
    <aside className={`sidebar ${menu ? 'is-open' : ''}`}>
      <a href="#/dashboard" className="brand-link" aria-label="Inicio de SIGEDA"><Brand /></a>
      <nav aria-label="Módulos de SIGEDA">{navigation.map(({ group, items }) => <div className="nav-group" key={group}>
        <h2>{group}</h2>{items.map(({ key, icon: Icon, label }) => <a className={current.page === key ? 'nav-active' : ''}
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
          <span>Espacio de trabajo</span><ChevronRight size={14} /><strong>{label}</strong></div>
        <div className="top-actions"><a href="#/buscador" className="icon-button" aria-label="Buscar evidencia" title="Buscar evidencia"><Search size={20} /></a><span className="top-divider" />
          {health?.demo && <span className="demo-pill"><span /> Modo demo</span>}</div>
      </header>
      {audit && <div className="audit-bar"><div className="audit-info"><span className="audit-icon"><Building2 size={20} /></span><div><span>Auditoría activa</span><strong>{audit.name}</strong></div></div>
        <div className="audit-meta"><span>{audit.code}</span><span>{audit.period}</span><a className="audit-stage" href="#/ficha"><span />{audit.stage_label}</a></div>
        <label className="audit-switch"><span className="sr-only">Cambiar auditoría activa</span><select value={audit.id} onChange={(event) => selectAudit(event.target.value)}>
          {workable.map((entry) => <option value={entry.id} key={entry.id}>{entry.code} · {entry.name}</option>)}</select><ChevronDown size={16} /></label>
      </div>}
      <main className="main-content">{content}</main>
      {passwordDialog && <Modal title="Cambiar contraseña" close={() => setPasswordDialog(false)}>
        <ChangePassword api={api} onChanged={replaceSession} close={() => setPasswordDialog(false)} /></Modal>}
    </div>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);
