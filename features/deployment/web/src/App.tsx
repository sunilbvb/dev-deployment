import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AppShell,
  Badge,
  Banner,
  Button,
  Card,
  ClickableCard,
  EmptyState,
  Grid,
  HStack,
  Heading,
  LayerProvider,
  SegmentedControl,
  SegmentedControlItem,
  SideNav,
  SideNavItem,
  SideNavSection,
  StatusDot,
  Text,
  Theme,
  ToggleButton,
  TopNav,
  TopNavHeading,
  VStack,
  useToast,
} from '@astryxdesign/core';
import { neutralTheme } from '@astryxdesign/theme-neutral/built';
import {
  Activity,
  BookOpen,
  Coffee,
  FileText,
  FolderGit2,
  FolderPlus,
  Layers,
  Link2,
  Moon,
  Package,
  QrCode,
  Rocket,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Stethoscope,
  Sun,
  Tag,
  Trash2,
  Users,
  Wrench,
  Zap,
} from 'lucide-react';
import { api, getActiveWorkspace, setActiveWorkspace } from './api/client';
import { ConfigureDialog } from './components/ConfigureDialog';
import { ExecutionPanel, type TerminalLine } from './components/ExecutionPanel';
import { ImportProjectDialog } from './components/ImportProjectDialog';
import { ToolsModals, type ActiveToolModal } from './components/ToolsModals';
import type {
  AppInfo,
  CommandCard,
  KeepAwakeStatus,
  PipelineDef,
  QueueStatus,
  SentinelReport,
  WorkspaceEntry,
} from './types';

const DEMO_APPS: AppInfo[] = [
  {
    id: 'consumer_app',
    name: 'Consumer App',
    path: '/demo/apps/consumer_app',
    stack: 'flutter',
    version: '2.4.1+108',
    flavors: ['dev', 'qa', 'prod'],
  },
  {
    id: 'rider_app',
    name: 'Rider App',
    path: '/demo/apps/rider_app',
    stack: 'flutter',
    version: '1.9.0+52',
    flavors: ['dev', 'qa', 'prod'],
  },
];

const DEMO_COMMANDS: CommandCard[] = [
  {
    id: 'demo_build_apk',
    templateId: 'build_apk',
    name: 'Build APK',
    desc: 'Build release APK for selected flavor',
    command: 'flutter build apk --release --flavor dev',
    platform: 'android',
    flavor: 'any',
    configured: true,
    supportsClean: true,
  },
  {
    id: 'demo_deploy_aab',
    templateId: 'deploy_aab',
    name: 'Build & Upload AAB',
    desc: 'Build + publish AAB to Google Play internal testing',
    command: 'flutter build appbundle --release --flavor prod && fastlane android upload_android',
    platform: 'android',
    flavor: 'any',
    configured: true,
    supportsClean: true,
    supportsGithubActions: true,
  },
  {
    id: 'demo_build_ipa',
    templateId: 'build_ipa',
    name: 'Build IPA',
    desc: 'Build release IPA for selected flavor',
    command: 'flutter build ipa --release --flavor dev',
    platform: 'ios',
    flavor: 'any',
    configured: true,
    supportsClean: true,
  },
  {
    id: 'demo_release_preview',
    templateId: 'release_preview',
    name: 'Preview Changelog (Dry-run)',
    desc: 'Analyze commits and preview release notes',
    command: 'dart release_changelog_tagger.dart --mode=preview',
    platform: 'release',
    flavor: 'any',
    configured: true,
  },
];

const PLATFORM_GROUPS: Record<string, { label: string; badge: 'info' | 'success' | 'purple' | 'orange' | 'neutral' }> = {
  ios: { label: 'iOS', badge: 'neutral' },
  android: { label: 'Android', badge: 'success' },
  combined: { label: 'Combined Deploy', badge: 'info' },
  release: { label: 'Release & Versioning', badge: 'purple' },
  utility: { label: 'Utilities', badge: 'orange' },
};

function DashboardContent({
  themeMode,
  onToggleTheme,
}: {
  themeMode: 'dark' | 'light';
  onToggleTheme: () => void;
}) {
  const showToast = useToast();

  const [serverOnline, setServerOnline] = useState<boolean | null>(null);
  const [isDemoMode, setIsDemoMode] = useState(false);
  const [workspaces, setWorkspaces] = useState<WorkspaceEntry[]>([]);
  const [activeWs, setActiveWs] = useState<string>(getActiveWorkspace());
  const [apps, setApps] = useState<AppInfo[]>([]);
  const [packages, setPackages] = useState<AppInfo[]>([]);
  const [selectedApp, setSelectedApp] = useState('');
  const [commands, setCommands] = useState<CommandCard[]>([]);
  const [pipelines, setPipelines] = useState<PipelineDef[]>([]);
  const [selectedEnv, setSelectedEnv] = useState('dev');
  const [selectedCommand, setSelectedCommand] = useState<CommandCard | null>(null);
  const [selectedPipeline, setSelectedPipeline] = useState<PipelineDef | null>(null);

  const [sentinel, setSentinel] = useState<SentinelReport | null>(null);
  const [queueStatus, setQueueStatus] = useState<QueueStatus | null>(null);
  const [cacheWarmText, setCacheWarmText] = useState('Idle');
  const [keepAwake, setKeepAwake] = useState<KeepAwakeStatus | null>(null);
  const [keepAwakePending, setKeepAwakePending] = useState(false);
  const keepAwakePrevRef = useRef<{ enabled: boolean; lastAutoOffAt: number | null }>({
    enabled: false,
    lastAutoOffAt: null,
  });
  const isDemoModeRef = useRef(isDemoMode);
  isDemoModeRef.current = isDemoMode;

  // Active execution state
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [activePipelineRunId, setActivePipelineRunId] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [terminalLines, setTerminalLines] = useState<TerminalLine[]>([]);
  const lineCounterRef = useRef(1);
  const timerRef = useRef<number | null>(null);
  const pollRef = useRef<number | null>(null);
  const stdoutLenRef = useRef(0);
  const stderrLenRef = useRef(0);
  const pipeStepRef = useRef(0);

  // Modals
  const [importOpen, setImportOpen] = useState(false);
  const [configureOpen, setConfigureOpen] = useState(false);
  const [activeToolModal, setActiveToolModal] = useState<ActiveToolModal>(null);
  const [toolTargetJobId, setToolTargetJobId] = useState<string | undefined>(undefined);

  const [confirmModal, setConfirmModal] = useState<{
    open: boolean;
    title: string;
    description: string;
    commands: string[];
    isPipeline: boolean;
    pendingOpts?: { cleanBuild: boolean; runner: string; releaseNotes?: Record<string, string> };
  }>({
    open: false,
    title: '',
    description: '',
    commands: [],
    isPipeline: false,
  });

  const appendLines = useCallback((lines: Array<{ text: string; kind?: TerminalLine['kind'] }>) => {
    setTerminalLines((prev) => [
      ...prev,
      ...lines.map((l) => ({ id: lineCounterRef.current++, text: l.text, kind: l.kind })),
    ]);
  }, []);

  const stopTimersAndPolling = useCallback(() => {
    if (timerRef.current) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (pollRef.current) {
      window.clearTimeout(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  const startTimer = useCallback(() => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    const started = Date.now();
    setElapsedSeconds(0);
    timerRef.current = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - started) / 1000));
    }, 1000);
  }, []);

  const applyKeepAwakeSnapshot = useCallback(
    (next: KeepAwakeStatus | null) => {
      if (!next) {
        keepAwakePrevRef.current = { enabled: false, lastAutoOffAt: null };
        setKeepAwake(null);
        return;
      }
      const prev = keepAwakePrevRef.current;
      const nextAutoOffAt = next.lastAutoOffAt ?? null;
      if (
        prev.enabled &&
        !next.enabled &&
        next.lastReason === 'auto_off_builds_finished' &&
        nextAutoOffAt &&
        nextAutoOffAt !== prev.lastAutoOffAt
      ) {
        showToast({ body: '☕ Builds finished — Keep Awake auto-toggled off so system can sleep' });
      }
      keepAwakePrevRef.current = { enabled: Boolean(next.enabled), lastAutoOffAt: nextAutoOffAt };
      setKeepAwake(next);
    },
    [showToast],
  );

  const refreshKeepAwake = useCallback(async () => {
    if (isDemoMode) return;
    try {
      const res = await api.getKeepAwakeStatus();
      if (res && res.success !== false) applyKeepAwakeSnapshot(res);
    } catch {
      // ignore transient errors
    }
  }, [applyKeepAwakeSnapshot, isDemoMode]);

  const handleToggleKeepAwake = useCallback(
    async (nextEnabled: boolean) => {
      if (keepAwakePending) return;
      if (isDemoMode) {
        applyKeepAwakeSnapshot({
          success: true,
          enabled: nextEnabled,
          active: nextEnabled,
          autoOff: true,
          hasActiveWork: Boolean(activeJobId || activePipelineRunId),
          supported: true,
          method: 'demo-simulator',
          lastReason: 'manual',
        });
        showToast({
          body: nextEnabled
            ? '☕ Keep Awake enabled (demo) — will auto-toggle off after build finishes'
            : '💤 Keep Awake turned off (demo)',
        });
        return;
      }
      if (!serverOnline) {
        showToast({ body: 'Start the local server to use Keep Awake', type: 'error' });
        return;
      }
      setKeepAwakePending(true);
      try {
        const res = await api.setKeepAwake(nextEnabled, true);
        applyKeepAwakeSnapshot(res);
        if (res.success) {
          showToast({
            body: res.enabled
              ? res.hasActiveWork
                ? '☕ Keep Awake enabled — system stays awake until builds finish'
                : '☕ Keep Awake armed — will auto-toggle off after your build finishes'
              : '💤 Keep Awake turned off — normal system sleep restored',
          });
        } else {
          showToast({ body: res.error || 'Keep Awake unavailable on this host', type: 'error' });
        }
      } finally {
        setKeepAwakePending(false);
      }
    },
    [activeJobId, activePipelineRunId, applyKeepAwakeSnapshot, isDemoMode, keepAwakePending, serverOnline, showToast],
  );

  const finishExecution = useCallback(
    (finalDuration?: number) => {
      stopTimersAndPolling();
      setActiveJobId(null);
      setActivePipelineRunId(null);
      if (finalDuration != null) {
        setElapsedSeconds(finalDuration);
        appendLines([{ text: `⏱ Total time: ${finalDuration}s`, kind: 'muted' }]);
      }
      if (isDemoMode) {
        if (keepAwakePrevRef.current.enabled) {
          applyKeepAwakeSnapshot({
            success: true,
            enabled: false,
            active: false,
            autoOff: true,
            hasActiveWork: false,
            supported: true,
            method: 'demo-simulator',
            lastReason: 'auto_off_builds_finished',
            lastAutoOffAt: Date.now(),
          });
        }
      } else {
        void refreshKeepAwake();
      }
    },
    [appendLines, applyKeepAwakeSnapshot, isDemoMode, refreshKeepAwake, stopTimersAndPolling],
  );

  const refreshQueue = useCallback(async () => {
    if (isDemoMode) return;
    const res = await api.getQueue();
    if (res.success) setQueueStatus(res);
  }, [isDemoMode]);

  const loadAppCommands = useCallback(
    async (appId: string) => {
      if (!appId) {
        setCommands([]);
        setPipelines([]);
        return;
      }
      if (isDemoMode) {
        setCommands(DEMO_COMMANDS);
        setPipelines([]);
        return;
      }
      const [cmdRes, pipeRes] = await Promise.all([api.getCommands(appId), api.getPipelines(appId)]);
      const cmds = cmdRes.commands || [];
      setCommands(cmds);
      setPipelines(pipeRes.pipelines || []);
      const appObj = apps.find((a) => a.id === appId);
      const appFlavors = appObj?.flavors || [];
      if (appFlavors.length > 0 && !appFlavors.includes(selectedEnv)) {
        setSelectedEnv(appFlavors[0]);
      }
    },
    [apps, isDemoMode, selectedEnv],
  );

  const loadWorkspaceData = useCallback(async () => {
    const [wsRes, appsRes, sentRes, cwRes] = await Promise.all([
      api.getWorkspaces(),
      api.getApps(),
      api.getSentinel(),
      api.getCacheWarmerStatus(),
    ]);
    if (wsRes.success) {
      const list = wsRes.workspaces || [];
      setWorkspaces(list);
      if (!getActiveWorkspace() && wsRes.active) {
        setActiveWorkspace(wsRes.active);
        setActiveWs(wsRes.active);
      }
    }
    const allItems = appsRes.apps || [];
    const deployables = allItems.filter((a) => !a.is_package);
    const pkgItems = [...allItems.filter((a) => a.is_package), ...(appsRes.packages || [])];
    setApps(deployables);
    setPackages(pkgItems);
    if (sentRes.success) setSentinel(sentRes);
    if (cwRes.success && cwRes.status) setCacheWarmText(cwRes.status);

    const nextApp =
      (selectedApp && deployables.some((a) => a.id === selectedApp) && selectedApp) ||
      deployables[0]?.id ||
      '';
    setSelectedApp(nextApp);
    if (nextApp) {
      const [cmdRes, pipeRes] = await Promise.all([api.getCommands(nextApp), api.getPipelines(nextApp)]);
      setCommands(cmdRes.commands || []);
      setPipelines(pipeRes.pipelines || []);
      const fl = deployables.find((a) => a.id === nextApp)?.flavors || [];
      if (fl.length > 0 && !fl.includes(selectedEnv)) setSelectedEnv(fl[0]);
    } else {
      setCommands([]);
      setPipelines([]);
    }
    refreshQueue();
  }, [refreshQueue, selectedApp, selectedEnv]);

  const checkServer = useCallback(async () => {
    try {
      const res = await api.getServerHeartbeat();
      if (res.status === 'online') {
        if (res.authToken && !window.__DEPLOYMENT_TOKEN__) {
          window.__DEPLOYMENT_TOKEN__ = res.authToken;
        }
        setServerOnline(true);
        setIsDemoMode(false);
        if (res.keepAwake) applyKeepAwakeSnapshot(res.keepAwake);
        await loadWorkspaceData();
        return;
      }
    } catch {
      // server offline
    }
    setServerOnline(false);
    applyKeepAwakeSnapshot(null);
  }, [applyKeepAwakeSnapshot, loadWorkspaceData]);

  useEffect(() => {
    checkServer();
    const hb = window.setInterval(async () => {
      if (isDemoModeRef.current) return;
      try {
        const res = await api.getServerHeartbeat();
        if (res.status === 'online') {
          if (res.keepAwake) applyKeepAwakeSnapshot(res.keepAwake);
        }
      } catch {
        // ignore transient heartbeat errors
      }
    }, 3500);
    return () => {
      window.clearInterval(hb);
      stopTimersAndPolling();
    };
  }, []);

  const currentAppObj = useMemo(() => apps.find((a) => a.id === selectedApp), [apps, selectedApp]);
  const appFlavors = currentAppObj?.flavors || [];
  const hasMultipleEnvs = appFlavors.length > 1;
  const effectiveFlavors = appFlavors.length > 0 ? appFlavors : ['dev', 'qa', 'prod'];

  const visibleCommands = useMemo(() => {
    return commands.filter((c) => {
      if (!hasMultipleEnvs) return true;
      return !c.flavor || c.flavor === 'any' || c.flavor === 'default' || c.flavor === selectedEnv;
    });
  }, [commands, hasMultipleEnvs, selectedEnv]);

  const visiblePipelines = useMemo(() => {
    return pipelines.filter((p) => {
      if (!hasMultipleEnvs) return true;
      return !p.flavor || p.flavor === 'any' || p.flavor === selectedEnv;
    });
  }, [pipelines, hasMultipleEnvs, selectedEnv]);

  const groupedCommands = useMemo(() => {
    const map = new Map<string, CommandCard[]>();
    for (const c of visibleCommands) {
      const key = c.platform || c.category || 'utility';
      const arr = map.get(key) || [];
      arr.push(c);
      map.set(key, arr);
    }
    return Array.from(map.entries());
  }, [visibleCommands]);

  const startDemoMode = () => {
    setIsDemoMode(true);
    setApps(DEMO_APPS);
    setPackages([{ id: 'core_ui', name: 'core_ui (package)', path: '/demo/packages/core_ui', is_package: true }]);
    setSelectedApp(DEMO_APPS[0].id);
    setCommands(DEMO_COMMANDS);
    setSelectedCommand(DEMO_COMMANDS[0]);
    setSelectedPipeline(null);
    showToast({ body: 'Interactive Demo Mode active' });
  };

  const pollJob = useCallback(
    async (jobId: string) => {
      const res = await api.getJob(jobId);
      if (!res.success || !res.job) {
        appendLines([{ text: res.error || 'Failed to poll job', kind: 'error' }]);
        finishExecution();
        return;
      }
      const job = res.job;
      if (job.output && job.output.length > stdoutLenRef.current) {
        const chunk = job.output.slice(stdoutLenRef.current).split('\n').filter((l) => l.trim());
        appendLines(chunk.map((t) => ({ text: t })));
        stdoutLenRef.current = job.output.length;
      }
      if (job.error && job.error.length > stderrLenRef.current) {
        const chunk = job.error.slice(stderrLenRef.current).split('\n').filter((l) => l.trim());
        appendLines(chunk.map((t) => ({ text: `[stderr] ${t}`, kind: 'error' as const })));
        stderrLenRef.current = job.error.length;
      }
      if (job.status === 'running' || job.status === 'chaining' || job.status === 'stopping') {
        pollRef.current = window.setTimeout(() => pollJob(jobId), 850);
        return;
      }
      if (job.chainedJobId) {
        appendLines([{ text: `Chaining to auto-release job ${job.chainedJobId}...`, kind: 'header' }]);
        stdoutLenRef.current = 0;
        stderrLenRef.current = 0;
        setActiveJobId(job.chainedJobId);
        pollRef.current = window.setTimeout(() => pollJob(job.chainedJobId!), 500);
        return;
      }
      if (job.status === 'success') {
        appendLines([{ text: `✔ Job completed successfully (${job.id})`, kind: 'success' }]);
        showToast({ body: `${job.templateId} succeeded` });
      } else if (job.status === 'stopped') {
        appendLines([{ text: `■ Job stopped (${job.id})`, kind: 'warning' }]);
      } else {
        appendLines([{ text: `✖ Job failed (exit ${job.return_code ?? 'error'})`, kind: 'error' }]);
        showToast({ body: `${job.templateId} failed`, type: 'error' });
      }
      finishExecution(job.durationSeconds);
      loadAppCommands(selectedApp);
    },
    [appendLines, finishExecution, loadAppCommands, selectedApp, showToast],
  );

  const pollPipeline = useCallback(
    async (runId: string) => {
      const res = await api.getPipelineRun(runId);
      if (!res.success || !res.run) {
        appendLines([{ text: res.error || 'Failed to poll pipeline', kind: 'error' }]);
        finishExecution();
        return;
      }
      const run = res.run;
      if (run.currentStep && run.currentStep !== pipeStepRef.current) {
        pipeStepRef.current = run.currentStep;
        const stepObj = run.steps[run.currentStep - 1];
        appendLines([
          {
            text: `════ Step ${run.currentStep}/${run.steps.length} · ${stepObj?.name || stepObj?.templateId || 'Step'} ════`,
            kind: 'header',
          },
        ]);
        stdoutLenRef.current = 0;
        stderrLenRef.current = 0;
      }
      if (run.currentJobId) {
        const jRes = await api.getJob(run.currentJobId);
        const job = jRes.job;
        if (job) {
          if (job.output && job.output.length > stdoutLenRef.current) {
            const chunk = job.output.slice(stdoutLenRef.current).split('\n').filter((l) => l.trim());
            appendLines(chunk.map((t) => ({ text: t })));
            stdoutLenRef.current = job.output.length;
          }
          if (job.error && job.error.length > stderrLenRef.current) {
            const chunk = job.error.slice(stderrLenRef.current).split('\n').filter((l) => l.trim());
            appendLines(chunk.map((t) => ({ text: `[stderr] ${t}`, kind: 'error' as const })));
            stderrLenRef.current = job.error.length;
          }
        }
      }
      if (run.status === 'running' || run.status === 'stopping') {
        pollRef.current = window.setTimeout(() => pollPipeline(runId), 900);
        return;
      }
      if (run.status === 'success') {
        appendLines([{ text: `✔ Pipeline "${run.name}" completed`, kind: 'success' }]);
        showToast({ body: `Pipeline "${run.name}" completed` });
      } else if (run.status === 'stopped') {
        appendLines([{ text: `■ Pipeline "${run.name}" stopped`, kind: 'warning' }]);
      } else {
        appendLines([{ text: `✖ Pipeline failed at step ${run.failedStep || '?'}`, kind: 'error' }]);
        showToast({ body: `Pipeline "${run.name}" failed`, type: 'error' });
      }
      finishExecution(run.durationSeconds);
    },
    [appendLines, finishExecution, showToast],
  );

  const handleExecuteCommand = async (opts: {
    confirmed: boolean;
    cleanBuild: boolean;
    runner: string;
    releaseNotes?: Record<string, string>;
  }) => {
    if (!selectedCommand || !selectedApp) return;
    if (isDemoMode) {
      stdoutLenRef.current = 0;
      startTimer();
      appendLines([
        { text: `$ ${selectedCommand.command}`, kind: 'header' },
        { text: '[demo] Resolving dependencies...' },
        { text: '[demo] Compiling release artifact...' },
        { text: '✔ [demo] Build finished cleanly.', kind: 'success' },
      ]);
      window.setTimeout(() => finishExecution(2), 900);
      return;
    }

    stdoutLenRef.current = 0;
    stderrLenRef.current = 0;
    const flavorToSend = hasMultipleEnvs ? selectedEnv : '';
    const res = await api.executeCommand({
      app: selectedApp,
      templateId: selectedCommand.templateId,
      flavor: flavorToSend,
      confirmed: opts.confirmed,
      cleanBuild: opts.cleanBuild,
      runner: opts.runner,
      releaseNotes: opts.releaseNotes,
    });
    if (!res.success && res.needsConfirmation) {
      setConfirmModal({
        open: true,
        title: `Confirm Production Deploy (${selectedApp})`,
        description: res.error || 'This command uploads to a store or pushes to git.',
        commands: [selectedCommand.command],
        isPipeline: false,
        pendingOpts: opts,
      });
      return;
    }
    if (!res.success || !res.jobId) {
      showToast({ body: res.error || 'Failed to start job', type: 'error' });
      appendLines([{ text: res.error || 'Failed to start job', kind: 'error' }]);
      return;
    }
    setActiveJobId(res.jobId);
    startTimer();
    appendLines([{ text: `▶ Started ${selectedCommand.name} (#${res.jobId})`, kind: 'header' }]);
    pollJob(res.jobId);
  };

  const handleExecutePipeline = async (confirmed: boolean) => {
    if (!selectedPipeline || !selectedApp) return;
    stdoutLenRef.current = 0;
    stderrLenRef.current = 0;
    pipeStepRef.current = 0;
    const res = await api.runPipeline({
      app: selectedApp,
      pipelineId: selectedPipeline.id,
      flavor: selectedPipeline.flavor || (hasMultipleEnvs ? selectedEnv : ''),
      confirmed,
    });
    if (!res.success && res.needsConfirmation) {
      setConfirmModal({
        open: true,
        title: `Confirm Pipeline (${selectedPipeline.name})`,
        description: 'This pipeline contains production store uploads, git pushes, or custom shell steps:',
        commands: res.commands || [],
        isPipeline: true,
      });
      return;
    }
    if (!res.success || !res.runId) {
      showToast({ body: res.error || 'Failed to start pipeline', type: 'error' });
      return;
    }
    setActivePipelineRunId(res.runId);
    startTimer();
    appendLines([{ text: `▶ Started pipeline "${selectedPipeline.name}" (#${res.runId})`, kind: 'header' }]);
    pollPipeline(res.runId);
  };

  const handleStopActive = async () => {
    if (activePipelineRunId) {
      await api.stopPipelineRun(activePipelineRunId);
      appendLines([{ text: 'Stopping pipeline...', kind: 'warning' }]);
    } else if (activeJobId) {
      await api.stopJob(activeJobId);
      appendLines([{ text: 'Stopping job...', kind: 'warning' }]);
    }
  };

  const switchWorkspace = async (wsPath: string) => {
    setActiveWorkspace(wsPath);
    setActiveWs(wsPath);
    setSelectedCommand(null);
    setSelectedPipeline(null);
    await loadWorkspaceData();
  };

  const pendingQueueCount = (queueStatus?.items || []).filter(
    (x) => x.status === 'pending' || x.status === 'running',
  ).length;

  const sideNav = (
    <SideNav
      topContent={
        <Button
          label="Import Project"
          variant="primary"
          size="sm"
          width="100%"
          icon={<FolderPlus size={15} />}
          isDisabled={!serverOnline}
          onClick={() => setImportOpen(true)}
        />
      }
      footer={
        <HStack justify="between" align="center" width="100%">
          <Text type="supporting" color="secondary">
            {themeMode === 'dark' ? 'Dark Theme' : 'Light Theme'}
          </Text>
          <Button
            label={themeMode === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            isIconOnly
            size="sm"
            variant="ghost"
            icon={themeMode === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            onClick={onToggleTheme}
          />
        </HStack>
      }
    >
      <SideNavSection title="Projects">
        {workspaces.length === 0 ? (
          <SideNavItem label={isDemoMode ? 'Demo Monorepo' : 'Current Workspace'} icon={<FolderGit2 size={15} />} isSelected />
        ) : (
          workspaces.map((ws) => (
            <SideNavItem
              key={ws.path}
              label={ws.name || ws.path}
              icon={<FolderGit2 size={15} />}
              isSelected={ws.path === activeWs}
              onClick={() => switchWorkspace(ws.path)}
              actions={
                workspaces.length > 1 ? (
                  <Button
                    label={`Remove ${ws.name}`}
                    isIconOnly
                    size="sm"
                    variant="ghost"
                    icon={<Trash2 size={13} />}
                    onClick={async (e) => {
                      e.stopPropagation();
                      const res = await api.removeWorkspace(ws.path);
                      if (!res.success) {
                        showToast({ body: res.error || 'Cannot remove workspace', type: 'error' });
                        return;
                      }
                      if (ws.path === activeWs) {
                        const fallback = workspaces.find((x) => x.path !== ws.path)?.path || '';
                        setActiveWorkspace(fallback);
                        setActiveWs(fallback);
                      }
                      loadWorkspaceData();
                    }}
                  />
                ) : undefined
              }
            />
          ))
        )}
      </SideNavSection>

      <SideNavSection title={`Apps (${apps.length})`}>
        {apps.map((app) => (
          <SideNavItem
            key={app.id}
            label={app.name || app.id}
            icon={<Smartphone size={15} />}
            isSelected={app.id === selectedApp}
            onClick={() => {
              setSelectedApp(app.id);
              setSelectedCommand(null);
              setSelectedPipeline(null);
              loadAppCommands(app.id);
            }}
            endContent={app.version ? <Badge variant="neutral" label={app.version} /> : undefined}
          />
        ))}
      </SideNavSection>

      {packages.length > 0 && (
        <SideNavSection title={`Packages (${packages.length})`}>
          {packages.map((p) => (
            <SideNavItem key={p.id} label={p.name || p.id} icon={<Package size={15} />} isDisabled />
          ))}
        </SideNavSection>
      )}

      <SideNavSection title="Tools & Diagnostics">
        <SideNavItem label="App Doctor" icon={<Stethoscope size={15} />} onClick={() => setActiveToolModal('doctor')} />
        <SideNavItem label="Expiry Sentinel" icon={<ShieldAlert size={15} />} onClick={() => setActiveToolModal('sentinel')} />
        <SideNavItem label="Build Size & Profiler" icon={<Activity size={15} />} onClick={() => setActiveToolModal('build_inspect')} />
        <SideNavItem label="QR & Wireless ADB" icon={<QrCode size={15} />} onClick={() => setActiveToolModal('artifacts')} />
        <SideNavItem label="Deep Links" icon={<Link2 size={15} />} onClick={() => setActiveToolModal('deep_links')} />
        <SideNavItem label="Symbol Vault" icon={<Wrench size={15} />} onClick={() => setActiveToolModal('symbols')} />
        <SideNavItem label="Version & Changelog" icon={<Tag size={15} />} onClick={() => setActiveToolModal('version')} />
        <SideNavItem label="Store Metadata" icon={<FileText size={15} />} onClick={() => setActiveToolModal('metadata')} />
        <SideNavItem label="Store & Testers" icon={<Users size={15} />} onClick={() => setActiveToolModal('store_access')} />
        <SideNavItem label="Security Audit" icon={<ShieldCheck size={15} />} onClick={() => setActiveToolModal('security')} />
        <SideNavItem label="Docs & Guides" icon={<BookOpen size={15} />} onClick={() => setActiveToolModal('docs')} />
      </SideNavSection>
    </SideNav>
  );

  const topNav = (
    <TopNav
      label="Console navigation"
      heading={<TopNavHeading heading="Dev Deployment Console" subheading="Astryx UI · Port 18112" />}
      endContent={
        <HStack gap={2} align="center">
          <Button
            label={serverOnline ? 'Online' : serverOnline === false ? 'Offline' : 'Checking...'}
            size="sm"
            variant="ghost"
            icon={
              <StatusDot
                variant={serverOnline ? 'success' : serverOnline === false ? 'error' : 'neutral'}
                label={serverOnline ? 'Online' : 'Offline'}
                isPulsing={Boolean(serverOnline)}
              />
            }
            onClick={() => setActiveToolModal('server')}
          />
          {sentinel && (
            <Button
              label={`Sentinel: ${(sentinel.status || 'ok').toUpperCase()}`}
              size="sm"
              variant="ghost"
              icon={<ShieldAlert size={14} />}
              onClick={() => setActiveToolModal('sentinel')}
            />
          )}
          <Button
            label={`Cache: ${cacheWarmText}`}
            size="sm"
            variant="ghost"
            icon={<Zap size={14} />}
            isDisabled={!serverOnline}
            onClick={async () => {
              const res = await api.triggerCacheWarm();
              showToast({ body: res.success ? 'Cache warmer triggered' : res.error || 'Busy' });
            }}
          />
          <ToggleButton
            label={
              keepAwake?.supported === false
                ? 'Keep Awake: N/A'
                : keepAwake?.enabled
                  ? keepAwake.hasActiveWork
                    ? 'Keep Awake: On'
                    : 'Keep Awake: Armed'
                  : 'Keep Awake: Off'
            }
            size="sm"
            icon={<Coffee size={14} />}
            pressedIcon={<Coffee size={14} color="#f59e0b" />}
            isPressed={Boolean(keepAwake?.enabled)}
            isDisabled={(!serverOnline && !isDemoMode) || keepAwakePending || keepAwake?.supported === false}
            tooltip={
              keepAwake?.supported === false
                ? keepAwake.note || 'System sleep prevention unavailable on this host'
                : keepAwake?.enabled
                  ? `Keeping system awake (${keepAwake.method || 'active'}) — auto-toggles off when builds finish`
                  : 'Keep system awake during builds (auto-toggles off when finished)'
            }
            onPressedChange={handleToggleKeepAwake}
          />
          <Button
            label={`Queue (${pendingQueueCount})`}
            size="sm"
            variant="secondary"
            icon={<Layers size={14} />}
            onClick={() => setActiveToolModal('queue')}
          />
          <Button
            label="Doctor"
            size="sm"
            variant="secondary"
            icon={<Stethoscope size={14} />}
            onClick={() => setActiveToolModal('doctor')}
          />
          <Button
            label="Configure"
            size="sm"
            variant="primary"
            icon={<Settings2 size={14} />}
            isDisabled={!serverOnline}
            onClick={() => setConfigureOpen(true)}
          />
        </HStack>
      }
    />
  );

  const offlineBanner =
    serverOnline === false && !isDemoMode ? (
      <Banner
        status="warning"
        title="Backend Server Offline"
        description="Start the local Python daemon with ./start.sh on port 18112, or explore the UI in Interactive Demo Mode."
        collapsible={false}
        endContent={
          <HStack gap={2}>
            <Button
              label="Explore Demo"
              size="sm"
              variant="primary"
              icon={<Sparkles size={14} />}
              onClick={startDemoMode}
            />
            <Button label="Retry Connection" size="sm" variant="secondary" onClick={checkServer} />
          </HStack>
        }
      />
    ) : isDemoMode ? (
      <Banner
        status="info"
        title="Interactive Demo Mode Active"
        description="Simulated apps and builds. Run ./start.sh and reconnect to manage real projects."
        collapsible={false}
        endContent={<Button label="Reconnect Server" size="sm" variant="secondary" onClick={checkServer} />}
      />
    ) : undefined;

  return (
    <AppShell variant="elevated" topNav={topNav} sideNav={sideNav} banner={offlineBanner} contentPadding={5}>
      <VStack gap={5}>
        {/* App & Environment Header */}
        <HStack justify="between" align="center" wrap="wrap" gap={3}>
          <VStack gap={1}>
            <HStack gap={2} align="center">
              <Heading level={2}>{currentAppObj?.name || selectedApp || 'Select an App'}</Heading>
              {currentAppObj?.stack && <Badge variant="info" label={currentAppObj.stack.toUpperCase()} />}
              {currentAppObj?.version && <Badge variant="neutral" label={`v${currentAppObj.version}`} />}
            </HStack>
            <Text type="supporting" color="secondary">
              {currentAppObj?.path || 'Choose an app from the sidebar or import a project.'}
            </Text>
          </VStack>

          <SegmentedControl
            label="Flavor / Environment"
            value={selectedEnv}
            onChange={(val) => {
              setSelectedEnv(val);
              setSelectedCommand(null);
              setSelectedPipeline(null);
            }}
            size="sm"
          >
            {effectiveFlavors.map((f) => (
              <SegmentedControlItem key={f} value={f} label={f.toUpperCase()} />
            ))}
          </SegmentedControl>
        </HStack>

        {/* Pipelines */}
        {visiblePipelines.length > 0 && (
          <VStack gap={2}>
            <Heading level={4}>Saved Pipelines</Heading>
            <Grid columns={{ minWidth: 240, repeat: 'fill' }} gap={3}>
              {visiblePipelines.map((pipe) => {
                const isSel = selectedPipeline?.id === pipe.id;
                return (
                  <ClickableCard
                    key={pipe.id}
                    label={pipe.name}
                    variant={isSel ? 'purple' : 'default'}
                    padding={3}
                    onClick={() => {
                      setSelectedPipeline(pipe);
                      setSelectedCommand(null);
                    }}
                  >
                    <VStack gap={1}>
                      <HStack justify="between" align="center" gap={2}>
                        <HStack gap={2} align="center">
                          <Layers size={15} />
                          <Text weight="semibold">{pipe.name}</Text>
                        </HStack>
                        <Badge variant="purple" label={`${pipe.steps.length} steps`} />
                      </HStack>
                      <Text type="supporting" color="secondary" maxLines={1}>
                        {pipe.steps.map((s) => s.name || s.templateId || 'Custom').join(' → ')}
                      </Text>
                    </VStack>
                  </ClickableCard>
                );
              })}
            </Grid>
          </VStack>
        )}

        {/* Command Cards */}
        {!selectedApp ? (
          <Card padding={6}>
            <EmptyState
              title="No app selected"
              description={
                serverOnline === false
                  ? 'Launch Demo Mode above or start ./start.sh to detect your projects.'
                  : 'Select an app from the sidebar or click Import Project.'
              }
              actions={
                serverOnline === false ? (
                  <Button label="Launch Demo Mode" variant="primary" onClick={startDemoMode} />
                ) : (
                  <Button label="Import Project" variant="primary" onClick={() => setImportOpen(true)} />
                )
              }
            />
          </Card>
        ) : (
          groupedCommands.map(([groupKey, cmds]) => {
            const meta = PLATFORM_GROUPS[groupKey] || { label: groupKey.toUpperCase(), badge: 'neutral' as const };
            return (
              <VStack key={groupKey} gap={2}>
                <HStack gap={2} align="center">
                  <Heading level={4}>{meta.label}</Heading>
                  <Badge variant={meta.badge} label={String(cmds.length)} />
                </HStack>
                <Grid columns={{ minWidth: 250, repeat: 'fill' }} gap={3}>
                  {cmds.map((cmd) => {
                    const isSel = selectedCommand?.id === cmd.id;
                    const locked = cmd.configured === false;
                    return (
                      <ClickableCard
                        key={cmd.id}
                        label={cmd.name}
                        isDisabled={locked}
                        variant={isSel ? 'blue' : 'default'}
                        padding={3}
                        onClick={() => {
                          setSelectedCommand(cmd);
                          setSelectedPipeline(null);
                        }}
                      >
                        <VStack gap={1}>
                          <HStack justify="between" align="center" gap={2}>
                            <HStack gap={2} align="center">
                              <Rocket size={15} />
                              <Text weight="semibold">{cmd.name}</Text>
                            </HStack>
                            {locked && <Badge variant="warning" label="Locked" />}
                          </HStack>
                          <Text type="supporting" color="secondary" maxLines={2}>
                            {cmd.desc || cmd.description || cmd.command}
                          </Text>
                        </VStack>
                      </ClickableCard>
                    );
                  })}
                </Grid>
              </VStack>
            );
          })
        )}

        {/* Execution Panel & Live Terminal / History */}
        <ExecutionPanel
          selectedApp={selectedApp}
          selectedEnv={selectedEnv}
          hasMultipleEnvs={hasMultipleEnvs}
          selectedCommand={selectedCommand}
          selectedPipeline={selectedPipeline}
          isDemoMode={isDemoMode}
          activeJobId={activeJobId}
          activePipelineRunId={activePipelineRunId}
          elapsedSeconds={elapsedSeconds}
          terminalLines={terminalLines}
          onClearTerminal={() => setTerminalLines([])}
          onExecuteCommand={handleExecuteCommand}
          onExecutePipeline={handleExecutePipeline}
          onStopActive={handleStopActive}
          onQueueChanged={refreshQueue}
          onOpenQr={(jobId) => {
            setToolTargetJobId(jobId);
            setActiveToolModal('artifacts');
          }}
          onOpenBuildSize={(jobId) => {
            setToolTargetJobId(jobId);
            setActiveToolModal('build_inspect');
          }}
          confirmModal={confirmModal}
          onCloseConfirmModal={() => setConfirmModal((prev) => ({ ...prev, open: false }))}
          onConfirmProceed={() => {
            const snap = confirmModal;
            setConfirmModal((prev) => ({ ...prev, open: false }));
            if (snap.isPipeline) {
              handleExecutePipeline(true);
            } else if (snap.pendingOpts) {
              handleExecuteCommand({ ...snap.pendingOpts, confirmed: true });
            }
          }}
        />
      </VStack>

      <ImportProjectDialog
        isOpen={importOpen}
        onOpenChange={setImportOpen}
        onImported={(newPath) => switchWorkspace(newPath)}
      />

      <ConfigureDialog
        isOpen={configureOpen}
        onOpenChange={setConfigureOpen}
        initialAppId={selectedApp}
        onSaved={() => loadWorkspaceData()}
      />

      <ToolsModals
        activeModal={activeToolModal}
        onClose={() => {
          setActiveToolModal(null);
          setToolTargetJobId(undefined);
        }}
        selectedApp={selectedApp}
        selectedFlavor={selectedEnv}
        targetJobId={toolTargetJobId}
        queueStatus={queueStatus}
        onRefreshQueue={refreshQueue}
        onRefreshServer={checkServer}
      />
    </AppShell>
  );
}

export default function App() {
  const [themeMode, setThemeMode] = useState<'dark' | 'light'>(() => {
    try {
      const saved = localStorage.getItem('app_theme');
      return saved === 'light' ? 'light' : 'dark';
    } catch {
      return 'dark';
    }
  });

  const toggleTheme = () => {
    setThemeMode((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem('app_theme', next);
      } catch {
        // ignore
      }
      return next;
    });
  };

  return (
    <Theme theme={neutralTheme} mode={themeMode}>
      <LayerProvider>
        <DashboardContent themeMode={themeMode} onToggleTheme={toggleTheme} />
      </LayerProvider>
    </Theme>
  );
}
