import React, { useEffect, useState } from 'react';
import {
  Badge,
  Banner,
  Button,
  Card,
  Dialog,
  DialogHeader,
  EmptyState,
  HStack,
  Layout,
  LayoutContent,
  LayoutFooter,
  Selector,
  Switch,
  Tab,
  TabList,
  Text,
  TextInput,
  VStack,
  useToast,
} from '@astryxdesign/core';
import {
  ArrowDown,
  ArrowUp,
  Check,
  FolderSearch,
  Plus,
  RefreshCw,
  ScanSearch,
  Send,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AppDeployConfig,
  AppInfo,
  CommandCard,
  CredentialsStatus,
  DeployConfig,
  PipelineDef,
  PipelineStep,
  WebhookChannel,
} from '../types';

interface ConfigureDialogProps {
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
  initialAppId: string;
  onSaved: () => void;
}

type SetupTab = 'general' | 'keys' | 'pipelines' | 'webhooks' | 'github';

export const ConfigureDialog: React.FC<ConfigureDialogProps> = ({
  isOpen,
  onOpenChange,
  initialAppId,
  onSaved,
}) => {
  const showToast = useToast();
  const [apps, setApps] = useState<AppInfo[]>([]);
  const [selectedAppId, setSelectedAppId] = useState(initialAppId);
  const [deployConfig, setDeployConfig] = useState<DeployConfig>({ apps: {} });
  const [activeTab, setActiveTab] = useState<SetupTab>('general');
  const [saving, setSaving] = useState(false);

  // General tab form state
  const [appName, setAppName] = useState('');
  const [flavorsStr, setFlavorsStr] = useState('');
  const [appleId, setAppleId] = useState('');
  const [issuerId, setIssuerId] = useState('');
  const [playTrack, setPlayTrack] = useState('internal');
  const [bundleId, setBundleId] = useState('');
  const [androidPkg, setAndroidPkg] = useState('');

  // Credentials tab
  const [credStatus, setCredStatus] = useState<CredentialsStatus | null>(null);
  const [scanFolder, setScanFolder] = useState('');
  const [scannedKeys, setScannedKeys] = useState<Array<Record<string, unknown>>>([]);

  // Pipelines tab
  const [pipelines, setPipelines] = useState<PipelineDef[]>([]);
  const [appCommands, setAppCommands] = useState<CommandCard[]>([]);
  const [editingPipe, setEditingPipe] = useState<PipelineDef | null>(null);
  const [customCmdLabel, setCustomCmdLabel] = useState('');
  const [customCmdStr, setCustomCmdStr] = useState('');

  // Webhooks tab
  const [webhooks, setWebhooks] = useState<WebhookChannel[]>([]);
  const [newHookName, setNewHookName] = useState('Slack Alerts');
  const [newHookUrl, setNewHookUrl] = useState('');
  const [newHookProvider, setNewHookProvider] = useState('auto');

  // GitHub tab
  const [ghPat, setGhPat] = useState('');
  const [ghRepo, setGhRepo] = useState('');
  const [ghStatus, setGhStatus] = useState<Record<string, unknown> | null>(null);

  const loadAll = async () => {
    const [appsRes, cfgRes] = await Promise.all([api.getApps(), api.getDeployConfig()]);
    const deployable = (appsRes.apps || []).filter((a) => !a.is_package);
    setApps(deployable);
    const cfg = cfgRes.config || { apps: {} };
    setDeployConfig(cfg);
    const chosen =
      (initialAppId && deployable.some((a) => a.id === initialAppId) && initialAppId) ||
      deployable[0]?.id ||
      '';
    setSelectedAppId(chosen);
  };

  useEffect(() => {
    if (isOpen) {
      loadAll();
      api.getGithubStatus().then(setGhStatus);
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen || !selectedAppId) return;
    const appCfg: AppDeployConfig = deployConfig.apps?.[selectedAppId] || {};
    setAppName(String(appCfg.name || selectedAppId));
    setFlavorsStr(Array.isArray(appCfg.flavors) ? appCfg.flavors.join(', ') : '');
    setAppleId(String(appCfg.apple_id || ''));
    setIssuerId(String(appCfg.apple_issuer_id || ''));
    setPlayTrack(String(appCfg.play_track || 'internal'));
    setBundleId(String(appCfg.bundle_id || appCfg.bundle_id_prod || ''));
    setAndroidPkg(String(appCfg.android_package || appCfg.android_package_prod || ''));
    setWebhooks(Array.isArray(appCfg.webhooks) ? appCfg.webhooks : []);

    api.getCredentialsStatus(selectedAppId).then(setCredStatus);
    api.getPipelines(selectedAppId).then((r) => setPipelines(r.pipelines || []));
    api.getCommands(selectedAppId).then((r) => setAppCommands(r.commands || []));
  }, [selectedAppId, deployConfig, isOpen]);

  const handleSaveGeneralAndWebhooks = async () => {
    if (!selectedAppId) return;
    setSaving(true);
    try {
      const nextCfg: DeployConfig = structuredClone(deployConfig);
      if (!nextCfg.apps) nextCfg.apps = {};
      const existing = nextCfg.apps[selectedAppId] || {};
      const flavors = flavorsStr
        .split(',')
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      nextCfg.apps[selectedAppId] = {
        ...existing,
        name: appName.trim() || selectedAppId,
        flavors,
        apple_id: appleId.trim(),
        apple_issuer_id: issuerId.trim(),
        play_track: playTrack,
        bundle_id: bundleId.trim(),
        android_package: androidPkg.trim(),
        webhooks,
      };
      const res = await api.saveDeployConfig(nextCfg);
      if (!res.success) {
        showToast({ body: res.error || 'Failed to save config', type: 'error' });
        return;
      }
      setDeployConfig(nextCfg);
      await api.regenerateCommands();
      showToast({ body: `Saved configuration for ${selectedAppId}` });
      onSaved();
    } finally {
      setSaving(false);
    }
  };

  const handleUploadFile = async (e: React.ChangeEvent<HTMLInputElement>, kind: 'p8' | 'play') => {
    const file = e.target.files?.[0];
    if (!file || !selectedAppId) return;
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    let binary = '';
    bytes.forEach((b) => (binary += String.fromCharCode(b)));
    const contentBase64 = btoa(binary);
    const res = await api.uploadCredentialBytes({
      filename: file.name,
      contentBase64,
      app: selectedAppId,
      kind,
    });
    showToast({
      body: res.success ? `Imported ${file.name}` : res.error || 'Upload failed',
      type: res.success ? 'info' : 'error',
    });
    api.getCredentialsStatus(selectedAppId).then(setCredStatus);
    onSaved();
  };

  const handleSaveEditingPipeline = async () => {
    if (!selectedAppId || !editingPipe) return;
    const res = await api.savePipeline(selectedAppId, editingPipe);
    if (!res.success) {
      showToast({ body: res.error || 'Failed to save pipeline', type: 'error' });
      return;
    }
    setPipelines(res.pipelines || []);
    setEditingPipe(null);
    showToast({ body: `Saved pipeline "${editingPipe.name}"` });
    onSaved();
  };

  return (
    <Dialog isOpen={isOpen} onOpenChange={onOpenChange} width={880} purpose="form">
      <Layout
        header={
          <DialogHeader
            title="Configure Workspace & Apps"
            subtitle={selectedAppId ? `Editing: ${selectedAppId}` : 'No apps found'}
            onOpenChange={onOpenChange}
            endContent={
              <HStack gap={2}>
                <Button
                  label="Auto-Scan App"
                  size="sm"
                  variant="secondary"
                  icon={<ScanSearch size={14} />}
                  isDisabled={!selectedAppId}
                  onClick={async () => {
                    const res = await api.scanAppConfig(selectedAppId);
                    showToast({
                      body: res.success ? 'Auto-scan updated detected IDs' : res.error || 'Scan failed',
                      type: res.success ? 'info' : 'error',
                    });
                    loadAll();
                    onSaved();
                  }}
                />
                <Button
                  label="Rescan Workspace"
                  size="sm"
                  variant="ghost"
                  icon={<RefreshCw size={14} />}
                  onClick={async () => {
                    await api.rescanWorkspace();
                    loadAll();
                    onSaved();
                  }}
                />
              </HStack>
            }
            hasDivider
          />
        }
        content={
          <LayoutContent>
            {apps.length === 0 ? (
              <EmptyState
                title="No deployable apps detected"
                description="Import a project or click Rescan Workspace."
              />
            ) : (
              <VStack gap={4}>
                <HStack gap={2} wrap="wrap" align="center">
                  <Text type="supporting" color="secondary">
                    App:
                  </Text>
                  {apps.map((a) => (
                    <Button
                      key={a.id}
                      label={a.name || a.id}
                      size="sm"
                      variant={selectedAppId === a.id ? 'primary' : 'secondary'}
                      onClick={() => setSelectedAppId(a.id)}
                    />
                  ))}
                </HStack>

                <TabList value={activeTab} onChange={(v) => setActiveTab(v as SetupTab)} hasDivider>
                  <Tab value="general" label="General & Identifiers" />
                  <Tab value="keys" label="Keys & Credentials" />
                  <Tab value="pipelines" label="Pipelines" />
                  <Tab value="webhooks" label="Webhooks" />
                  <Tab value="github" label="GitHub Actions" />
                </TabList>

                {activeTab === 'general' && (
                  <VStack gap={3}>
                    <HStack gap={3} wrap="wrap">
                      <div style={{ flex: 1, minWidth: 220 }}>
                        <TextInput label="Display Name" value={appName} onChange={setAppName} width="100%" />
                      </div>
                      <div style={{ flex: 1, minWidth: 220 }}>
                        <TextInput
                          label="Flavors (comma-separated)"
                          value={flavorsStr}
                          onChange={setFlavorsStr}
                          placeholder="dev, qa, prod"
                          width="100%"
                        />
                      </div>
                    </HStack>
                    <HStack gap={3} wrap="wrap">
                      <div style={{ flex: 1, minWidth: 220 }}>
                        <TextInput
                          label="iOS Bundle ID"
                          value={bundleId}
                          onChange={setBundleId}
                          placeholder="com.example.app"
                          width="100%"
                        />
                      </div>
                      <div style={{ flex: 1, minWidth: 220 }}>
                        <TextInput
                          label="Android Package Name"
                          value={androidPkg}
                          onChange={setAndroidPkg}
                          placeholder="com.example.app"
                          width="100%"
                        />
                      </div>
                    </HStack>
                    <HStack gap={3} wrap="wrap">
                      <div style={{ flex: 1, minWidth: 220 }}>
                        <TextInput label="Apple ID" value={appleId} onChange={setAppleId} width="100%" />
                      </div>
                      <div style={{ flex: 1, minWidth: 220 }}>
                        <TextInput
                          label="App Store Connect Issuer ID"
                          value={issuerId}
                          onChange={setIssuerId}
                          width="100%"
                        />
                      </div>
                      <Selector
                        label="Play Store Track"
                        value={playTrack}
                        onChange={setPlayTrack}
                        options={[
                          { value: 'internal', label: 'Internal' },
                          { value: 'alpha', label: 'Closed Alpha' },
                          { value: 'beta', label: 'Open Beta' },
                          { value: 'production', label: 'Production' },
                        ]}
                      />
                    </HStack>
                  </VStack>
                )}

                {activeTab === 'keys' && (
                  <VStack gap={3}>
                    <Banner
                      status="info"
                      title="Private Key Isolation"
                      description="Uploaded keys are stored outside your repository (~/.config/dev-deployment/ & ~/.appstoreconnect/private_keys/) with chmod 600."
                      collapsible={false}
                    />
                    <HStack gap={3} wrap="wrap">
                      <Card variant="muted" padding={3} style={{ flex: 1, minWidth: 260 }}>
                        <VStack gap={2}>
                          <HStack justify="between">
                            <Text weight="semibold">Google Play Service Account</Text>
                            <Badge
                              variant={credStatus?.playServiceAccount?.configured ? 'success' : 'warning'}
                              label={credStatus?.playServiceAccount?.configured ? 'Configured' : 'Missing'}
                            />
                          </HStack>
                          <input
                            type="file"
                            accept=".json"
                            onChange={(e) => handleUploadFile(e, 'play')}
                          />
                          {credStatus?.playServiceAccount?.configured && (
                            <Button
                              label="Remove Key"
                              size="sm"
                              variant="ghost"
                              onClick={async () => {
                                await api.removeCredential('play', selectedAppId);
                                api.getCredentialsStatus(selectedAppId).then(setCredStatus);
                                onSaved();
                              }}
                            />
                          )}
                        </VStack>
                      </Card>

                      <Card variant="muted" padding={3} style={{ flex: 1, minWidth: 260 }}>
                        <VStack gap={2}>
                          <HStack justify="between">
                            <Text weight="semibold">Apple App Store Connect (.p8)</Text>
                            <Badge
                              variant={credStatus?.appleApiKey?.configured ? 'success' : 'warning'}
                              label={credStatus?.appleApiKey?.configured ? 'Configured' : 'Missing'}
                            />
                          </HStack>
                          <input
                            type="file"
                            accept=".p8"
                            onChange={(e) => handleUploadFile(e, 'p8')}
                          />
                          {credStatus?.appleApiKey?.configured && (
                            <Button
                              label="Remove .p8 Key"
                              size="sm"
                              variant="ghost"
                              onClick={async () => {
                                await api.removeCredential('apple', selectedAppId);
                                api.getCredentialsStatus(selectedAppId).then(setCredStatus);
                                onSaved();
                              }}
                            />
                          )}
                        </VStack>
                      </Card>
                    </HStack>

                    <HStack gap={2} align="end">
                      <div style={{ flex: 1 }}>
                        <TextInput
                          label="Scan folder for Play JSON / Apple .p8 / Firebase files"
                          value={scanFolder}
                          onChange={setScanFolder}
                          placeholder="/Users/you/keys"
                          width="100%"
                        />
                      </div>
                      <Button
                        label="Browse"
                        variant="secondary"
                        onClick={async () => {
                          const p = await api.pickPath('folder');
                          if (p.path) setScanFolder(p.path);
                        }}
                      />
                      <Button
                        label="Scan Folder"
                        variant="primary"
                        icon={<FolderSearch size={14} />}
                        isDisabled={!scanFolder.trim()}
                        onClick={async () => {
                          const res = await api.scanCredentialsFolder(scanFolder.trim());
                          setScannedKeys(res.found || []);
                        }}
                      />
                    </HStack>

                    {scannedKeys.map((k, idx) => (
                      <Card key={idx} variant="muted" padding={3}>
                        <HStack justify="between" align="center">
                          <Text type="supporting">
                            {String(k.kind || 'key')}: {String(k.path || '')}
                          </Text>
                          <Button
                            label="Import"
                            size="sm"
                            variant="secondary"
                            onClick={async () => {
                              const res = await api.importCredentialPath({
                                path: String(k.path || ''),
                                app: selectedAppId,
                                issuerId: issuerId || undefined,
                              });
                              showToast({
                                body: res.success ? 'Credential imported' : res.error || 'Import failed',
                                type: res.success ? 'info' : 'error',
                              });
                              api.getCredentialsStatus(selectedAppId).then(setCredStatus);
                              onSaved();
                            }}
                          />
                        </HStack>
                      </Card>
                    ))}
                  </VStack>
                )}

                {activeTab === 'pipelines' && (
                  <VStack gap={3}>
                    <HStack justify="between" align="center">
                      <Text weight="semibold">Saved Pipelines ({pipelines.length})</Text>
                      <Button
                        label="New Pipeline"
                        size="sm"
                        variant="primary"
                        icon={<Plus size={14} />}
                        onClick={() =>
                          setEditingPipe({
                            id: '',
                            name: '',
                            flavor: '',
                            steps: [],
                          })
                        }
                      />
                    </HStack>

                    {pipelines.map((p) => (
                      <Card key={p.id} variant="muted" padding={3}>
                        <HStack justify="between" align="center" wrap="wrap" gap={2}>
                          <VStack gap={1}>
                            <HStack gap={2}>
                              <Text weight="semibold">{p.name}</Text>
                              {p.flavor && <Badge variant="info" label={p.flavor} />}
                              <Badge variant="neutral" label={`${p.steps.length} steps`} />
                            </HStack>
                            <Text type="supporting" color="secondary">
                              {p.steps.map((s) => s.name || s.templateId || 'Custom').join(' → ')}
                            </Text>
                          </VStack>
                          <HStack gap={2}>
                            <Button
                              label="Edit"
                              size="sm"
                              variant="secondary"
                              onClick={() => setEditingPipe(structuredClone(p))}
                            />
                            <Button
                              label="Delete"
                              size="sm"
                              variant="destructive"
                              onClick={async () => {
                                const res = await api.deletePipeline(selectedAppId, p.id);
                                if (res.success) {
                                  setPipelines(res.pipelines || []);
                                  onSaved();
                                }
                              }}
                            />
                          </HStack>
                        </HStack>
                      </Card>
                    ))}

                    {editingPipe && (
                      <Card padding={4}>
                        <VStack gap={3}>
                          <Text weight="semibold">
                            {editingPipe.id ? `Edit Pipeline: ${editingPipe.name}` : 'New Pipeline'}
                          </Text>
                          <HStack gap={2} wrap="wrap">
                            <TextInput
                              label="Pipeline Name"
                              value={editingPipe.name}
                              onChange={(v) => setEditingPipe({ ...editingPipe, name: v })}
                              placeholder="QA Android Release"
                            />
                            <TextInput
                              label="Flavor (optional)"
                              value={editingPipe.flavor || ''}
                              onChange={(v) => setEditingPipe({ ...editingPipe, flavor: v })}
                              placeholder="qa"
                            />
                          </HStack>

                          <HStack gap={2} wrap="wrap" align="end">
                            <Selector
                              label="Add Template Step"
                              placeholder="Choose a command..."
                              options={appCommands.map((c) => ({
                                value: c.templateId,
                                label: `${c.name} (${c.templateId})`,
                              }))}
                              onChange={(tmplId) => {
                                const found = appCommands.find((c) => c.templateId === tmplId);
                                const step: PipelineStep = {
                                  templateId: tmplId,
                                  name: found?.name || tmplId,
                                  continueOnFailure: false,
                                };
                                setEditingPipe({
                                  ...editingPipe,
                                  steps: [...editingPipe.steps, step],
                                });
                              }}
                            />
                          </HStack>

                          <HStack gap={2} wrap="wrap" align="end">
                            <TextInput
                              label="Custom Step Name"
                              size="sm"
                              value={customCmdLabel}
                              onChange={setCustomCmdLabel}
                              placeholder="Run unit tests"
                            />
                            <TextInput
                              label="Custom Shell Command"
                              size="sm"
                              value={customCmdStr}
                              onChange={setCustomCmdStr}
                              placeholder="flutter test"
                            />
                            <Button
                              label="Add Custom Step"
                              size="sm"
                              variant="secondary"
                              isDisabled={!customCmdStr.trim()}
                              onClick={() => {
                                setEditingPipe({
                                  ...editingPipe,
                                  steps: [
                                    ...editingPipe.steps,
                                    {
                                      name: customCmdLabel.trim() || customCmdStr.trim(),
                                      command: customCmdStr.trim(),
                                      isCustom: true,
                                    },
                                  ],
                                });
                                setCustomCmdLabel('');
                                setCustomCmdStr('');
                              }}
                            />
                          </HStack>

                          <VStack gap={2}>
                            {editingPipe.steps.map((s, idx) => (
                              <Card key={idx} variant="muted" padding={2}>
                                <HStack justify="between" align="center">
                                  <HStack gap={2}>
                                    <Badge variant="neutral" label={String(idx + 1)} />
                                    <Text>{s.name || s.templateId || s.command}</Text>
                                    {s.command && <Badge variant="warning" label="Custom" />}
                                  </HStack>
                                  <HStack gap={1}>
                                    <Switch
                                      label="Continue on error"
                                      value={Boolean(s.continueOnFailure)}
                                      onChange={(checked) => {
                                        const next = [...editingPipe.steps];
                                        next[idx] = { ...next[idx], continueOnFailure: checked };
                                        setEditingPipe({ ...editingPipe, steps: next });
                                      }}
                                    />
                                    <Button
                                      label="Up"
                                      isIconOnly
                                      size="sm"
                                      variant="ghost"
                                      isDisabled={idx === 0}
                                      icon={<ArrowUp size={13} />}
                                      onClick={() => {
                                        const next = [...editingPipe.steps];
                                        [next[idx - 1], next[idx]] = [next[idx], next[idx - 1]];
                                        setEditingPipe({ ...editingPipe, steps: next });
                                      }}
                                    />
                                    <Button
                                      label="Down"
                                      isIconOnly
                                      size="sm"
                                      variant="ghost"
                                      isDisabled={idx === editingPipe.steps.length - 1}
                                      icon={<ArrowDown size={13} />}
                                      onClick={() => {
                                        const next = [...editingPipe.steps];
                                        [next[idx + 1], next[idx]] = [next[idx], next[idx + 1]];
                                        setEditingPipe({ ...editingPipe, steps: next });
                                      }}
                                    />
                                    <Button
                                      label="Delete step"
                                      isIconOnly
                                      size="sm"
                                      variant="ghost"
                                      icon={<Trash2 size={13} />}
                                      onClick={() => {
                                        const next = editingPipe.steps.filter((_, i) => i !== idx);
                                        setEditingPipe({ ...editingPipe, steps: next });
                                      }}
                                    />
                                  </HStack>
                                </HStack>
                              </Card>
                            ))}
                          </VStack>

                          <HStack justify="end" gap={2}>
                            <Button label="Cancel" variant="ghost" onClick={() => setEditingPipe(null)} />
                            <Button
                              label="Save Pipeline"
                              variant="primary"
                              isDisabled={!editingPipe.name.trim() || editingPipe.steps.length === 0}
                              onClick={handleSaveEditingPipeline}
                            />
                          </HStack>
                        </VStack>
                      </Card>
                    )}
                  </VStack>
                )}

                {activeTab === 'webhooks' && (
                  <VStack gap={3}>
                    <HStack gap={2} wrap="wrap" align="end">
                      <TextInput label="Channel Name" value={newHookName} onChange={setNewHookName} />
                      <TextInput
                        label="Webhook URL"
                        value={newHookUrl}
                        onChange={setNewHookUrl}
                        placeholder="https://hooks.slack.com/..."
                      />
                      <Selector
                        label="Provider"
                        value={newHookProvider}
                        onChange={setNewHookProvider}
                        options={[
                          { value: 'auto', label: 'Auto-detect' },
                          { value: 'slack', label: 'Slack' },
                          { value: 'discord', label: 'Discord' },
                          { value: 'teams', label: 'Microsoft Teams' },
                          { value: 'google_chat', label: 'Google Chat' },
                          { value: 'whatsapp', label: 'WhatsApp' },
                        ]}
                      />
                      <Button
                        label="Add Channel"
                        variant="secondary"
                        isDisabled={!newHookUrl.trim()}
                        onClick={() => {
                          setWebhooks([
                            ...webhooks,
                            {
                              id: `hook_${Date.now()}`,
                              name: newHookName.trim() || 'Webhook',
                              url: newHookUrl.trim(),
                              provider: newHookProvider,
                              enabled: true,
                              notifyOnSuccess: true,
                              notifyOnFailure: true,
                            },
                          ]);
                          setNewHookUrl('');
                        }}
                      />
                    </HStack>

                    {webhooks.map((w, idx) => (
                      <Card key={w.id || idx} variant="muted" padding={3}>
                        <HStack justify="between" align="center" wrap="wrap" gap={2}>
                          <VStack gap={1}>
                            <HStack gap={2}>
                              <Text weight="semibold">{w.name}</Text>
                              <Badge variant="info" label={w.provider} />
                            </HStack>
                            <Text type="supporting" color="secondary">
                              {w.url}
                            </Text>
                          </VStack>
                          <HStack gap={2}>
                            <Button
                              label="Test"
                              size="sm"
                              variant="secondary"
                              icon={<Send size={13} />}
                              onClick={async () => {
                                const res = await api.testWebhook({
                                  url: w.url,
                                  provider: w.provider,
                                  app: selectedAppId,
                                });
                                showToast({
                                  body: res.success ? 'Test notification sent' : res.error || 'Failed',
                                  type: res.success ? 'info' : 'error',
                                });
                              }}
                            />
                            <Button
                              label="Remove"
                              size="sm"
                              variant="ghost"
                              onClick={() => setWebhooks(webhooks.filter((_, i) => i !== idx))}
                            />
                          </HStack>
                        </HStack>
                      </Card>
                    ))}
                  </VStack>
                )}

                {activeTab === 'github' && (
                  <VStack gap={3}>
                    {ghStatus && (
                      <Banner
                        status={ghStatus.configured ? 'success' : 'info'}
                        title={ghStatus.configured ? 'GitHub Actions Configured' : 'GitHub Actions Not Configured'}
                        description={String(ghStatus.repo || 'Configure PAT and repository below.')}
                        collapsible={false}
                      />
                    )}
                    <HStack gap={2} wrap="wrap" align="end">
                      <TextInput
                        label="GitHub Personal Access Token"
                        type="password"
                        value={ghPat}
                        onChange={setGhPat}
                        placeholder="ghp_..."
                      />
                      <TextInput
                        label="Repository (owner/repo)"
                        value={ghRepo}
                        onChange={setGhRepo}
                        placeholder="org/mobile-app"
                      />
                      <Button
                        label="Save GitHub Config"
                        variant="primary"
                        onClick={async () => {
                          const res = await api.saveGithubConfig({ pat: ghPat, repo: ghRepo });
                          showToast({
                            body: res.success ? 'Saved GitHub config' : res.error || 'Failed',
                            type: res.success ? 'info' : 'error',
                          });
                          api.getGithubStatus().then(setGhStatus);
                        }}
                      />
                      <Button
                        label="Install Workflow Template"
                        variant="secondary"
                        onClick={async () => {
                          const res = await api.installGithubTemplate();
                          showToast({
                            body: res.success ? `Installed ${res.path}` : res.error || 'Failed',
                            type: res.success ? 'info' : 'error',
                          });
                        }}
                      />
                    </HStack>
                  </VStack>
                )}
              </VStack>
            )}
          </LayoutContent>
        }
        footer={
          <LayoutFooter hasDivider>
            <HStack gap={2} justify="end" width="100%">
              <Button label="Close" variant="ghost" onClick={() => onOpenChange(false)} />
              {(activeTab === 'general' || activeTab === 'webhooks') && (
                <Button
                  label="Save Configuration"
                  variant="primary"
                  icon={<Check size={15} />}
                  isLoading={saving}
                  isDisabled={!selectedAppId}
                  onClick={handleSaveGeneralAndWebhooks}
                />
              )}
            </HStack>
          </LayoutFooter>
        }
      />
    </Dialog>
  );
};
