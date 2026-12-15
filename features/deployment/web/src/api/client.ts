import type {
  AppInfo,
  CommandCard,
  CredentialsStatus,
  DeployConfig,
  DoctorReport,
  DeviceAccessResponse,
  HistoryEntry,
  InspectWorkspaceResponse,
  JobInfo,
  KeepAwakeStatus,
  PipelineDef,
  PipelineRun,
  QueueStatus,
  ReleaseNotesResponse,
  SentinelReport,
  ServerStatusInfo,
  StoreStatusResponse,
  TestFlightLookupResponse,
  WorkspacesResponse,
} from '../types';

declare global {
  interface Window {
    __DEPLOYMENT_TOKEN__?: string;
  }
}

let activeWorkspacePath = '';
try {
  activeWorkspacePath = sessionStorage.getItem('active_workspace') || '';
} catch {
  // storage unavailable
}

export function getActiveWorkspace(): string {
  return activeWorkspacePath;
}

export function setActiveWorkspace(path: string): void {
  activeWorkspacePath = path;
  try {
    if (path) {
      sessionStorage.setItem('active_workspace', path);
    } else {
      sessionStorage.removeItem('active_workspace');
    }
  } catch {
    // ignore storage errors
  }
}

export function getAuthToken(): string {
  if (window.__DEPLOYMENT_TOKEN__) return window.__DEPLOYMENT_TOKEN__;
  try {
    return localStorage.getItem('deployment_auth_token') || '';
  } catch {
    return '';
  }
}

export async function apiFetch<T = Record<string, unknown>>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers || {});
  const token = getAuthToken();
  if (token && !headers.has('X-API-Token')) {
    headers.set('X-API-Token', token);
  }
  if (activeWorkspacePath && !headers.has('X-Workspace')) {
    headers.set('X-Workspace', activeWorkspacePath);
  }
  if (options.body && typeof options.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(path, { ...options, headers });
  const text = await response.text();
  try {
    return JSON.parse(text) as T;
  } catch {
    return {
      success: response.ok,
      error: text || `HTTP ${response.status}`,
    } as T;
  }
}

export const api = {
  // Server & health
  getServerHeartbeat: () => apiFetch<ServerStatusInfo>('/api/deployment/server-status'),
  getServerDetails: () => apiFetch<ServerStatusInfo>('/api/deployment/server/status'),
  getServiceStatus: () =>
    apiFetch<{ success: boolean; desktopInstalled?: boolean; systemdInstalled?: boolean }>(
      '/api/deployment/server/service-status',
    ),
  restartServer: () => apiFetch<{ success: boolean; message?: string }>('/api/deployment/server/restart', { method: 'POST', body: '{}' }),
  installDesktopLauncher: () =>
    apiFetch<{ success: boolean; path?: string; message?: string; error?: string }>(
      '/api/deployment/server/install-desktop',
      { method: 'POST', body: '{}' },
    ),
  installSystemdService: () =>
    apiFetch<{ success: boolean; path?: string; message?: string; error?: string }>(
      '/api/deployment/server/install-service',
      { method: 'POST', body: '{}' },
    ),
  getKeepAwakeStatus: () => apiFetch<KeepAwakeStatus>('/api/deployment/server/keep-awake'),
  setKeepAwake: (enabled: boolean, autoOff = true) =>
    apiFetch<KeepAwakeStatus>('/api/deployment/server/keep-awake', {
      method: 'POST',
      body: JSON.stringify({ enabled, autoOff }),
    }),

  // Workspaces
  getWorkspaces: () => apiFetch<WorkspacesResponse>('/api/deployment/workspaces'),
  pickPath: (kind: 'folder' | 'file' = 'folder') =>
    apiFetch<{ success: boolean; path?: string; cancelled?: boolean; error?: string }>('/api/deployment/pick', {
      method: 'POST',
      body: JSON.stringify({ kind }),
    }),
  inspectPath: (path: string) =>
    apiFetch<InspectWorkspaceResponse>(`/api/deployment/inspect-path?path=${encodeURIComponent(path)}`),
  allowWorkspace: (path: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/workspace/allow', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  removeWorkspace: (path: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/workspace/remove', {
      method: 'POST',
      body: JSON.stringify({ path }),
    }),
  rescanWorkspace: () =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/rescan-workspace', {
      method: 'POST',
      body: '{}',
    }),

  // Apps & Commands
  getApps: () =>
    apiFetch<{ success: boolean; apps?: AppInfo[]; packages?: AppInfo[]; error?: string }>('/api/deployment/apps'),
  getCommands: (app: string) =>
    apiFetch<{ success: boolean; commands?: CommandCard[]; error?: string }>(
      `/api/deployment/commands?app=${encodeURIComponent(app)}`,
    ),
  regenerateCommands: () =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/regenerate-commands', {
      method: 'POST',
      body: '{}',
    }),
  getTemplates: () =>
    apiFetch<{ success: boolean; templates?: Record<string, Array<{ id: string; name: string; description?: string }>> }>(
      '/api/deployment/templates',
    ),

  // Execution & History
  executeCommand: (payload: {
    app: string;
    templateId: string;
    flavor?: string;
    confirmed?: boolean;
    cleanBuild?: boolean;
    runner?: string;
    releaseNotes?: Record<string, string>;
  }) =>
    apiFetch<{
      success: boolean;
      jobId?: string;
      needsConfirmation?: boolean;
      error?: string;
      code?: string;
    }>('/api/deployment/execute', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getJob: (jobId: string) =>
    apiFetch<{ success: boolean; job?: JobInfo; error?: string }>(
      `/api/deployment/job?id=${encodeURIComponent(jobId)}`,
    ),
  stopJob: (jobId: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/job/stop', {
      method: 'POST',
      body: JSON.stringify({ jobId }),
    }),
  getHistory: (params: { app?: string; flavor?: string; status?: string; limit?: number }) => {
    const qs = new URLSearchParams({ limit: String(params.limit ?? 50) });
    if (params.app) qs.set('app', params.app);
    if (params.flavor) qs.set('flavor', params.flavor);
    if (params.status) qs.set('status', params.status);
    return apiFetch<{ success: boolean; entries?: HistoryEntry[]; error?: string }>(
      `/api/deployment/history?${qs.toString()}`,
    );
  },

  // Pipelines
  getPipelines: (app: string) =>
    apiFetch<{ success: boolean; pipelines?: PipelineDef[]; error?: string }>(
      `/api/deployment/pipelines?app=${encodeURIComponent(app)}`,
    ),
  savePipeline: (app: string, pipeline: PipelineDef) =>
    apiFetch<{ success: boolean; pipelines?: PipelineDef[]; error?: string }>('/api/deployment/pipelines/save', {
      method: 'POST',
      body: JSON.stringify({ app, pipeline }),
    }),
  deletePipeline: (app: string, pipelineId: string) =>
    apiFetch<{ success: boolean; pipelines?: PipelineDef[]; error?: string }>('/api/deployment/pipelines/delete', {
      method: 'POST',
      body: JSON.stringify({ app, pipelineId }),
    }),
  runPipeline: (payload: { app: string; pipelineId: string; flavor?: string; confirmed?: boolean }) =>
    apiFetch<{
      success: boolean;
      runId?: string;
      needsConfirmation?: boolean;
      commands?: string[];
      error?: string;
    }>('/api/deployment/pipelines/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getPipelineRun: (runId: string) =>
    apiFetch<{ success: boolean; run?: PipelineRun; error?: string }>(
      `/api/deployment/pipelines/run?id=${encodeURIComponent(runId)}`,
    ),
  stopPipelineRun: (runId: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/pipelines/stop', {
      method: 'POST',
      body: JSON.stringify({ runId }),
    }),

  // Queue
  getQueue: () => apiFetch<QueueStatus>('/api/deployment/queue'),
  addToQueue: (payload: Record<string, unknown>) =>
    apiFetch<{ success: boolean; needsConfirmation?: boolean; error?: string }>('/api/deployment/queue/add', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  removeFromQueue: (itemId: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/queue/remove', {
      method: 'POST',
      body: JSON.stringify({ itemId }),
    }),
  reorderQueue: (itemIds: string[]) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/queue/reorder', {
      method: 'POST',
      body: JSON.stringify({ itemIds }),
    }),
  clearQueue: (clearAll = false) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/queue/clear', {
      method: 'POST',
      body: JSON.stringify({ clearAll }),
    }),
  pauseQueue: () => apiFetch<{ success: boolean }>('/api/deployment/queue/pause', { method: 'POST', body: '{}' }),
  resumeQueue: () => apiFetch<{ success: boolean }>('/api/deployment/queue/resume', { method: 'POST', body: '{}' }),
  stopCurrentQueueItem: () =>
    apiFetch<{ success: boolean }>('/api/deployment/queue/stop-current', { method: 'POST', body: '{}' }),
  retryQueueItem: (itemId: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/queue/retry', {
      method: 'POST',
      body: JSON.stringify({ itemId }),
    }),

  // Diagnostics & Sentinels
  getDoctor: (app: string, flavor = 'prod') =>
    apiFetch<DoctorReport>(
      `/api/deployment/doctor?app=${encodeURIComponent(app)}&flavor=${encodeURIComponent(flavor)}`,
    ),
  getSentinel: (app = '', flavor = 'prod') => {
    const qs = new URLSearchParams();
    if (app) qs.set('app', app);
    if (flavor) qs.set('flavor', flavor);
    return apiFetch<SentinelReport>(`/api/deployment/sentinel?${qs.toString()}`);
  },
  getCacheWarmerStatus: () =>
    apiFetch<{ success: boolean; status?: string; branch?: string; lastWarm?: string }>(
      '/api/deployment/cache-warmer/status',
    ),
  triggerCacheWarm: () =>
    apiFetch<{ success: boolean; message?: string; error?: string }>('/api/deployment/cache-warmer/warm', {
      method: 'POST',
      body: '{}',
    }),

  // Artifacts, Build Size, Profiler, ADB
  getBuildSize: (params: { jobId?: string; app?: string; flavor?: string }) => {
    const qs = new URLSearchParams();
    if (params.jobId) qs.set('jobId', params.jobId);
    if (params.app) qs.set('app', params.app);
    if (params.flavor) qs.set('flavor', params.flavor);
    return apiFetch<Record<string, unknown>>(`/api/deployment/build-size?${qs.toString()}`);
  },
  getBuildProfile: (jobId?: string) =>
    apiFetch<Record<string, unknown>>(
      jobId ? `/api/deployment/job/profile?job_id=${encodeURIComponent(jobId)}` : '/api/deployment/build-profile',
    ),
  getApkInfo: (app: string, flavor: string, jobId?: string) => {
    const qs = new URLSearchParams({ app, flavor });
    if (jobId) qs.set('jobId', jobId);
    return apiFetch<Record<string, unknown>>(`/api/deployment/apk-info?${qs.toString()}`);
  },
  getIpaInfo: (app: string, flavor: string, jobId?: string) => {
    const qs = new URLSearchParams({ app, flavor });
    if (jobId) qs.set('jobId', jobId);
    return apiFetch<Record<string, unknown>>(`/api/deployment/ipa-info?${qs.toString()}`);
  },
  getAdbDevices: () => apiFetch<{ success: boolean; devices?: Array<Record<string, unknown>>; error?: string }>('/api/deployment/adb/devices'),
  connectAdb: (ip: string, port = 5555) =>
    apiFetch<{ success: boolean; message?: string; error?: string }>('/api/deployment/adb/connect', {
      method: 'POST',
      body: JSON.stringify({ ip, port }),
    }),
  pushApkAdb: (app: string, deviceIds: string[], flavor?: string) =>
    apiFetch<{ success: boolean; results?: Array<Record<string, unknown>>; error?: string }>('/api/deployment/adb/push', {
      method: 'POST',
      body: JSON.stringify({ app, deviceIds, flavor }),
    }),

  // Tools: Deep links, Security, Symbols, Version, Store Metadata, Release Notes
  getDeepLinks: (app: string, domain = '') => {
    const qs = new URLSearchParams({ app });
    if (domain) qs.set('domain', domain);
    return apiFetch<Record<string, unknown>>(`/api/deployment/deep-links?${qs.toString()}`);
  },
  getSecurityAudit: (app: string) =>
    apiFetch<Record<string, unknown>>(`/api/deployment/security/permissions?app=${encodeURIComponent(app)}`),
  getSymbols: (app: string, flavor = 'prod') =>
    apiFetch<Record<string, unknown>>(
      `/api/deployment/symbols?app=${encodeURIComponent(app)}&flavor=${encodeURIComponent(flavor)}`,
    ),
  getVersionInfo: (app: string) =>
    apiFetch<Record<string, unknown>>(`/api/deployment/version?app=${encodeURIComponent(app)}`),
  bumpVersion: (payload: { app: string; bumpType: string; customVersion?: string; customBuild?: number }) =>
    apiFetch<Record<string, unknown>>('/api/deployment/version/bump', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getVersionChangelog: (app: string) =>
    apiFetch<Record<string, unknown>>(`/api/deployment/version/changelog?app=${encodeURIComponent(app)}`),
  getMetadata: (app: string) =>
    apiFetch<Record<string, unknown>>(`/api/deployment/metadata?app=${encodeURIComponent(app)}`),
  saveMetadata: (payload: Record<string, unknown>) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/metadata/save', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getReleaseNotes: (app: string, platform: string, version = '') =>
    apiFetch<ReleaseNotesResponse>(
      `/api/deployment/release-notes?app=${encodeURIComponent(app)}&platform=${encodeURIComponent(platform)}&version=${encodeURIComponent(version)}`,
    ),
  saveReleaseNotes: (payload: { app: string; platform: string; version?: string; notes: Record<string, string> }) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/release-notes/save', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  publishReleaseNotes: (payload: {
    app: string;
    platform: string;
    version: string;
    notes: Record<string, string>;
    identifier?: string;
  }) =>
    apiFetch<{ success: boolean; message?: string; error?: string }>('/api/deployment/release-notes/publish', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  setReleaseLocales: (app: string, locales: string[]) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/release-notes/locales', {
      method: 'POST',
      body: JSON.stringify({ app, locales }),
    }),
  saveReleaseAutoConfig: (payload: { app: string; changelog: string; sourceLocale: string; translate: boolean }) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/release-notes/auto', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  translateNotes: (payload: {
    app: string;
    platform: string;
    text: string;
    sourceLocale: string;
    targets: string[];
  }) =>
    apiFetch<{ success: boolean; translations?: Record<string, string>; errors?: Record<string, string>; error?: string }>(
      '/api/deployment/release-notes/translate',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  setTranslatorKey: (key: string) =>
    apiFetch<{ success: boolean; configured?: boolean; error?: string }>('/api/deployment/release-notes/translator-key', {
      method: 'POST',
      body: JSON.stringify({ key }),
    }),
  fetchStoreLocales: (app: string, platform: string) =>
    apiFetch<{ success: boolean; locales?: string[]; error?: string }>(
      `/api/deployment/release-notes/store-locales?app=${encodeURIComponent(app)}&platform=${encodeURIComponent(platform)}`,
    ),

  // Setup & Credentials
  getDeployConfig: () => apiFetch<{ success: boolean; config?: DeployConfig; error?: string }>('/api/deployment/deploy-config'),
  saveDeployConfig: (config: DeployConfig) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/deploy-config/save', {
      method: 'POST',
      body: JSON.stringify(config),
    }),
  scanAppConfig: (app: string) =>
    apiFetch<{ success: boolean; detected?: Record<string, unknown>; error?: string }>(
      `/api/deployment/scan-config?app=${encodeURIComponent(app)}`,
    ),
  scanAllApps: () =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/scan-all', {
      method: 'POST',
      body: JSON.stringify({ force: true }),
    }),
  getCredentialsStatus: (app: string) =>
    apiFetch<CredentialsStatus>(`/api/deployment/credentials?app=${encodeURIComponent(app)}`),
  scanCredentialsFolder: (folder: string) =>
    apiFetch<{ success: boolean; found?: Array<Record<string, unknown>>; error?: string }>(
      '/api/deployment/credentials/scan',
      { method: 'POST', body: JSON.stringify({ folder }) },
    ),
  importCredentialPath: (payload: { path: string; app?: string; flavor?: string; issuerId?: string }) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/credentials/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  uploadCredentialBytes: (payload: { filename: string; contentBase64: string; app?: string; kind?: string }) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/credentials/upload', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  removeCredential: (kind: string, app?: string) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/credentials/remove', {
      method: 'POST',
      body: JSON.stringify({ kind, app }),
    }),
  testWebhook: (payload: Record<string, unknown>) =>
    apiFetch<{ success: boolean; status?: number; message?: string; error?: string }>(
      '/api/deployment/notifications/test',
      { method: 'POST', body: JSON.stringify(payload) },
    ),

  // GitHub Actions
  getGithubStatus: () => apiFetch<Record<string, unknown>>('/api/deployment/github/status'),
  saveGithubConfig: (payload: Record<string, unknown>) =>
    apiFetch<{ success: boolean; error?: string }>('/api/deployment/github/config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  installGithubTemplate: () =>
    apiFetch<{ success: boolean; path?: string; error?: string }>('/api/deployment/github/install-template', {
      method: 'POST',
      body: '{}',
    }),

  // Docs
  getDocsList: () =>
    apiFetch<{ success: boolean; docs?: Array<{ id: string; title: string; category?: string; filename?: string }> }>(
      '/api/deployment/docs/list',
    ),
  getDocContent: (docId: string) =>
    apiFetch<{ success: boolean; title?: string; content?: string; filename?: string; error?: string }>(
      `/api/deployment/docs?doc=${encodeURIComponent(docId)}`,
    ),

  // Store Access, TestFlight & Devices
  lookupTestflightAccount: (params: { query?: string; app?: string; flavor?: string; sandbox?: boolean }) => {
    const qs = new URLSearchParams();
    if (params.query) qs.set('q', params.query);
    if (params.app) qs.set('app', params.app);
    if (params.flavor) qs.set('flavor', params.flavor);
    if (params.sandbox) qs.set('sandbox', '1');
    return apiFetch<TestFlightLookupResponse>(`/api/deployment/store/testflight-lookup?${qs.toString()}`);
  },
  checkIosDeviceAccess: (params: { query?: string; app?: string; flavor?: string }) => {
    const qs = new URLSearchParams();
    if (params.query) qs.set('q', params.query);
    if (params.app) qs.set('app', params.app);
    if (params.flavor) qs.set('flavor', params.flavor);
    return apiFetch<DeviceAccessResponse>(`/api/deployment/store/devices?${qs.toString()}`);
  },
  getStoreDistributionStatus: (app: string, flavor = 'prod') =>
    apiFetch<StoreStatusResponse>(
      `/api/deployment/store/status?app=${encodeURIComponent(app)}&flavor=${encodeURIComponent(flavor)}`,
    ),
  inviteTestflightTester: (payload: {
    app: string;
    email: string;
    firstName?: string;
    lastName?: string;
    groupName?: string;
    resend?: boolean;
    confirmed?: boolean;
    flavor?: string;
  }) =>
    apiFetch<{
      success: boolean;
      needsConfirmation?: boolean;
      message?: string;
      error?: string;
      hint?: string;
    }>('/api/deployment/store/testflight-invite', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
