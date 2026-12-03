import '@fontsource-variable/inter';
import './style.css';
import {
  Archive, ArrowDownLeft, ArrowRight, Building2, ChevronDown, ChevronRight, ClipboardList, Database, FileUp,
  LayoutDashboard, LogOut, Menu, ScanSearch, Search, Send, Settings2, ShieldCheck, Workflow, X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { client, downloader, json } from './api';
import type { Audit, User } from './api';
import { DashboardPage } from './dashboard';
import {
  AuditsPage, CorrespondencePage, ImportsPage, JobsPage, MatrixPage, RepositoryPage,
  RequestsPage, SearchPage, SettingsPage,
} from './pages';
import { Field, Form, Heading, Message, value } from './ui';

const modules = [
  { group: 'General', items: [{ key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }, { key: 'auditorias', label: 'Auditorías', icon: Building2 }] },
  { group: 'Gestión documental', items: [
    { key: 'emitida', label: 'Correspondencia emitida', icon: Send },
    { key: 'recibida', label: 'Correspondencia recibida', icon: ArrowDownLeft },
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

function Login({ onLogin }: { onLogin: (token: string, user: User) => void }) {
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
    <section className="login-brand"><Brand /><div className="login-intro"><span className="demo-pill"><span /> Entorno de demostración</span>
      <h1>Gestión de evidencia documental de auditoría</h1>
      <p>Registra la correspondencia, controla los plazos y consulta la evidencia de cada numeral en el espacio de tu comisión.</p>
    </div><div className="login-bottom">SIGEDA · Datos sintéticos de demostración</div></section>
    <section className="login-content"><div className="login-panel">
      <div className="login-icon"><ShieldCheck size={27} /></div><h2>Iniciar sesión</h2><p>Ingresa con una cuenta de demostración para acceder a tu auditoría.</p>
      <Form onSave={authenticate} label="Ingresar a SIGEDA">
        <Field label="Correo electrónico"><input name="email" type="email" autoComplete="username" required placeholder="nombre@sigeda.demo" value={email} onChange={(event) => setEmail(event.target.value)} /></Field>
        <Field label="Contraseña"><input name="password" type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></Field>
      </Form>
      <div className="demo-accounts"><strong>Cuentas de prueba</strong>
        <button onClick={() => selectDemo('jefe@sigeda.demo')}><span>Jefa de comisión <small>Auditoría piloto</small></span><ArrowRight size={16} /></button>
        <button onClick={() => selectDemo('integrante@sigeda.demo')}><span>Integrante <small>Segunda auditoría sintética</small></span><ArrowRight size={16} /></button>
      </div>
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
  const signOut = useCallback(() => {
    sessionStorage.removeItem('sigeda.session'); sessionStorage.removeItem('sigeda.audit');
    setToken(''); setUser(undefined); setAudits([]); setSelected('');
  }, []);
  const api = useMemo(() => client(token, signOut), [token, signOut]);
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
    Promise.all([api<User>('/auth/me'), api<Audit[]>('/audits')]).then(([person, entries]) => {
      if (active) { setUser(person); setAudits(entries); setAuditError(''); }
    }).catch((error: Error) => { if (active) setAuditError(error.message); });
    return () => { active = false; };
  }, [api, token]);
  function selectAudit(id: string) { setSelected(id); sessionStorage.setItem('sigeda.audit', id); location.hash = '/dashboard'; }
  if (!token) return <Login onLogin={(next, person) => {
    sessionStorage.setItem('sigeda.session', next); setToken(next); setUser(person); location.hash = '/dashboard';
  }} />;
  const audit = audits.find((entry) => entry.id === selected) || audits[0];
  const label = modules.flatMap((group) => group.items).find((entry) => entry.key === current.page)?.label || 'Dashboard';
  const base = `/audits/${audit?.id}`;
  const pageProps = { api, base, download, detail: current.detail, audit };
  let content;
  if (current.page === 'auditorias') content = <AuditsPage api={api} audits={audits} refreshAudits={refreshAudits} selectAudit={selectAudit} />;
  else if (!audit) content = <><Heading title="Panel de control" />
    <Message kind={auditError ? 'error' : 'info'} value={auditError || (user ? 'Cree o seleccione una auditoría para comenzar.' : 'Cargando auditorías…')} /></>;
  else {
    switch (current.page) {
      case 'emitida': content = <CorrespondencePage {...pageProps} key={`${base}-emitida`} direction="emitida" />; break;
      case 'recibida': content = <CorrespondencePage {...pageProps} key={`${base}-recibida`} direction="recibida" />; break;
      case 'requerimientos': content = <RequestsPage {...pageProps} key={`${base}-${current.detail || ''}`} />; break;
      case 'matriz': content = <MatrixPage {...pageProps} key={base} />; break;
      case 'repositorio': content = <RepositoryPage {...pageProps} key={`${base}-${current.detail || ''}`} />; break;
      case 'buscador': content = <SearchPage {...pageProps} key={base} />; break;
      case 'procesamientos': content = <JobsPage {...pageProps} key={base} />; break;
      case 'configuracion': content = <SettingsPage {...pageProps} key={base} />; break;
      case 'importacion': content = <ImportsPage {...pageProps} key={base} />; break;
      default: content = <DashboardPage {...pageProps} key={base} />;
    }
  }
  return <div className="shell">
    {menu && <button className="mobile-scrim" aria-label="Cerrar el menú" onClick={() => setMenu(false)} />}
    <aside className={`sidebar ${menu ? 'is-open' : ''}`}>
      <a href="#/dashboard" className="brand-link" aria-label="Inicio de SIGEDA"><Brand /></a>
      <nav aria-label="Módulos de SIGEDA">{modules.map(({ group, items }) => <div className="nav-group" key={group}>
        <h2>{group}</h2>{items.map(({ key, icon: Icon, label }) => <a className={current.page === key ? 'nav-active' : ''}
          aria-current={current.page === key ? 'page' : undefined} key={key} href={`#/${key}`}><Icon size={18} strokeWidth={1.75} /><span>{label}</span></a>)}
      </div>)}</nav>
      <div className="sidebar-footer"><div className="avatar">{user?.name.split(' ').map((part) => part[0]).slice(0, 2).join('') || 'S'}</div>
        <div><strong>{user?.name || 'Sesión de demostración'}</strong><span>{audit?.role === 'jefe' ? 'Jefatura de comisión' : 'Integrante'}</span></div>
        <button className="icon-button" title="Cerrar sesión" aria-label="Cerrar sesión" onClick={signOut}><LogOut size={17} /></button></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumb"><button className="icon-button mobile-menu" aria-label="Abrir menú" onClick={() => setMenu(!menu)}>{menu ? <X size={22} /> : <Menu size={22} />}</button>
          <span>Espacio de trabajo</span><ChevronRight size={14} /><strong>{label}</strong></div>
        <div className="top-actions"><a href="#/buscador" className="icon-button" aria-label="Buscar evidencia" title="Buscar evidencia"><Search size={20} /></a><span className="top-divider" />
          <span className="demo-pill"><span /> Modo demo</span></div>
      </header>
      {audit && <div className="audit-bar"><div className="audit-info"><span className="audit-icon"><Building2 size={20} /></span><div><span>Auditoría activa</span><strong>{audit.name}</strong></div></div>
        <div className="audit-meta"><span>{audit.code}</span><span>{audit.period}</span><span className="audit-stage"><span />{audit.stage}</span></div>
        <label className="audit-switch"><span className="sr-only">Cambiar auditoría activa</span><select value={audit.id} onChange={(event) => selectAudit(event.target.value)}>
          {audits.map((entry) => <option value={entry.id} key={entry.id}>{entry.code} · {entry.name}</option>)}</select><ChevronDown size={16} /></label>
      </div>}
      <main className="main-content">{content}</main>
    </div>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);
