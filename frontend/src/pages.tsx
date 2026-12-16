import type { Audit, Client, Downloader, FileFetcher } from './api';

export interface PageContext {
  api: Client; base: string; download: Downloader; fetchFile: FileFetcher; detail?: string; audit?: Audit;
}

export { AuditsPage, ChangePassword, ImportsPage, SettingsPage, UsersPage } from './admin';
export { JobsPage, RepositoryPage, SearchPage } from './repository';
export { CorrespondencePage, MatrixPage, RequestsPage } from './correspondence';
export { LetterSheetPage } from './letter';
export { EvaluationPage } from './evaluation';
export { BoardPage } from './board';
export { ReiterativePage } from './reiterative';
export { WorkPapersPage } from './workpapers';
