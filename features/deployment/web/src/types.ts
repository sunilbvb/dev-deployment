export interface WorkspaceEntry {
  path: string;
  name: string;
  exists?: boolean;
  isDefault?: boolean;
}

export interface WorkspacesResponse {
  success: boolean;
  active?: string;
  workspaces?: WorkspaceEntry[];
  error?: string;
}

export interface InspectWorkspaceResponse {
  success: boolean;
  path?: string;
  name?: string;
  layout?: string;
  isMelos?: boolean;
  isDartWorkspace?: boolean;
  apps?: AppInfo[];
  packages?: AppInfo[];
  error?: string;
}

export interface AppInfo {
  id: string;
  name: string;
  path: string;
  stack?: string;
  version?: string;
  is_package?: boolean;
  flavors?: string[];
  icon?: string;
  color?: string;
  subtitle?: string;
}

export interface CommandCard {
  id: string;
  key?: string;
  templateId: string;
  name: string;
  desc?: string;
  description?: string;
  command: string;
  platform?: string;
  category?: string;
  flavor?: string;
  runner?: string;
  configured?: boolean;
  missingReason?: string;
  supportsClean?: boolean;
  supportsGithubActions?: boolean;
  isProdUpload?: boolean;
}

export interface PipelineStep {
  name?: string;
  templateId?: string | null;
  command?: string | null;
  flavor?: string | null;
  continueOnFailure?: boolean;
  isCustom?: boolean;
  status?: string;
  jobId?: string;
  durationSeconds?: number;
  returnCode?: number;
}

export interface PipelineDef {
  id: string;
  name: string;
  flavor?: string;
  steps: PipelineStep[];
  needsConfirmation?: boolean;
  unresolvedError?: string;
}

export interface PipelineRun {
  id: string;
  app: string;
  pipelineId: string;
  name: string;
  flavor?: string;
  status: 'running' | 'stopping' | 'success' | 'error' | 'stopped';
  currentStep?: number;
  currentJobId?: string | null;
  failedStep?: number;
  durationSeconds?: number;
  steps: PipelineStep[];
  artifact?: ArtifactSummary;
}

export interface ArtifactSummary {
  type?: string;
  filename?: string;
  path?: string;
  sizeFormatted?: string;
  sizeBytes?: number;
}

export interface JobInfo {
  id: string;
  app: string;
  templateId: string;
  flavor?: string;
  command: string;
  status: 'running' | 'chaining' | 'stopping' | 'success' | 'error' | 'stopped';
  output?: string;
  error?: string;
  return_code?: number;
  durationSeconds?: number;
  chainedJobId?: string;
  artifact?: ArtifactSummary;
}

export interface HistoryEntry {
  id: string;
  type?: 'job' | 'pipeline';
  app: string;
  templateId?: string;
  pipelineId?: string;
  name?: string;
  flavor?: string;
  platform?: string;
  version?: string;
  buildNumber?: string;
  status: string;
  completedAt?: number;
  durationSeconds?: number;
  chainedJobId?: string;
  failedStep?: number;
  steps?: PipelineStep[];
  outputExcerpt?: string;
  errorExcerpt?: string;
  artifact?: ArtifactSummary;
  buildSize?: { summary?: string };
  releaseNotes?: Record<string, string>;
}

export interface DoctorCheck {
  id: string;
  category: string;
  name: string;
  status: 'pass' | 'warn' | 'fail' | 'info';
  message: string;
  hint?: string | null;
}

export interface DoctorReport {
  success: boolean;
  appId?: string;
  flavor?: string;
  overallStatus?: 'pass' | 'warn' | 'fail';
  durationMs?: number;
  summary?: { passed: number; warnings: number; failures: number; total: number };
  checks?: DoctorCheck[];
  reportMarkdown?: string;
  error?: string;
}

export interface SentinelAlert {
  type: string;
  severity: 'ok' | 'warning' | 'critical' | 'error';
  name: string;
  expiresOn?: string;
  daysRemaining?: number;
  message: string;
}

export interface SentinelReport {
  success: boolean;
  appId?: string;
  flavor?: string;
  status?: 'ok' | 'warning' | 'critical' | 'error';
  message?: string;
  alerts?: SentinelAlert[];
  apple?: Record<string, unknown>;
  android?: Record<string, unknown>;
  firebase?: {
    mismatch?: boolean;
    androidProjectId?: string;
    iosProjectId?: string;
    message?: string;
  };
  error?: string;
}

export interface QueueItem {
  id: string;
  app: string;
  type: 'command' | 'pipeline';
  templateId?: string;
  pipelineId?: string;
  name?: string;
  flavor?: string;
  runner?: string;
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled';
  workspace?: string;
  jobId?: string;
  runId?: string;
  error?: string;
  durationSeconds?: number;
}

export interface QueueStatus {
  success: boolean;
  isPaused: boolean;
  activeItemId?: string | null;
  items: QueueItem[];
  counts?: {
    total: number;
    pending: number;
    running: number;
    completed: number;
    failed: number;
    cancelled: number;
  };
}

export interface WebhookChannel {
  id?: string;
  name: string;
  url: string;
  provider: string;
  enabled: boolean;
  notifyOnSuccess: boolean;
  notifyOnFailure: boolean;
  phone?: string;
  customTemplate?: string;
  customHeaders?: string;
}

export interface AppDeployConfig {
  name?: string;
  flavors?: string[];
  apple_id?: string;
  apple_issuer_id?: string;
  apple_key_id?: string;
  team_id?: string;
  play_track?: string;
  auto_release_on_success?: boolean;
  auto_release_action?: string;
  auto_release_flavors?: string[];
  webhooks?: WebhookChannel[];
  pipelines?: PipelineDef[];
  release_locales?: string[];
  release_notes_auto?: {
    changelog?: string;
    sourceLocale?: string;
    translate?: boolean;
  };
  [key: string]: unknown;
}

export interface DeployConfig {
  apps: Record<string, AppDeployConfig>;
  workspace_webhook?: WebhookChannel;
  [key: string]: unknown;
}

export interface CredentialsStatus {
  success: boolean;
  playServiceAccount?: { configured: boolean; path?: string; clientEmail?: string; source?: string };
  appleApiKey?: { configured: boolean; keyId?: string; issuerId?: string; path?: string; source?: string };
  translator?: { configured: boolean; source?: string; plan?: string };
  error?: string;
}

export interface ReleaseNotesResponse {
  success: boolean;
  locales?: string[];
  notes?: Record<string, { text: string; source?: string; detail?: string }>;
  versions?: string[];
  lastBuildNotes?: Record<string, string>;
  auto?: {
    changelog?: string;
    sourceLocale?: string;
    translate?: boolean;
    changelogFound?: boolean;
    pending?: string[];
    translator?: { provider?: string; configured?: boolean; source?: string; plan?: string };
  };
  limits?: Record<string, number>;
  error?: string;
}

export interface KeepAwakeStatus {
  success: boolean;
  enabled: boolean;
  active: boolean;
  autoOff: boolean;
  sawActiveWork?: boolean;
  hasActiveWork?: boolean;
  workCounts?: {
    runningJobs?: number;
    runningPipelines?: number;
    queueRunning?: number;
    queuePending?: number;
    totalActive?: number;
  };
  startedAt?: number | null;
  elapsedSeconds?: number;
  lastAutoOffAt?: number | null;
  lastReason?: string;
  supported?: boolean;
  platform?: string;
  method?: string;
  note?: string;
  error?: string;
}

export interface ServerStatusInfo {
  success: boolean;
  status?: string;
  port?: number;
  pid?: number;
  uptimeSeconds?: number;
  pythonVersion?: string;
  workspaceRoot?: string;
  authToken?: string;
  keepAwake?: KeepAwakeStatus;
}

export interface TestFlightGroupInfo {
  id: string;
  name: string;
  isInternalGroup?: boolean;
  publicLinkEnabled?: boolean;
  publicLink?: string;
  bundleId?: string;
  appName?: string;
  validBuilds?: number;
  processingBuilds?: number;
  expiredBuilds?: number;
  latestBuild?: {
    version?: string;
    buildNumber?: string;
    processingState?: string;
    expired?: boolean;
    externalBuildState?: string;
    internalBuildState?: string;
  } | null;
}

export interface TestFlightMatch {
  id: string;
  kind: 'external_tester' | 'internal_user' | 'sandbox_tester';
  kindLabel: string;
  keyId?: string;
  email: string;
  firstName?: string;
  lastName?: string;
  name?: string;
  state: string;
  inviteType?: string;
  roles?: string[];
  apps?: Array<{ id?: string; name?: string; bundleId?: string }>;
  groups?: TestFlightGroupInfo[];
  canDownload?: boolean;
  blockers?: string[];
}

export interface TestFlightLookupResponse {
  success: boolean;
  configured?: boolean;
  query?: string;
  matchCount?: number;
  matches?: TestFlightMatch[];
  scannedApps?: Array<{ id?: string; name?: string; bundleId?: string }>;
  advisories?: string[];
  permissionWarnings?: string[];
  errors?: Array<{ message?: string; hint?: string; statusCode?: number }>;
  summaryText?: string;
  error?: string;
  hint?: string;
}

export interface DeviceAccessEntry {
  udid: string;
  name?: string;
  model?: string;
  deviceClass?: string;
  portalStatus?: string;
  addedDate?: string;
  inPortal: boolean;
  inIpaProfile: boolean;
  statusLabel: string;
  diagnosis: string;
}

export interface DeviceAccessResponse {
  success: boolean;
  query?: string;
  portalConfigured?: boolean;
  portalDeviceCount?: number;
  ipaDeviceCount?: number;
  deviceCount?: number;
  devices?: DeviceAccessEntry[];
  ipa?: {
    hasIpa?: boolean;
    filename?: string;
    ipaPath?: string;
    hasProvisioningProfile?: boolean;
    profile?: {
      name?: string;
      teamId?: string;
      teamName?: string;
      bundleId?: string;
      profileType?: string;
      expirationDate?: string;
    };
  };
  advisories?: string[];
  permissionWarnings?: string[];
  error?: string;
}

export interface StoreStatusResponse {
  success: boolean;
  appId?: string;
  flavor?: string;
  ios?: {
    configured?: boolean;
    apps?: Array<{ id?: string; name?: string; bundleId?: string }>;
    groups?: TestFlightGroupInfo[];
    builds?: Array<{
      id: string;
      bundleId?: string;
      version?: string;
      buildNumber?: string;
      processingState?: string;
      expired?: boolean;
      externalBuildState?: string;
      internalBuildState?: string;
      betaGroupIds?: string[];
    }>;
    warnings?: string[];
    error?: string;
  };
  android?: {
    configured?: boolean;
    packageName?: string;
    serviceAccountEmail?: string;
    tracks?: Array<{
      track: string;
      releases?: Array<{
        name?: string;
        status?: string;
        versionCodes?: string[];
        userFraction?: number;
      }>;
    }>;
    warnings?: string[];
    error?: string;
  };
  error?: string;
}
