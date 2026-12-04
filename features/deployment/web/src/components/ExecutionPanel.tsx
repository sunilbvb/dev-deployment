import React, { useEffect, useRef, useState } from 'react';
import {
  AlertDialog,
  Badge,
  Button,
  Card,
  CodeBlock,
  Collapsible,
  Dialog,
  DialogHeader,
  EmptyState,
  HStack,
  Heading,
  Layout,
  LayoutContent,
  LayoutFooter,
  Selector,
  Switch,
  Tab,
  TabList,
  Text,
  TextArea,
  TextInput,
  VStack,
  useToast,
} from '@astryxdesign/core';
import {
  Play,
  Square,
  ListPlus,
  Trash2,
  RefreshCw,
  QrCode,
  Package,
  FileText,
  Sparkles,
  Languages,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  CommandCard,
  HistoryEntry,
  PipelineDef,
  ReleaseNotesResponse,
} from '../types';

const STORE_SHIPPING_IDS = new Set(['deploy_ipa', 'upload_ipa', 'deploy_aab', 'upload_aab', 'deploy_both']);

export interface TerminalLine {
  id: number;
  text: string;
  kind?: 'default' | 'error' | 'success' | 'warning' | 'muted' | 'header';
}

interface ExecutionPanelProps {
  selectedApp: string;
  selectedEnv: string;
  hasMultipleEnvs: boolean;
  selectedCommand: CommandCard | null;
  selectedPipeline: PipelineDef | null;
  isDemoMode: boolean;
  activeJobId: string | null;
  activePipelineRunId: string | null;
  elapsedSeconds: number;
  terminalLines: TerminalLine[];
  onClearTerminal: () => void;
  onExecuteCommand: (opts: {
    confirmed: boolean;
    cleanBuild: boolean;
    runner: string;
    releaseNotes?: Record<string, string>;
  }) => void;
  onExecutePipeline: (confirmed: boolean) => void;
  onStopActive: () => void;
  onQueueChanged: () => void;
  onOpenQr: (jobId: string, app: string, flavor: string) => void;
  onOpenBuildSize: (jobId: string, app: string, flavor: string) => void;
  confirmModal: {
    open: boolean;
    title: string;
    description: string;
    commands: string[];
    isPipeline: boolean;
  };
  onCloseConfirmModal: () => void;
  onConfirmProceed: () => void;
}

function formatDuration(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export const ExecutionPanel: React.FC<ExecutionPanelProps> = ({
  selectedApp,
  selectedEnv,
  hasMultipleEnvs,
  selectedCommand,
  selectedPipeline,
  isDemoMode,
  activeJobId,
  activePipelineRunId,
  elapsedSeconds,
  terminalLines,
  onClearTerminal,
  onExecuteCommand,
  onExecutePipeline,
  onStopActive,
  onQueueChanged,
  onOpenQr,
  onOpenBuildSize,
  confirmModal,
  onCloseConfirmModal,
  onConfirmProceed,
}) => {
  const showToast = useToast();
  const [outputTab, setOutputTab] = useState<'live' | 'history'>('live');
  const [cleanBuild, setCleanBuild] = useState(false);
  const [runner, setRunner] = useState<'local' | 'github_actions'>('local');

  // Inline release notes
  const [notesData, setNotesData] = useState<ReleaseNotesResponse | null>(null);
  const [notesDraft, setNotesDraft] = useState<Record<string, string>>({});
  const [activeLocale, setActiveLocale] = useState('en-US');
  const [autoChangelog, setAutoChangelog] = useState('CHANGELOG.md');
  const [autoTranslate, setAutoTranslate] = useState(false);
  const [deeplKeyInput, setDeeplKeyInput] = useState('');

  // History state
  const [historyEntries, setHistoryEntries] = useState<HistoryEntry[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyAppFilter, setHistoryAppFilter] = useState('');
  const [historyStatusFilter, setHistoryStatusFilter] = useState('');

  // History release notes modal
  const [historyNotesTarget, setHistoryNotesTarget] = useState<HistoryEntry | null>(null);
  const [historyNotesMap, setHistoryNotesMap] = useState<Record<string, string>>({});
  const [historyNotesLocale, setHistoryNotesLocale] = useState('en-US');
  const [historyNotesSaving, setHistoryNotesSaving] = useState(false);

  const termRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (termRef.current) {
      termRef.current.scrollTop = termRef.current.scrollHeight;
    }
  }, [terminalLines]);

  const isStoreUpload = Boolean(
    selectedCommand && STORE_SHIPPING_IDS.has(selectedCommand.templateId),
  );
  const uploadPlatform = selectedCommand?.platform === 'ios' || (selectedCommand?.templateId || '').includes('ipa')
    ? 'ios'
    : 'android';

  useEffect(() => {
    if (!selectedApp || !isStoreUpload || isDemoMode) {
      setNotesData(null);
      return;
    }
    let cancelled = false;
    api.getReleaseNotes(selectedApp, uploadPlatform, '').then((res) => {
      if (cancelled || !res.success) return;
      setNotesData(res);
      const locales = res.locales || ['en-US'];
      setActiveLocale((prev) => (locales.includes(prev) ? prev : locales[0]));
      const nextDraft: Record<string, string> = {};
      for (const loc of locales) {
        nextDraft[loc] = res.notes?.[loc]?.text || '';
      }
      setNotesDraft(nextDraft);
      if (res.auto) {
        setAutoChangelog(res.auto.changelog ?? 'CHANGELOG.md');
        setAutoTranslate(Boolean(res.auto.translate));
      }
    });
    return () => {
      cancelled = true;
    };
  }, [selectedApp, uploadPlatform, isStoreUpload, isDemoMode]);

  const loadHistory = async () => {
    if (isDemoMode) {
      setHistoryEntries([
        {
          id: 'demo_job_1',
          type: 'job',
          app: selectedApp || 'consumer_app',
          templateId: 'build_apk',
          flavor: 'qa',
          status: 'success',
          completedAt: Date.now() - 180000,
          durationSeconds: 42,
          artifact: { type: 'APK', filename: 'app-qa-release.apk', sizeFormatted: '21.4 MB' },
        },
      ]);
      return;
    }
    setHistoryLoading(true);
    try {
      const res = await api.getHistory({
        app: historyAppFilter || undefined,
        status: historyStatusFilter || undefined,
        limit: 50,
      });
      if (res.success) {
        setHistoryEntries(res.entries || []);
      }
    } finally {
      setHistoryLoading(false);
    }
  };

  useEffect(() => {
    if (outputTab === 'history') {
      loadHistory();
    }
  }, [outputTab, historyAppFilter, historyStatusFilter]);

  const isRunning = Boolean(activeJobId || activePipelineRunId);

  const handleAddToQueue = async () => {
    if (!selectedApp || isDemoMode) return;
    if (selectedPipeline) {
      const res = await api.addToQueue({
        app: selectedApp,
        type: 'pipeline',
        pipelineId: selectedPipeline.id,
        name: selectedPipeline.name,
        flavor: selectedPipeline.flavor || (hasMultipleEnvs ? selectedEnv : ''),
        confirmed: false,
      });
      if (res.needsConfirmation) {
        const ok = window.confirm('This pipeline contains a PROD deploy or git push. Add it to the queue?');
        if (!ok) return;
        const retryRes = await api.addToQueue({
          app: selectedApp,
          type: 'pipeline',
          pipelineId: selectedPipeline.id,
          name: selectedPipeline.name,
          flavor: selectedPipeline.flavor || (hasMultipleEnvs ? selectedEnv : ''),
          confirmed: true,
        });
        if (!retryRes.success) {
          showToast({ body: retryRes.error || 'Failed to enqueue pipeline', type: 'error' });
          return;
        }
      } else if (!res.success) {
        showToast({ body: res.error || 'Failed to enqueue pipeline', type: 'error' });
        return;
      }
      showToast({ body: `Added pipeline "${selectedPipeline.name}" to queue` });
      onQueueChanged();
      return;
    }

    if (selectedCommand) {
      const payload: Record<string, unknown> = {
        app: selectedApp,
        type: 'command',
        templateId: selectedCommand.templateId,
        command: selectedCommand.command,
        name: selectedCommand.name,
        flavor: hasMultipleEnvs ? selectedEnv : '',
        runner,
        cleanBuild,
        confirmed: false,
      };
      if (isStoreUpload && Object.values(notesDraft).some((v) => v.trim())) {
        payload.releaseNotes = notesDraft;
      }
      const res = await api.addToQueue(payload);
      if (res.needsConfirmation) {
        const ok = window.confirm(`Queue PROD upload "${selectedCommand.name}" (${selectedEnv})?`);
        if (!ok) return;
        const retryRes = await api.addToQueue({ ...payload, confirmed: true });
        if (!retryRes.success) {
          showToast({ body: retryRes.error || 'Failed to enqueue command', type: 'error' });
          return;
        }
      } else if (!res.success) {
        showToast({ body: res.error || 'Failed to enqueue command', type: 'error' });
        return;
      }
      showToast({ body: `Queued "${selectedCommand.name}"` });
      onQueueChanged();
    }
  };

  const handleUseLastBuildNotes = () => {
    if (!notesData?.lastBuildNotes) return;
    setNotesDraft((prev) => ({ ...prev, ...notesData.lastBuildNotes }));
    showToast({ body: 'Loaded notes from last build' });
  };

  const handleTranslateAll = async () => {
    if (!selectedApp || !notesData) return;
    const srcLoc = notesData.auto?.sourceLocale || 'en-US';
    const srcText = (notesDraft[srcLoc] || notesDraft[activeLocale] || '').trim();
    if (!srcText) {
      showToast({ body: `Enter notes in ${srcLoc} first`, type: 'error' });
      return;
    }
    const targets = (notesData.locales || []).filter((l) => l !== srcLoc);
    if (!targets.length) return;
    const res = await api.translateNotes({
      app: selectedApp,
      platform: uploadPlatform,
      text: srcText,
      sourceLocale: srcLoc,
      targets,
    });
    if (!res.success) {
      showToast({ body: res.error || 'Translation failed', type: 'error' });
      return;
    }
    setNotesDraft((prev) => ({ ...prev, ...(res.translations || {}) }));
    showToast({ body: 'Translated release notes' });
  };

  const openHistoryNotes = async (entry: HistoryEntry) => {
    setHistoryNotesTarget(entry);
    const plat = entry.platform || ((entry.templateId || '').includes('ipa') ? 'ios' : 'android');
    const ver = entry.buildNumber || entry.version || '';
    const res = await api.getReleaseNotes(entry.app, plat, ver);
    const locales = res.locales || Object.keys(entry.releaseNotes || { 'en-US': '' });
    const initial: Record<string, string> = {};
    for (const loc of locales) {
      initial[loc] = entry.releaseNotes?.[loc] ?? res.notes?.[loc]?.text ?? '';
    }
    if (!Object.keys(initial).length) initial['en-US'] = '';
    setHistoryNotesMap(initial);
    setHistoryNotesLocale(Object.keys(initial)[0]);
  };

  const saveHistoryNotes = async (publish: boolean) => {
    if (!historyNotesTarget) return;
    setHistoryNotesSaving(true);
    try {
      const plat =
        historyNotesTarget.platform ||
        ((historyNotesTarget.templateId || '').includes('ipa') ? 'ios' : 'android');
      const ver = historyNotesTarget.buildNumber || historyNotesTarget.version || '';
      const res = publish
        ? await api.publishReleaseNotes({
            app: historyNotesTarget.app,
            platform: plat,
            version: ver,
            notes: historyNotesMap,
          })
        : await api.saveReleaseNotes({
            app: historyNotesTarget.app,
            platform: plat,
            version: ver,
            notes: historyNotesMap,
          });
      if (!res.success) {
        showToast({ body: res.error || 'Failed to save release notes', type: 'error' });
        return;
      }
      showToast({ body: publish ? 'Published notes to TestFlight build' : 'Saved release notes' });
      setHistoryNotesTarget(null);
      loadHistory();
    } finally {
      setHistoryNotesSaving(false);
    }
  };

  const previewText = selectedPipeline
    ? selectedPipeline.steps
        .map((s, i) => `${i + 1}. ${s.name || s.templateId || 'Custom'}: ${s.command || ''}`)
        .join('\n')
    : selectedCommand?.command || '';

  return (
    <VStack gap={4}>
      {(selectedCommand || selectedPipeline) && (
        <Card padding={4}>
          <VStack gap={3}>
            <HStack justify="between" align="center" wrap="wrap" gap={2}>
              <VStack gap={1}>
                <Text type="supporting" color="secondary">
                  READY TO EXECUTE
                </Text>
                <HStack gap={2} align="center">
                  <Heading level={3}>
                    {selectedPipeline ? selectedPipeline.name : selectedCommand?.name}
                  </Heading>
                  {selectedPipeline && <Badge variant="purple" label="Pipeline" />}
                  {hasMultipleEnvs && (
                    <Badge variant="info" label={selectedEnv.toUpperCase()} />
                  )}
                </HStack>
              </VStack>
              <HStack gap={2} align="center">
                <Badge
                  variant={isRunning ? 'warning' : 'neutral'}
                  label={formatDuration(elapsedSeconds)}
                />
                {!isDemoMode && (
                  <Button
                    label="Add to Queue"
                    variant="secondary"
                    size="sm"
                    icon={<ListPlus size={15} />}
                    onClick={handleAddToQueue}
                  />
                )}
                <Button
                  label={isRunning ? 'Running...' : 'Run'}
                  variant="primary"
                  size="sm"
                  icon={<Play size={15} />}
                  isDisabled={isRunning}
                  isLoading={isRunning}
                  onClick={() => {
                    if (selectedPipeline) {
                      onExecutePipeline(false);
                    } else {
                      const nonEmptyNotes: Record<string, string> = {};
                      Object.entries(notesDraft).forEach(([k, v]) => {
                        if (v.trim()) nonEmptyNotes[k] = v.trim();
                      });
                      onExecuteCommand({
                        confirmed: false,
                        cleanBuild,
                        runner,
                        releaseNotes: Object.keys(nonEmptyNotes).length ? nonEmptyNotes : undefined,
                      });
                    }
                  }}
                />
                <Button
                  label="Stop"
                  variant="destructive"
                  size="sm"
                  icon={<Square size={14} />}
                  isDisabled={!isRunning}
                  onClick={onStopActive}
                />
              </HStack>
            </HStack>

            {previewText && (
              <CodeBlock code={previewText} language="bash" width="100%" hasCopyButton size="sm" />
            )}

            {selectedCommand && (
              <HStack gap={4} align="center" wrap="wrap">
                {selectedCommand.supportsClean && (
                  <Switch
                    label="Clean build before running"
                    value={cleanBuild}
                    onChange={setCleanBuild}
                  />
                )}
                {selectedCommand.supportsGithubActions && (
                  <Selector
                    label="Runner"
                    size="sm"
                    value={runner}
                    onChange={(v) => setRunner(v as 'local' | 'github_actions')}
                    options={[
                      { value: 'local', label: 'Local Machine' },
                      { value: 'github_actions', label: 'GitHub Actions' },
                    ]}
                  />
                )}
              </HStack>
            )}

            {isStoreUpload && notesData && (
              <Collapsible
                trigger={<Text weight="semibold">Release Notes (Optional — What&apos;s New / What to Test)</Text>}
                defaultIsOpen={false}
              >
                <VStack gap={3} style={{ paddingTop: 8 }}>
                  <HStack gap={2} wrap="wrap" align="center">
                    {(notesData.locales || ['en-US']).map((loc) => (
                      <Button
                        key={loc}
                        label={`${loc}${notesDraft[loc]?.trim() ? ' •' : ''}`}
                        size="sm"
                        variant={activeLocale === loc ? 'primary' : 'secondary'}
                        onClick={() => setActiveLocale(loc)}
                      />
                    ))}
                    {notesData.lastBuildNotes && Object.keys(notesData.lastBuildNotes).length > 0 && (
                      <Button
                        label="Use Last Build"
                        size="sm"
                        variant="ghost"
                        onClick={handleUseLastBuildNotes}
                      />
                    )}
                    <Button
                      label="Translate with DeepL"
                      size="sm"
                      variant="ghost"
                      icon={<Languages size={14} />}
                      onClick={handleTranslateAll}
                    />
                  </HStack>

                  <TextArea
                    label={`Release notes (${activeLocale})`}
                    value={notesDraft[activeLocale] || ''}
                    onChange={(val) => setNotesDraft((prev) => ({ ...prev, [activeLocale]: val }))}
                    rows={3}
                    placeholder="Optional release notes for testers / store..."
                    width="100%"
                  />

                  <HStack gap={3} wrap="wrap" align="end">
                    <TextInput
                      label="Auto-fill changelog file"
                      size="sm"
                      value={autoChangelog}
                      onChange={setAutoChangelog}
                      placeholder="CHANGELOG.md"
                    />
                    <Switch
                      label="Auto-translate at upload"
                      value={autoTranslate}
                      onChange={setAutoTranslate}
                    />
                    <Button
                      label="Save Auto-fill"
                      size="sm"
                      variant="secondary"
                      icon={<Sparkles size={14} />}
                      onClick={async () => {
                        const res = await api.saveReleaseAutoConfig({
                          app: selectedApp,
                          changelog: autoChangelog,
                          sourceLocale: notesData.auto?.sourceLocale || 'en-US',
                          translate: autoTranslate,
                        });
                        showToast({
                          body: res.success ? 'Saved auto-fill settings' : res.error || 'Failed',
                          type: res.success ? 'info' : 'error',
                        });
                      }}
                    />
                    <TextInput
                      label="DeepL API Key (optional)"
                      size="sm"
                      type="password"
                      value={deeplKeyInput}
                      onChange={setDeeplKeyInput}
                      placeholder={notesData.auto?.translator?.configured ? 'Configured' : 'Paste :fx key'}
                    />
                    <Button
                      label="Save Key"
                      size="sm"
                      variant="secondary"
                      onClick={async () => {
                        const res = await api.setTranslatorKey(deeplKeyInput.trim());
                        showToast({
                          body: res.success ? 'Updated DeepL key' : res.error || 'Failed',
                          type: res.success ? 'info' : 'error',
                        });
                        setDeeplKeyInput('');
                      }}
                    />
                  </HStack>
                </VStack>
              </Collapsible>
            )}
          </VStack>
        </Card>
      )}

      <Card padding={4}>
        <VStack gap={3}>
          <HStack justify="between" align="center" wrap="wrap" gap={2}>
            <TabList value={outputTab} onChange={(v) => setOutputTab(v as 'live' | 'history')}>
              <Tab value="live" label="Live Terminal" />
              <Tab value="history" label="Deployment History" />
            </TabList>
            <HStack gap={2}>
              {outputTab === 'live' ? (
                <Button
                  label="Clear"
                  variant="ghost"
                  size="sm"
                  icon={<Trash2 size={14} />}
                  onClick={onClearTerminal}
                />
              ) : (
                <Button
                  label="Refresh"
                  variant="secondary"
                  size="sm"
                  icon={<RefreshCw size={14} />}
                  isLoading={historyLoading}
                  onClick={loadHistory}
                />
              )}
            </HStack>
          </HStack>

          {outputTab === 'live' ? (
            <div className="terminal-surface" ref={termRef} role="log" aria-live="polite">
              {terminalLines.length === 0 ? (
                <div className="terminal-line terminal-line--muted">
                  Select a command or pipeline above and click Run to stream build output here.
                </div>
              ) : (
                terminalLines.map((line) => (
                  <div
                    key={line.id}
                    className={`terminal-line ${line.kind ? `terminal-line--${line.kind}` : ''}`}
                  >
                    {line.text}
                  </div>
                ))
              )}
            </div>
          ) : (
            <VStack gap={3}>
              <HStack gap={2} wrap="wrap">
                <TextInput
                  label="Filter by App ID"
                  size="sm"
                  value={historyAppFilter}
                  onChange={setHistoryAppFilter}
                  placeholder="All apps"
                />
                <Selector
                  label="Status"
                  size="sm"
                  value={historyStatusFilter}
                  onChange={setHistoryStatusFilter}
                  options={[
                    { value: '', label: 'All statuses' },
                    { value: 'success', label: 'Success' },
                    { value: 'error', label: 'Error' },
                    { value: 'stopped', label: 'Stopped' },
                  ]}
                />
              </HStack>

              {historyEntries.length === 0 ? (
                <EmptyState
                  isCompact
                  title="No deployment history yet"
                  description="Completed builds, uploads, and pipeline runs will appear here."
                />
              ) : (
                <VStack gap={2}>
                  {historyEntries.map((entry) => {
                    const statusVariant =
                      entry.status === 'success'
                        ? 'success'
                        : entry.status === 'stopped'
                        ? 'warning'
                        : 'error';
                    const when = entry.completedAt
                      ? new Date(entry.completedAt).toLocaleString()
                      : '';
                    return (
                      <Card key={entry.id} variant="muted" padding={3}>
                        <VStack gap={2}>
                          <HStack justify="between" align="center" wrap="wrap" gap={2}>
                            <HStack gap={2} align="center" wrap="wrap">
                              <Badge variant={statusVariant} label={entry.status.toUpperCase()} />
                              {entry.type === 'pipeline' && <Badge variant="purple" label="PIPELINE" />}
                              <Text weight="semibold">
                                {entry.app} · {entry.name || entry.templateId || entry.pipelineId}
                              </Text>
                              {entry.flavor && <Badge variant="info" label={entry.flavor} />}
                              {entry.durationSeconds != null && (
                                <Text type="supporting" color="secondary">
                                  {entry.durationSeconds}s
                                </Text>
                              )}
                            </HStack>
                            <HStack gap={2}>
                              {entry.artifact && (
                                <>
                                  <Button
                                    label="QR / Install"
                                    size="sm"
                                    variant="secondary"
                                    icon={<QrCode size={14} />}
                                    onClick={() => onOpenQr(entry.id, entry.app, entry.flavor || 'prod')}
                                  />
                                  <Button
                                    label={entry.buildSize?.summary || entry.artifact.sizeFormatted || 'Size'}
                                    size="sm"
                                    variant="secondary"
                                    icon={<Package size={14} />}
                                    onClick={() => onOpenBuildSize(entry.id, entry.app, entry.flavor || 'prod')}
                                  />
                                </>
                              )}
                              {((entry.platform && entry.status === 'success') ||
                                /upload|deploy|testflight/i.test(entry.templateId || '')) && (
                                <Button
                                  label="Release Notes"
                                  size="sm"
                                  variant="secondary"
                                  icon={<FileText size={14} />}
                                  onClick={() => openHistoryNotes(entry)}
                                />
                              )}
                            </HStack>
                          </HStack>
                          <Text type="supporting" color="secondary">
                            {when} · #{entry.id}
                          </Text>
                          {entry.steps && entry.steps.length > 0 && (
                            <HStack gap={2} wrap="wrap">
                              {entry.steps.map((s, idx) => (
                                <Badge
                                  key={idx}
                                  variant={
                                    s.status === 'success'
                                      ? 'success'
                                      : s.status === 'skipped'
                                      ? 'neutral'
                                      : 'error'
                                  }
                                  label={`${idx + 1}. ${s.name || s.templateId || 'Custom'}: ${s.status}`}
                                />
                              ))}
                            </HStack>
                          )}
                          {(entry.errorExcerpt || entry.outputExcerpt) && (
                            <Text type="code" color="secondary">
                              {(entry.errorExcerpt || entry.outputExcerpt || '').slice(0, 260)}
                            </Text>
                          )}
                        </VStack>
                      </Card>
                    );
                  })}
                </VStack>
              )}
            </VStack>
          )}
        </VStack>
      </Card>

      <AlertDialog
        isOpen={confirmModal.open}
        onOpenChange={(open) => {
          if (!open) onCloseConfirmModal();
        }}
        title={confirmModal.title}
        description={
          confirmModal.commands.length > 0
            ? `${confirmModal.description}\n\n${confirmModal.commands.join('\n')}`
            : confirmModal.description
        }
        actionLabel="Confirm & Run"
        actionVariant="destructive"
        onAction={onConfirmProceed}
      />

      <Dialog
        isOpen={Boolean(historyNotesTarget)}
        onOpenChange={(open) => {
          if (!open) setHistoryNotesTarget(null);
        }}
        width={620}
        purpose="form"
      >
        {historyNotesTarget && (
          <Layout
            header={
              <DialogHeader
                title={`Release Notes — ${historyNotesTarget.app}`}
                subtitle={`Build ${historyNotesTarget.buildNumber || historyNotesTarget.version || historyNotesTarget.id}`}
                onOpenChange={(open) => {
                  if (!open) setHistoryNotesTarget(null);
                }}
                hasDivider
              />
            }
            content={
              <LayoutContent>
                <VStack gap={3}>
                  <HStack gap={2} wrap="wrap">
                    {Object.keys(historyNotesMap).map((loc) => (
                      <Button
                        key={loc}
                        label={loc}
                        size="sm"
                        variant={historyNotesLocale === loc ? 'primary' : 'secondary'}
                        onClick={() => setHistoryNotesLocale(loc)}
                      />
                    ))}
                  </HStack>
                  <TextArea
                    label={`Notes (${historyNotesLocale})`}
                    value={historyNotesMap[historyNotesLocale] || ''}
                    onChange={(v) =>
                      setHistoryNotesMap((prev) => ({ ...prev, [historyNotesLocale]: v }))
                    }
                    rows={5}
                    width="100%"
                  />
                </VStack>
              </LayoutContent>
            }
            footer={
              <LayoutFooter hasDivider>
                <HStack gap={2} justify="end" width="100%">
                  <Button label="Close" variant="ghost" onClick={() => setHistoryNotesTarget(null)} />
                  <Button
                    label="Save Files"
                    variant="secondary"
                    isLoading={historyNotesSaving}
                    onClick={() => saveHistoryNotes(false)}
                  />
                  {(historyNotesTarget.platform === 'ios' ||
                    (historyNotesTarget.templateId || '').includes('ipa')) && (
                    <Button
                      label="Save & Publish to TestFlight"
                      variant="primary"
                      isLoading={historyNotesSaving}
                      onClick={() => saveHistoryNotes(true)}
                    />
                  )}
                </HStack>
              </LayoutFooter>
            }
          />
        )}
      </Dialog>
    </VStack>
  );
};
