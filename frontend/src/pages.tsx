import type { Audit, Client, Downloader } from './api';

export interface PageContext { api: Client; base: string; download: Downloader; detail?: string; audit?: Audit }

export { AuditsPage, ChangePassword, ImportsPage, SettingsPage, UsersPage } from './admin';
export { JobsPage, RepositoryPage, SearchPage } from './repository';
export { CorrespondencePage, MatrixPage, RequestsPage } from './correspondence';
export { WorkPapersPage } from './workpapers';
