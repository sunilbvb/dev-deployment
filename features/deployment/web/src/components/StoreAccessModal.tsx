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
  Layout,
  LayoutContent,
  LayoutFooter,
  Tab,
  TabList,
  Text,
  TextInput,
  ToggleButton,
  VStack,
  useToast,
} from '@astryxdesign/core';
import { Copy, RefreshCw, Search, Send, Smartphone, Users } from 'lucide-react';
import { api } from '../api/client';
import type {
  DeviceAccessResponse,
  StoreStatusResponse,
  TestFlightLookupResponse,
} from '../types';

interface StoreAccessModalProps {
  isOpen: boolean;
  onClose: () => void;
  selectedApp: string;
  selectedFlavor: string;
}

export const StoreAccessModal: React.FC<StoreAccessModalProps> = ({
  isOpen,
  onClose,
  selectedApp,
  selectedFlavor,
}) => {
  const showToast = useToast();
  const [tab, setTab] = useState<'testers' | 'devices' | 'status'>('testers');

  // TestFlight Lookup state
  const [testerQuery, setTesterQuery] = useState('');
  const [allAppsScope, setAllAppsScope] = useState(true);
  const [includeSandbox, setIncludeSandbox] = useState(false);
  const [testerLoading, setTesterLoading] = useState(false);
  const [testerRes, setTesterRes] = useState<TestFlightLookupResponse | null>(null);

  // Invite / Resend state
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteFirst, setInviteFirst] = useState('');
  const [inviteLast, setInviteLast] = useState('');
  const [inviteGroup, setInviteGroup] = useState('');
  const [inviting, setInviting] = useState(false);

  // Device / IPA state
  const [deviceQuery, setDeviceQuery] = useState('');
  const [deviceLoading, setDeviceLoading] = useState(false);
  const [deviceRes, setDeviceRes] = useState<DeviceAccessResponse | null>(null);

  // Store Track Status state
  const [statusLoading, setStatusLoading] = useState(false);
  const [statusRes, setStatusRes] = useState<StoreStatusResponse | null>(null);

  const runTesterLookup = async () => {
    setTesterLoading(true);
    try {
      const res = await api.lookupTestflightAccount({
        query: testerQuery,
        app: allAppsScope ? '' : selectedApp,
        flavor: allAppsScope ? '' : selectedFlavor,
        sandbox: includeSandbox,
      });
      setTesterRes(res);
    } finally {
      setTesterLoading(false);
    }
  };

  const runDeviceCheck = async () => {
    setDeviceLoading(true);
    try {
      const res = await api.checkIosDeviceAccess({
        query: deviceQuery,
        app: selectedApp,
        flavor: selectedFlavor,
      });
      setDeviceRes(res);
    } finally {
      setDeviceLoading(false);
    }
  };

  const runStoreStatus = async () => {
    if (!selectedApp) return;
    setStatusLoading(true);
    try {
      const res = await api.getStoreDistributionStatus(selectedApp, selectedFlavor || 'prod');
      setStatusRes(res);
    } finally {
      setStatusLoading(false);
    }
  };

  useEffect(() => {
    if (!isOpen) return;
    if (tab === 'devices' && !deviceRes) {
      void runDeviceCheck();
    } else if (tab === 'status' && !statusRes && selectedApp) {
      void runStoreStatus();
    }
  }, [isOpen, tab, selectedApp, selectedFlavor]);

  const handleInvite = async (resend: boolean) => {
    if (!selectedApp) {
      showToast({ body: 'Select an app first to invite a TestFlight tester.', type: 'error' });
      return;
    }
    if (!inviteEmail.trim()) {
      showToast({ body: 'Enter an email address.', type: 'error' });
      return;
    }
    setInviting(true);
    try {
      const preview = await api.inviteTestflightTester({
        app: selectedApp,
        email: inviteEmail.trim(),
        firstName: inviteFirst.trim(),
        lastName: inviteLast.trim(),
        groupName: inviteGroup.trim(),
        resend,
        confirmed: false,
        flavor: selectedFlavor || 'prod',
      });
      if (preview.needsConfirmation) {
        const ok = window.confirm(preview.error || `Confirm TestFlight action for ${inviteEmail}?`);
        if (!ok) return;
      }
      const res = await api.inviteTestflightTester({
        app: selectedApp,
        email: inviteEmail.trim(),
        firstName: inviteFirst.trim(),
        lastName: inviteLast.trim(),
        groupName: inviteGroup.trim(),
        resend,
        confirmed: true,
        flavor: selectedFlavor || 'prod',
      });
      showToast({
        body: res.success ? res.message || 'Done' : res.hint || res.error || 'Failed',
        type: res.success ? 'info' : 'error',
      });
      if (res.success && testerRes) {
        void runTesterLookup();
      }
    } finally {
      setInviting(false);
    }
  };

  return (
    <Dialog isOpen={isOpen} onOpenChange={(o) => !o && onClose()} width={820}>
      <Layout
        header={
          <DialogHeader
            title="Store Access, TestFlight & Devices"
            subtitle={`${selectedApp || 'All Apps'} (${selectedFlavor || 'prod'})`}
            onOpenChange={(o) => !o && onClose()}
            hasDivider
          />
        }
        content={
          <LayoutContent>
            <VStack gap={3}>
              <TabList value={tab} onChange={(v) => setTab(v as 'testers' | 'devices' | 'status')}>
                <Tab value="testers" label="TestFlight Account Lookup" />
                <Tab value="devices" label="iOS Devices & IPA UDIDs" />
                <Tab value="status" label="Store Track Status" />
              </TabList>

              {tab === 'testers' && (
                <VStack gap={3}>
                  <HStack gap={2} align="center" wrap="wrap">
                    <div style={{ flex: 1, minWidth: 220 }}>
                      <TextInput
                        label="Search TestFlight accounts"
                        isLabelHidden
                        value={testerQuery}
                        onChange={(v) => setTesterQuery(v)}
                        placeholder="Search colleague name, email, domain, or group (blank = all)"
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') void runTesterLookup();
                        }}
                      />
                    </div>
                    <ToggleButton
                      label={allAppsScope ? 'All Apps' : `${selectedApp || 'App'} Only`}
                      isPressed={allAppsScope}
                      size="sm"
                      onPressedChange={setAllAppsScope}
                    />
                    <ToggleButton
                      label="Include Sandbox"
                      isPressed={includeSandbox}
                      size="sm"
                      onPressedChange={setIncludeSandbox}
                    />
                    <Button
                      label={testerLoading ? 'Searching...' : 'Search'}
                      size="sm"
                      variant="primary"
                      icon={<Search size={14} />}
                      isDisabled={testerLoading}
                      onClick={() => void runTesterLookup()}
                    />
                  </HStack>

                  {testerRes?.permissionWarnings?.map((w, i) => (
                    <Banner key={i} status="warning" title="Partial API Permission" description={w} collapsible={false} />
                  ))}

                  {testerRes && !testerRes.success && testerRes.error && (
                    <Banner
                      status="error"
                      title={testerRes.error}
                      description={testerRes.hint || ''}
                      collapsible={false}
                    />
                  )}

                  {testerRes?.summaryText && (
                    <Card variant="muted" padding={3}>
                      <VStack gap={2}>
                        <HStack justify="between" align="center">
                          <Text type="supporting" weight="semibold">
                            Quick Reply Summary ({testerRes.matchCount ?? 0} match(es))
                          </Text>
                          <Button
                            label="Copy Reply"
                            size="sm"
                            variant="ghost"
                            icon={<Copy size={13} />}
                            onClick={() => {
                              void navigator.clipboard.writeText(testerRes.summaryText || '');
                              showToast({ body: 'Copied reply summary to clipboard' });
                            }}
                          />
                        </HStack>
                        <CodeBlock code={testerRes.summaryText} />
                      </VStack>
                    </Card>
                  )}

                  {testerRes?.matches && testerRes.matches.length > 0 && (
                    <VStack gap={2}>
                      {testerRes.matches.map((m) => (
                        <Card key={`${m.kind}-${m.id}-${m.email}`} variant="muted" padding={3}>
                          <VStack gap={1}>
                            <HStack justify="between" align="center" wrap="wrap" gap={2}>
                              <HStack gap={2} align="center" wrap="wrap">
                                <Users size={14} />
                                <Text weight="semibold">{m.email || '(no email)'}</Text>
                                {m.name && (
                                  <Text type="supporting" color="secondary">
                                    ({m.name})
                                  </Text>
                                )}
                              </HStack>
                              <HStack gap={1} wrap="wrap">
                                <Badge variant="info" label={m.kindLabel} />
                                <Badge
                                  variant={
                                    m.state === 'INSTALLED' || m.state === 'ACCEPTED' || m.state === 'TEAM_MEMBER'
                                      ? 'success'
                                      : m.state === 'INVITED'
                                      ? 'warning'
                                      : 'neutral'
                                  }
                                  label={m.state}
                                />
                                {m.inviteType && <Badge variant="neutral" label={m.inviteType} />}
                              </HStack>
                            </HStack>
                            {m.apps && m.apps.length > 0 && (
                              <Text type="supporting" color="secondary">
                                Apps: {m.apps.map((a) => `${a.name || a.id} (${a.bundleId || '?'})`).join(', ')}
                              </Text>
                            )}
                            {m.groups && m.groups.length > 0 && (
                              <Text type="supporting" color="secondary">
                                Groups:{' '}
                                {m.groups
                                  .map(
                                    (g) =>
                                      `${g.name} [${g.validBuilds ?? 0} active${
                                        g.latestBuild ? ` · latest ${g.latestBuild.version || ''} (${g.latestBuild.buildNumber || ''})` : ''
                                      }]`,
                                  )
                                  .join(', ')}
                              </Text>
                            )}
                            {m.blockers && m.blockers.length > 0 && (
                              <Text type="supporting" color="secondary">
                                Blocker: {m.blockers.join(' ')}
                              </Text>
                            )}
                          </VStack>
                        </Card>
                      ))}
                    </VStack>
                  )}

                  {testerRes?.advisories && testerRes.advisories.length > 0 && (
                    <Banner
                      status="info"
                      title="Apple TestFlight Caveats"
                      description={testerRes.advisories.join(' ')}
                      collapsible={false}
                    />
                  )}

                  <Card variant="muted" padding={3}>
                    <VStack gap={2}>
                      <Text weight="semibold">Invite or Resend TestFlight Access ({selectedApp || 'select app'})</Text>
                      <HStack gap={2} wrap="wrap">
                        <div style={{ flex: 2, minWidth: 180 }}>
                          <TextInput
                            label="Tester email"
                            isLabelHidden
                            value={inviteEmail}
                            onChange={setInviteEmail}
                            placeholder="colleague@company.com"
                          />
                        </div>
                        <div style={{ flex: 1, minWidth: 110 }}>
                          <TextInput
                            label="First name"
                            isLabelHidden
                            value={inviteFirst}
                            onChange={setInviteFirst}
                            placeholder="First name"
                          />
                        </div>
                        <div style={{ flex: 1, minWidth: 110 }}>
                          <TextInput
                            label="Last name"
                            isLabelHidden
                            value={inviteLast}
                            onChange={setInviteLast}
                            placeholder="Last name"
                          />
                        </div>
                        <div style={{ flex: 1, minWidth: 130 }}>
                          <TextInput
                            label="Group name"
                            isLabelHidden
                            value={inviteGroup}
                            onChange={setInviteGroup}
                            placeholder="Group (optional)"
                          />
                        </div>
                      </HStack>
                      <HStack gap={2}>
                        <Button
                          label="Invite Tester"
                          size="sm"
                          variant="secondary"
                          icon={<Send size={13} />}
                          isDisabled={inviting}
                          onClick={() => void handleInvite(false)}
                        />
                        <Button
                          label="Resend Invite"
                          size="sm"
                          variant="ghost"
                          icon={<RefreshCw size={13} />}
                          isDisabled={inviting}
                          onClick={() => void handleInvite(true)}
                        />
                      </HStack>
                    </VStack>
                  </Card>
                </VStack>
              )}

              {tab === 'devices' && (
                <VStack gap={3}>
                  <HStack gap={2} align="center">
                    <div style={{ flex: 1 }}>
                      <TextInput
                        label="Filter UDID or device name"
                        isLabelHidden
                        value={deviceQuery}
                        onChange={setDeviceQuery}
                        placeholder="Filter by UDID or device name (e.g. Sunil's iPhone)"
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') void runDeviceCheck();
                        }}
                      />
                    </div>
                    <Button
                      label={deviceLoading ? 'Checking...' : 'Check Devices & IPA'}
                      size="sm"
                      variant="primary"
                      icon={<Smartphone size={14} />}
                      isDisabled={deviceLoading}
                      onClick={() => void runDeviceCheck()}
                    />
                  </HStack>

                  {deviceRes?.ipa && (
                    <Banner
                      status={deviceRes.ipa.hasIpa ? 'info' : 'warning'}
                      title={
                        deviceRes.ipa.hasIpa
                          ? `IPA: ${deviceRes.ipa.filename} · Profile: ${deviceRes.ipa.profile?.profileType || 'none'}`
                          : 'No local .ipa built for this app/flavor'
                      }
                      description={
                        deviceRes.ipa.profile
                          ? `Bundle: ${deviceRes.ipa.profile.bundleId || '—'} · Team: ${deviceRes.ipa.profile.teamName || deviceRes.ipa.profile.teamId || '—'} · Embedded UDIDs: ${deviceRes.ipaDeviceCount ?? 0}`
                          : 'Showing Apple Developer Portal registered devices.'
                      }
                      collapsible={false}
                    />
                  )}

                  {deviceRes?.advisories?.map((a, idx) => (
                    <Banner key={idx} status="warning" title="Device / OTA Notice" description={a} collapsible={false} />
                  ))}

                  {deviceRes?.devices && deviceRes.devices.length > 0 ? (
                    <VStack gap={2}>
                      {deviceRes.devices.map((d) => (
                        <Card key={d.udid} variant="muted" padding={3}>
                          <HStack justify="between" align="center" wrap="wrap" gap={2}>
                            <VStack gap={1}>
                              <Text weight="semibold">
                                {d.name || 'Unnamed Device'} {d.model ? `(${d.model})` : ''}
                              </Text>
                              <Text type="supporting" color="secondary">
                                UDID: {d.udid}
                              </Text>
                              <Text type="supporting" color="secondary">
                                {d.diagnosis}
                              </Text>
                            </VStack>
                            <HStack gap={1}>
                              <Badge variant={d.inPortal ? 'success' : 'neutral'} label={d.inPortal ? 'Portal ✅' : 'Portal —'} />
                              <Badge
                                variant={d.inIpaProfile ? 'success' : d.statusLabel === 'MISSING_FROM_IPA' ? 'error' : 'neutral'}
                                label={d.inIpaProfile ? 'IPA ✅' : 'IPA —'}
                              />
                              <Badge
                                variant={
                                  d.statusLabel === 'READY'
                                    ? 'success'
                                    : d.statusLabel === 'MISSING_FROM_IPA' || d.statusLabel === 'DISABLED_IN_PORTAL'
                                    ? 'error'
                                    : 'info'
                                }
                                label={d.statusLabel}
                              />
                            </HStack>
                          </HStack>
                        </Card>
                      ))}
                    </VStack>
                  ) : (
                    deviceRes && (
                      <EmptyState
                        title="No matching iOS devices"
                        description="Check your query or configure an App Store Connect .p8 key with Devices access."
                      />
                    )
                  )}
                </VStack>
              )}

              {tab === 'status' && (
                <VStack gap={3}>
                  <HStack justify="between" align="center">
                    <Text type="supporting" color="secondary">
                      Live TestFlight builds/groups & Google Play track release states
                    </Text>
                    <Button
                      label={statusLoading ? 'Refreshing...' : 'Refresh Status'}
                      size="sm"
                      variant="secondary"
                      icon={<RefreshCw size={14} />}
                      isDisabled={statusLoading || !selectedApp}
                      onClick={() => void runStoreStatus()}
                    />
                  </HStack>

                  {!selectedApp ? (
                    <EmptyState title="No app selected" description="Select an app from the sidebar to inspect its store status." />
                  ) : (
                    <>
                      {statusRes?.ios && (
                        <Card variant="muted" padding={3}>
                          <VStack gap={2}>
                            <Text weight="semibold">iOS TestFlight ({statusRes.ios.configured ? 'Configured' : 'Not Configured'})</Text>
                            {statusRes.ios.error && <Banner status="error" title={statusRes.ios.error} collapsible={false} />}
                            {statusRes.ios.warnings?.map((w, i) => (
                              <Banner key={i} status="warning" title={w} collapsible={false} />
                            ))}
                            {(statusRes.ios.builds || []).slice(0, 6).map((b) => (
                              <HStack key={b.id} justify="between" align="center" wrap="wrap">
                                <Text type="supporting">
                                  {b.bundleId} · v{b.version || '?'} ({b.buildNumber || '?'})
                                </Text>
                                <HStack gap={1}>
                                  <Badge
                                    variant={b.expired ? 'error' : b.processingState === 'VALID' ? 'success' : 'warning'}
                                    label={b.expired ? 'EXPIRED' : b.processingState || 'UNKNOWN'}
                                  />
                                  {b.externalBuildState && <Badge variant="info" label={b.externalBuildState} />}
                                </HStack>
                              </HStack>
                            ))}
                          </VStack>
                        </Card>
                      )}

                      {statusRes?.android && (
                        <Card variant="muted" padding={3}>
                          <VStack gap={2}>
                            <Text weight="semibold">
                              Android Google Play ({statusRes.android.packageName || (statusRes.android.configured ? 'Configured' : 'Not Configured')})
                            </Text>
                            {statusRes.android.error && (
                              <Banner status="error" title={statusRes.android.error} collapsible={false} />
                            )}
                            {statusRes.android.warnings?.map((w, i) => (
                              <Banner
                                key={i}
                                status={w.includes('DRAFT') ? 'warning' : 'info'}
                                title={w}
                                collapsible={false}
                              />
                            ))}
                            {(statusRes.android.tracks || []).map((t) => (
                              <HStack key={t.track} justify="between" align="center" wrap="wrap">
                                <Text type="supporting" weight="semibold">
                                  Track: {t.track}
                                </Text>
                                <HStack gap={1}>
                                  {(t.releases || []).map((r, ri) => (
                                    <Badge
                                      key={ri}
                                      variant={r.status === 'completed' ? 'success' : r.status === 'draft' ? 'warning' : 'info'}
                                      label={`${r.status || 'unknown'} (${(r.versionCodes || []).join(', ') || 'no code'})`}
                                    />
                                  ))}
                                </HStack>
                              </HStack>
                            ))}
                          </VStack>
                        </Card>
                      )}
                    </>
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
  );
};
