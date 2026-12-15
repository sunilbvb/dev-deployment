import React, { useEffect, useState } from 'react';
import {
  Badge,
  Banner,
  Button,
  Card,
  CodeBlock,
  Dialog,
  DialogHeader,
  EmptyState,
  HStack,
  Heading,
  Layout,
  LayoutContent,
  LayoutFooter,
  ProgressBar,
  Selector,
  Tab,
  TabList,
  Text,
  TextArea,
  TextInput,
  VStack,
  useToast,
} from '@astryxdesign/core';
import {
  ArrowDown,
  ArrowUp,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Square,
  Trash2,
} from 'lucide-react';
import { api, getAuthToken } from '../api/client';
import { StoreAccessModal } from './StoreAccessModal';
import type {
  DoctorReport,
  QueueStatus,
  SentinelReport,
  ServerStatusInfo,
} from '../types';

export type ActiveToolModal =
  | null
  | 'doctor'
  | 'sentinel'
  | 'queue'
  | 'artifacts'
  | 'build_inspect'
  | 'deep_links'
  | 'security'
  | 'symbols'
  | 'version'
  | 'metadata'
  | 'store_access'
  | 'docs'
  | 'server';

interface ToolsModalsProps {
  activeModal: ActiveToolModal;
  onClose: () => void;
  selectedApp: string;
  selectedFlavor: string;
  targetJobId?: string;
  queueStatus: QueueStatus | null;
  onRefreshQueue: () => void;
  onRefreshServer: () => void;
}

export const ToolsModals: React.FC<ToolsModalsProps> = ({
  activeModal,
  onClose,
  selectedApp,
  selectedFlavor,
  targetJobId,
  queueStatus,
  onRefreshQueue,
  onRefreshServer,
}) => {
  const showToast = useToast();

  // Doctor
  const [doctor, setDoctor] = useState<DoctorReport | null>(null);
  const [doctorLoading, setDoctorLoading] = useState(false);

  // Sentinel
  const [sentinel, setSentinel] = useState<SentinelReport | null>(null);
  const [sentinelLoading, setSentinelLoading] = useState(false);

  // Artifacts & ADB
  const [artifactTab, setArtifactTab] = useState<'apk' | 'ipa' | 'adb'>('apk');
  const [apkInfo, setApkInfo] = useState<Record<string, unknown> | null>(null);
  const [ipaInfo, setIpaInfo] = useState<Record<string, unknown> | null>(null);
  const [adbDevices, setAdbDevices] = useState<Array<Record<string, unknown>>>([]);
  const [adbIp, setAdbIp] = useState('');

  // Build inspect
  const [buildInspectTab, setBuildInspectTab] = useState<'size' | 'profile'>('size');
  const [buildSize, setBuildSize] = useState<Record<string, unknown> | null>(null);
  const [buildProfile, setBuildProfile] = useState<Record<string, unknown> | null>(null);

  // Utility modal generic payload
  const [utilLoading, setUtilLoading] = useState(false);
  const [utilData, setUtilData] = useState<Record<string, unknown> | null>(null);
  const [deepLinkDomain, setDeepLinkDomain] = useState('');

  // Store metadata edit
  const [metaPlatform, setMetaPlatform] = useState<'android' | 'ios'>('android');
  const [metaLocale, setMetaLocale] = useState('en-US');
  const [metaNotes, setMetaNotes] = useState('');
  const [metaVersion, setMetaVersion] = useState('');

  // Docs & Server
  const [docsList, setDocsList] = useState<Array<{ id: string; title: string; filename?: string }>>([]);
  const [activeDocId, setActiveDocId] = useState('overview');
  const [docContent, setDocContent] = useState('');
  const [serverDetails, setServerDetails] = useState<ServerStatusInfo | null>(null);
  const [serviceStatus, setServiceStatus] = useState<{ desktopInstalled?: boolean; systemdInstalled?: boolean } | null>(null);

  const loadDoctor = async () => {
    if (!selectedApp) return;
    setDoctorLoading(true);
    try {
      setDoctor(await api.getDoctor(selectedApp, selectedFlavor || 'prod'));
    } finally {
      setDoctorLoading(false);
    }
  };

  const loadSentinel = async () => {
    setSentinelLoading(true);
    try {
      setSentinel(await api.getSentinel(selectedApp, selectedFlavor || 'prod'));
    } finally {
      setSentinelLoading(false);
    }
  };

  useEffect(() => {
    if (!activeModal) return;
    setUtilData(null);

    if (activeModal === 'doctor') loadDoctor();
    if (activeModal === 'sentinel') loadSentinel();
    if (activeModal === 'queue') onRefreshQueue();
    if (activeModal === 'artifacts' && selectedApp) {
      api.getApkInfo(selectedApp, selectedFlavor || 'prod', targetJobId).then(setApkInfo);
      api.getIpaInfo(selectedApp, selectedFlavor || 'prod', targetJobId).then(setIpaInfo);
      api.getAdbDevices().then((r) => setAdbDevices(r.devices || []));
    }
    if (activeModal === 'build_inspect') {
      api.getBuildSize({ jobId: targetJobId, app: selectedApp, flavor: selectedFlavor }).then(setBuildSize);
      api.getBuildProfile(targetJobId).then(setBuildProfile);
    }
    if (activeModal === 'deep_links' && selectedApp) {
      setUtilLoading(true);
      api.getDeepLinks(selectedApp, deepLinkDomain).then((d) => {
        setUtilData(d);
        setUtilLoading(false);
      });
    }
    if (activeModal === 'security' && selectedApp) {
      setUtilLoading(true);
      api.getSecurityAudit(selectedApp).then((d) => {
        setUtilData(d);
        setUtilLoading(false);
      });
    }
    if (activeModal === 'symbols' && selectedApp) {
      setUtilLoading(true);
      api.getSymbols(selectedApp, selectedFlavor || 'prod').then((d) => {
        setUtilData(d);
        setUtilLoading(false);
      });
    }
    if (activeModal === 'version' && selectedApp) {
      setUtilLoading(true);
      Promise.all([api.getVersionInfo(selectedApp), api.getVersionChangelog(selectedApp)]).then(
        ([v, c]) => {
          setUtilData({ version: v, changelog: c });
          setUtilLoading(false);
        },
      );
    }
    if (activeModal === 'metadata' && selectedApp) {
      setUtilLoading(true);
      api.getMetadata(selectedApp).then((d) => {
        setUtilData(d);
        setUtilLoading(false);
      });
    }
    if (activeModal === 'docs') {
      api.getDocsList().then((r) => {
        const list = r.docs || [];
        setDocsList(list);
        const first = list[0]?.id || 'overview';
        setActiveDocId(first);
        api.getDocContent(first).then((d) => setDocContent(d.content || d.error || ''));
      });
    }
    if (activeModal === 'server') {
      api.getServerDetails().then(setServerDetails);
      api.getServiceStatus().then(setServiceStatus);
    }
  }, [activeModal, selectedApp, selectedFlavor, targetJobId]);

  const token = getAuthToken();

  return (
    <>
      {/* App Doctor */}
      <Dialog isOpen={activeModal === 'doctor'} onOpenChange={(o) => !o && onClose()} width={760}>
        <Layout
          header={
            <DialogHeader
              title="App Doctor — Pre-flight Diagnostics"
              subtitle={selectedApp ? `${selectedApp} (${selectedFlavor || 'prod'})` : 'Select an app first'}
              onOpenChange={(o) => !o && onClose()}
              endContent={
                <Button
                  label="Re-run"
                  size="sm"
                  variant="secondary"
                  icon={<RefreshCw size={14} />}
                  isLoading={doctorLoading}
                  onClick={loadDoctor}
                />
              }
              hasDivider
            />
          }
          content={
            <LayoutContent>
              {!selectedApp ? (
                <EmptyState title="No app selected" description="Pick an app on the dashboard to run diagnostics." />
              ) : doctor ? (
                <VStack gap={3}>
                  <Banner
                    status={
                      doctor.overallStatus === 'pass'
                        ? 'success'
                        : doctor.overallStatus === 'warn'
                        ? 'warning'
                        : 'error'
                    }
                    title={`Status: ${(doctor.overallStatus || 'unknown').toUpperCase()}`}
                    description={
                      doctor.summary
                        ? `${doctor.summary.passed} passed · ${doctor.summary.warnings} warnings · ${doctor.summary.failures} failures`
                        : doctor.error
                    }
                    collapsible={false}
                  />
                  {(doctor.checks || []).map((chk) => (
                    <Card key={chk.id} variant="muted" padding={3}>
                      <VStack gap={1}>
                        <HStack justify="between" align="center" gap={2}>
                          <Text weight="semibold">
                            {chk.category}: {chk.name}
                          </Text>
                          <Badge
                            variant={
                              chk.status === 'pass'
                                ? 'success'
                                : chk.status === 'warn'
                                ? 'warning'
                                : chk.status === 'info'
                                ? 'info'
                                : 'error'
                            }
                            label={chk.status.toUpperCase()}
                          />
                        </HStack>
                        <Text type="supporting" color="secondary">
                          {chk.message}
                        </Text>
                        {chk.hint && (
                          <Text type="code" color="secondary">
                            Fix: {chk.hint}
                          </Text>
                        )}
                      </VStack>
                    </Card>
                  ))}
                </VStack>
              ) : (
                <Text>Running checks...</Text>
              )}
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Expiry Sentinel */}
      <Dialog isOpen={activeModal === 'sentinel'} onOpenChange={(o) => !o && onClose()} width={720}>
        <Layout
          header={
            <DialogHeader
              title="Signing & Firebase Sentinel"
              subtitle={selectedApp ? `${selectedApp} (${selectedFlavor || 'prod'})` : 'Workspace scan'}
              onOpenChange={(o) => !o && onClose()}
              endContent={
                <Button
                  label="Re-check"
                  size="sm"
                  variant="secondary"
                  icon={<RefreshCw size={14} />}
                  isLoading={sentinelLoading}
                  onClick={loadSentinel}
                />
              }
              hasDivider
            />
          }
          content={
            <LayoutContent>
              {sentinel ? (
                <VStack gap={3}>
                  <Banner
                    status={
                      sentinel.status === 'ok'
                        ? 'success'
                        : sentinel.status === 'warning'
                        ? 'warning'
                        : 'error'
                    }
                    title={`Sentinel: ${(sentinel.status || 'ok').toUpperCase()}`}
                    description={sentinel.message || sentinel.error}
                    collapsible={false}
                  />
                  {(sentinel.alerts || []).map((a, i) => (
                    <Card key={i} variant="muted" padding={3}>
                      <HStack justify="between" align="center" gap={2}>
                        <VStack gap={1}>
                          <Text weight="semibold">{a.name}</Text>
                          <Text type="supporting" color="secondary">
                            {a.message}
                          </Text>
                        </VStack>
                        <Badge
                          variant={
                            a.severity === 'ok'
                              ? 'success'
                              : a.severity === 'warning'
                              ? 'warning'
                              : 'error'
                          }
                          label={a.daysRemaining != null ? `${a.daysRemaining}d left` : a.severity}
                        />
                      </HStack>
                    </Card>
                  ))}
                  {sentinel.firebase && (
                    <Card variant="muted" padding={3}>
                      <VStack gap={1}>
                        <HStack justify="between" align="center">
                          <Text weight="semibold">Firebase Config Match</Text>
                          <Badge
                            variant={sentinel.firebase.mismatch ? 'error' : 'success'}
                            label={sentinel.firebase.mismatch ? 'MISMATCH' : 'OK'}
                          />
                        </HStack>
                        <Text type="supporting" color="secondary">
                          Android: {sentinel.firebase.androidProjectId || '—'} · iOS:{' '}
                          {sentinel.firebase.iosProjectId || '—'}
                        </Text>
                      </VStack>
                    </Card>
                  )}
                </VStack>
              ) : (
                <Text>Checking certificates and Firebase configs...</Text>
              )}
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Queue Modal */}
      <Dialog isOpen={activeModal === 'queue'} onOpenChange={(o) => !o && onClose()} width={760}>
        <Layout
          header={
            <DialogHeader
              title="Deployment & Build Queue"
              subtitle="Sequential FIFO runner across apps and workspaces"
              onOpenChange={(o) => !o && onClose()}
              endContent={
                <HStack gap={2}>
                  <Button
                    label={queueStatus?.isPaused ? 'Resume' : 'Pause'}
                    size="sm"
                    variant="secondary"
                    icon={queueStatus?.isPaused ? <Play size={14} /> : <Pause size={14} />}
                    onClick={async () => {
                      if (queueStatus?.isPaused) await api.resumeQueue();
                      else await api.pauseQueue();
                      onRefreshQueue();
                    }}
                  />
                  <Button
                    label="Clear Done"
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      await api.clearQueue(false);
                      onRefreshQueue();
                    }}
                  />
                </HStack>
              }
              hasDivider
            />
          }
          content={
            <LayoutContent>
              {!queueStatus || queueStatus.items.length === 0 ? (
                <EmptyState
                  title="Queue is empty"
                  description="Select any command or pipeline and click Add to Queue."
                />
              ) : (
                <VStack gap={2}>
                  {queueStatus.items.map((item) => {
                    const pendingIds = queueStatus.items
                      .filter((x) => x.status === 'pending')
                      .map((x) => x.id);
                    const pendingIdx = pendingIds.indexOf(item.id);
                    const variant =
                      item.status === 'completed'
                        ? 'success'
                        : item.status === 'running'
                        ? 'info'
                        : item.status === 'pending'
                        ? 'neutral'
                        : item.status === 'cancelled'
                        ? 'warning'
                        : 'error';
                    return (
                      <Card key={item.id} variant="muted" padding={3}>
                        <HStack justify="between" align="center" gap={2} wrap="wrap">
                          <VStack gap={1}>
                            <HStack gap={2} align="center">
                              <Badge variant={variant} label={item.status.toUpperCase()} />
                              <Text weight="semibold">
                                {item.app} · {item.name || item.templateId || item.pipelineId}
                              </Text>
                              {item.flavor && <Badge variant="info" label={item.flavor} />}
                            </HStack>
                            {item.error && (
                              <Text type="supporting" color="secondary">
                                {item.error}
                              </Text>
                            )}
                          </VStack>
                          <HStack gap={1}>
                            {item.status === 'pending' && pendingIdx > 0 && (
                              <Button
                                label="Move up"
                                isIconOnly
                                size="sm"
                                variant="ghost"
                                icon={<ArrowUp size={14} />}
                                onClick={async () => {
                                  const next = [...pendingIds];
                                  [next[pendingIdx - 1], next[pendingIdx]] = [
                                    next[pendingIdx],
                                    next[pendingIdx - 1],
                                  ];
                                  await api.reorderQueue(next);
                                  onRefreshQueue();
                                }}
                              />
                            )}
                            {item.status === 'pending' &&
                              pendingIdx >= 0 &&
                              pendingIdx < pendingIds.length - 1 && (
                                <Button
                                  label="Move down"
                                  isIconOnly
                                  size="sm"
                                  variant="ghost"
                                  icon={<ArrowDown size={14} />}
                                  onClick={async () => {
                                    const next = [...pendingIds];
                                    [next[pendingIdx + 1], next[pendingIdx]] = [
                                      next[pendingIdx],
                                      next[pendingIdx + 1],
                                    ];
                                    await api.reorderQueue(next);
                                    onRefreshQueue();
                                  }}
                                />
                              )}
                            {(item.status === 'failed' || item.status === 'cancelled') && (
                              <Button
                                label="Retry"
                                size="sm"
                                variant="secondary"
                                icon={<RotateCcw size={14} />}
                                onClick={async () => {
                                  await api.retryQueueItem(item.id);
                                  onRefreshQueue();
                                }}
                              />
                            )}
                            {item.status === 'running' ? (
                              <Button
                                label="Stop"
                                size="sm"
                                variant="destructive"
                                icon={<Square size={14} />}
                                onClick={async () => {
                                  await api.stopCurrentQueueItem();
                                  onRefreshQueue();
                                }}
                              />
                            ) : (
                              <Button
                                label="Remove"
                                isIconOnly
                                size="sm"
                                variant="ghost"
                                icon={<Trash2 size={14} />}
                                onClick={async () => {
                                  await api.removeFromQueue(item.id);
                                  onRefreshQueue();
                                }}
                              />
                            )}
                          </HStack>
                        </HStack>
                      </Card>
                    );
                  })}
                </VStack>
              )}
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Artifacts QR & ADB */}
      <Dialog isOpen={activeModal === 'artifacts'} onOpenChange={(o) => !o && onClose()} width={720}>
        <Layout
          header={
            <DialogHeader
              title="Artifacts, QR Install & Wireless ADB"
              subtitle={`${selectedApp || 'App'} (${selectedFlavor || 'prod'})`}
              onOpenChange={(o) => !o && onClose()}
              hasDivider
            />
          }
          content={
            <LayoutContent>
              <VStack gap={3}>
                <TabList value={artifactTab} onChange={(v) => setArtifactTab(v as 'apk' | 'ipa' | 'adb')}>
                  <Tab value="apk" label="Android APK QR" />
                  <Tab value="ipa" label="iOS OTA IPA QR" />
                  <Tab value="adb" label="Wireless ADB Push" />
                </TabList>

                {artifactTab === 'apk' && (
                  <Card variant="muted" padding={4}>
                    {apkInfo?.success && apkInfo.downloadUrl ? (
                      <VStack gap={3} align="center">
                        <Text weight="semibold">{String(apkInfo.filename || 'app.apk')}</Text>
                        <Text type="supporting" color="secondary">
                          Size: {String(apkInfo.sizeFormatted || '')}
                        </Text>
                        <img
                          src={`/api/deployment/qr?text=${encodeURIComponent(String(apkInfo.downloadUrl))}&token=${encodeURIComponent(token)}`}
                          alt="APK QR Code"
                          style={{ width: 180, height: 180, background: '#fff', padding: 8, borderRadius: 8 }}
                        />
                        <CodeBlock code={String(apkInfo.downloadUrl)} language="text" width="100%" hasCopyButton />
                      </VStack>
                    ) : (
                      <EmptyState isCompact title="No APK found" description={String(apkInfo?.error || 'Build an APK first.')} />
                    )}
                  </Card>
                )}

                {artifactTab === 'ipa' && (
                  <Card variant="muted" padding={4}>
                    {ipaInfo?.success && ipaInfo.installPageUrl ? (
                      <VStack gap={3} align="center">
                        <Text weight="semibold">{String(ipaInfo.filename || 'app.ipa')}</Text>
                        {Boolean(ipaInfo.otaWarning) && (
                          <Banner status="warning" title="OTA HTTPS Required" description={String(ipaInfo.otaWarning)} collapsible={false} />
                        )}
                        <img
                          src={`/api/deployment/qr?text=${encodeURIComponent(String(ipaInfo.installPageUrl))}&token=${encodeURIComponent(token)}`}
                          alt="iOS OTA QR Code"
                          style={{ width: 180, height: 180, background: '#fff', padding: 8, borderRadius: 8 }}
                        />
                        <CodeBlock code={String(ipaInfo.installPageUrl)} language="text" width="100%" hasCopyButton />
                      </VStack>
                    ) : (
                      <EmptyState isCompact title="No IPA found" description={String(ipaInfo?.error || 'Build an IPA first.')} />
                    )}
                  </Card>
                )}

                {artifactTab === 'adb' && (
                  <VStack gap={3}>
                    <HStack gap={2} align="end">
                      <TextInput
                        label="Pair Wireless ADB (IP:Port or IP)"
                        placeholder="192.168.1.50"
                        value={adbIp}
                        onChange={setAdbIp}
                      />
                      <Button
                        label="Connect"
                        variant="secondary"
                        onClick={async () => {
                          const [ip, port] = adbIp.split(':');
                          const res = await api.connectAdb(ip, Number(port || 5555));
                          showToast({ body: res.success ? 'Connected' : res.error || 'Failed', type: res.success ? 'info' : 'error' });
                          api.getAdbDevices().then((r) => setAdbDevices(r.devices || []));
                        }}
                      />
                      <Button
                        label="Push APK to All"
                        variant="primary"
                        isDisabled={adbDevices.length === 0}
                        onClick={async () => {
                          const ids = adbDevices.map((d) => String(d.id || d.serial || ''));
                          const res = await api.pushApkAdb(selectedApp, ids, selectedFlavor);
                          showToast({ body: res.success ? 'APK pushed to devices' : res.error || 'Push failed', type: res.success ? 'info' : 'error' });
                        }}
                      />
                    </HStack>
                    {adbDevices.length === 0 ? (
                      <EmptyState isCompact title="No ADB devices detected" description="Connect a USB device or pair over Wi-Fi." />
                    ) : (
                      adbDevices.map((d, i) => (
                        <Card key={i} variant="muted" padding={3}>
                          <HStack justify="between">
                            <Text weight="semibold">{String(d.model || d.id || 'Device')}</Text>
                            <Badge variant="success" label={String(d.state || d.status || 'online')} />
                          </HStack>
                        </Card>
                      ))
                    )}
                  </VStack>
                )}
              </VStack>
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Build Size & Profiler */}
      <Dialog isOpen={activeModal === 'build_inspect'} onOpenChange={(o) => !o && onClose()} width={740}>
        <Layout
          header={
            <DialogHeader
              title="Build Size & Compilation Profiler"
              subtitle={`${selectedApp || 'App'} (${selectedFlavor || 'prod'})`}
              onOpenChange={(o) => !o && onClose()}
              hasDivider
            />
          }
          content={
            <LayoutContent>
              <VStack gap={3}>
                <TabList value={buildInspectTab} onChange={(v) => setBuildInspectTab(v as 'size' | 'profile')}>
                  <Tab value="size" label="Build Size Inspector" />
                  <Tab value="profile" label="Compile Time Profiler" />
                </TabList>

                {buildInspectTab === 'size' && (
                  <Card variant="muted" padding={4}>
                    {buildSize?.success ? (
                      <VStack gap={2}>
                        <HStack gap={2} align="center">
                          <Heading level={3}>{String(buildSize.formattedSize || '')}</Heading>
                          {Boolean(buildSize.deltaFormatted) && (
                            <Badge
                              variant={buildSize.severity === 'warning' ? 'warning' : 'info'}
                              label={`${String(buildSize.deltaFormatted)} (${String(buildSize.deltaPercent || '')})`}
                            />
                          )}
                        </HStack>
                        <Text type="supporting" color="secondary">
                          Artifact: {String(buildSize.artifact || '')}
                        </Text>
                        {Array.isArray(buildSize.uncompressedOversizedAssets) &&
                          buildSize.uncompressedOversizedAssets.length > 0 && (
                            <Banner
                              status="warning"
                              title="Uncompressed Assets Found (ZIP_STORED ≥ 500 KB)"
                              description={buildSize.uncompressedOversizedAssets
                                .map((a: { path?: string; formattedSize?: string }) => `${a.path} (${a.formattedSize})`)
                                .join(', ')}
                              collapsible={false}
                            />
                          )}
                      </VStack>
                    ) : (
                      <EmptyState isCompact title="No build artifact analyzed" description={String(buildSize?.error || 'Run a build first.')} />
                    )}
                  </Card>
                )}

                {buildInspectTab === 'profile' && (
                  <VStack gap={2}>
                    {buildProfile?.success && Array.isArray(buildProfile.phases) ? (
                      buildProfile.phases.map((p: { name?: string; percent?: number; durationFormatted?: string }, i: number) => (
                        <ProgressBar
                          key={i}
                          label={`${p.name || 'Phase'} (${p.durationFormatted || ''})`}
                          value={Number(p.percent || 0)}
                          hasValueLabel
                          variant={(p.percent || 0) >= 30 ? 'warning' : 'accent'}
                        />
                      ))
                    ) : (
                      <EmptyState isCompact title="No build profile data" description={String(buildProfile?.error || 'Complete a build to inspect phase timings.')} />
                    )}
                  </VStack>
                )}
              </VStack>
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Generic Utilities (Deep Links, Security, Symbols, Version, Metadata) */}
      <Dialog
        isOpen={
          activeModal === 'deep_links' ||
          activeModal === 'security' ||
          activeModal === 'symbols' ||
          activeModal === 'version' ||
          activeModal === 'metadata'
        }
        onOpenChange={(o) => !o && onClose()}
        width={760}
      >
        <Layout
          header={
            <DialogHeader
              title={
                activeModal === 'deep_links'
                  ? 'Deep Link & Universal Link Validator'
                  : activeModal === 'security'
                  ? 'Mobile Security & Permissions Inspector'
                  : activeModal === 'symbols'
                  ? 'Crash Symbol Vault'
                  : activeModal === 'version'
                  ? 'Semantic Version Bumper & Changelog'
                  : 'Store Metadata & Release Notes'
              }
              subtitle={selectedApp || 'Select an app first'}
              onOpenChange={(o) => !o && onClose()}
              hasDivider
            />
          }
          content={
            <LayoutContent>
              {!selectedApp ? (
                <EmptyState title="No app selected" description="Select an app on the dashboard first." />
              ) : (
                <VStack gap={3}>
                  {activeModal === 'deep_links' && (
                    <HStack gap={2} align="end">
                      <TextInput
                        label="Override domain (optional)"
                        value={deepLinkDomain}
                        onChange={setDeepLinkDomain}
                        placeholder="example.com"
                      />
                      <Button
                        label="Validate"
                        variant="primary"
                        isLoading={utilLoading}
                        onClick={async () => {
                          setUtilLoading(true);
                          setUtilData(await api.getDeepLinks(selectedApp, deepLinkDomain));
                          setUtilLoading(false);
                        }}
                      />
                    </HStack>
                  )}

                  {activeModal === 'version' && (
                    <HStack gap={2} wrap="wrap">
                      {(['patch', 'minor', 'major', 'build'] as const).map((bump) => (
                        <Button
                          key={bump}
                          label={`Bump ${bump}`}
                          variant="secondary"
                          size="sm"
                          onClick={async () => {
                            const res = await api.bumpVersion({ app: selectedApp, bumpType: bump });
                            showToast({
                              body: res.success ? `Bumped ${bump}` : String(res.error || 'Failed'),
                              type: res.success ? 'info' : 'error',
                            });
                            setUtilData({
                              version: await api.getVersionInfo(selectedApp),
                              changelog: await api.getVersionChangelog(selectedApp),
                            });
                          }}
                        />
                      ))}
                    </HStack>
                  )}

                  {activeModal === 'metadata' && (
                    <Card variant="muted" padding={3}>
                      <VStack gap={3}>
                        <HStack gap={2} wrap="wrap">
                          <Selector
                            label="Platform"
                            size="sm"
                            value={metaPlatform}
                            onChange={(v) => setMetaPlatform(v as 'android' | 'ios')}
                            options={[
                              { value: 'android', label: 'Android (Play)' },
                              { value: 'ios', label: 'iOS (App Store)' },
                            ]}
                          />
                          <TextInput label="Locale" size="sm" value={metaLocale} onChange={setMetaLocale} />
                          <TextInput
                            label="Version / Build (optional)"
                            size="sm"
                            value={metaVersion}
                            onChange={setMetaVersion}
                            placeholder="default"
                          />
                        </HStack>
                        <TextArea
                          label="Release Notes"
                          value={metaNotes}
                          onChange={setMetaNotes}
                          rows={4}
                          width="100%"
                        />
                        <HStack justify="end">
                          <Button
                            label="Save Metadata"
                            variant="primary"
                            size="sm"
                            onClick={async () => {
                              const res = await api.saveMetadata({
                                app: selectedApp,
                                platform: metaPlatform,
                                locale: metaLocale,
                                releaseNotes: metaNotes,
                                version: metaVersion,
                              });
                              showToast({
                                body: res.success ? 'Saved store metadata' : res.error || 'Failed',
                                type: res.success ? 'info' : 'error',
                              });
                            }}
                          />
                        </HStack>
                      </VStack>
                    </Card>
                  )}

                  {utilLoading ? (
                    <Text>Loading...</Text>
                  ) : utilData ? (
                    <CodeBlock
                      code={JSON.stringify(utilData, null, 2)}
                      language="json"
                      width="100%"
                      maxHeight={340}
                      hasCopyButton
                    />
                  ) : null}
                </VStack>
              )}
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Docs Modal */}
      <Dialog isOpen={activeModal === 'docs'} onOpenChange={(o) => !o && onClose()} width={840}>
        <Layout
          header={
            <DialogHeader
              title="Documentation Hub"
              subtitle="Built-in architecture, API, and usage guides"
              onOpenChange={(o) => !o && onClose()}
              hasDivider
            />
          }
          content={
            <LayoutContent>
              <VStack gap={3}>
                <HStack gap={2} wrap="wrap">
                  {docsList.map((d) => (
                    <Button
                      key={d.id}
                      label={d.title}
                      size="sm"
                      variant={activeDocId === d.id ? 'primary' : 'secondary'}
                      onClick={async () => {
                        setActiveDocId(d.id);
                        const res = await api.getDocContent(d.id);
                        setDocContent(res.content || res.error || '');
                      }}
                    />
                  ))}
                </HStack>
                <CodeBlock code={docContent} language="markdown" width="100%" maxHeight={420} />
              </VStack>
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>

      {/* Server Console Modal */}
      <Dialog isOpen={activeModal === 'server'} onOpenChange={(o) => !o && onClose()} width={620}>
        <Layout
          header={
            <DialogHeader
              title="Server Console & Lifecycle"
              subtitle="Manage local daemon, hot restart, and OS launchers"
              onOpenChange={(o) => !o && onClose()}
              hasDivider
            />
          }
          content={
            <LayoutContent>
              <VStack gap={3}>
                <Banner
                  status={serverDetails?.success ? 'success' : 'warning'}
                  title={serverDetails?.success ? 'Server Online' : 'Server Status Unknown'}
                  description={`Port: ${serverDetails?.port || 18112} · PID: ${serverDetails?.pid || '—'} · Uptime: ${serverDetails?.uptimeSeconds ?? '—'}s`}
                  collapsible={false}
                />
                {serverDetails?.workspaceRoot && (
                  <Text type="supporting" color="secondary">
                    Default root: {serverDetails.workspaceRoot}
                  </Text>
                )}
                {serverDetails?.keepAwake && (
                  <Text type="supporting" color="secondary">
                    Keep Awake:{' '}
                    {serverDetails.keepAwake.enabled
                      ? serverDetails.keepAwake.hasActiveWork
                        ? 'On (Active build)'
                        : 'Armed (Auto-off after build)'
                      : 'Off'}{' '}
                    · Method: {serverDetails.keepAwake.method || 'none'}
                  </Text>
                )}
                <HStack gap={2} wrap="wrap">
                  <Button
                    label="Restart Server"
                    variant="secondary"
                    icon={<RefreshCw size={14} />}
                    onClick={async () => {
                      const res = await api.restartServer();
                      showToast({ body: res.message || 'Restarting server...' });
                      setTimeout(onRefreshServer, 1200);
                    }}
                  />
                  <Button
                    label={serviceStatus?.desktopInstalled ? 'Desktop Launcher Installed' : 'Create Desktop Launcher'}
                    variant="secondary"
                    onClick={async () => {
                      const res = await api.installDesktopLauncher();
                      showToast({
                        body: res.success ? `Created ${res.path}` : res.error || 'Failed',
                        type: res.success ? 'info' : 'error',
                      });
                    }}
                  />
                  <Button
                    label={serviceStatus?.systemdInstalled ? 'Systemd Service Installed' : 'Install Systemd Service'}
                    variant="secondary"
                    onClick={async () => {
                      const res = await api.installSystemdService();
                      showToast({
                        body: res.success ? `Installed ${res.path}` : res.error || 'Failed',
                        type: res.success ? 'info' : 'error',
                      });
                    }}
                  />
                </HStack>
              </VStack>
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack justify="end" width="100%">
                <Button label="Close" variant="secondary" onClick={onClose} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>
      <StoreAccessModal
        isOpen={activeModal === 'store_access'}
        onClose={onClose}
        selectedApp={selectedApp}
        selectedFlavor={selectedFlavor}
      />
    </>
  );
};
