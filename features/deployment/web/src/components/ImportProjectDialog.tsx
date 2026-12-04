import React, { useState } from 'react';
import {
  Badge,
  Banner,
  Button,
  Card,
  Dialog,
  DialogHeader,
  HStack,
  Layout,
  LayoutContent,
  LayoutFooter,
  Text,
  TextInput,
  VStack,
  useToast,
} from '@astryxdesign/core';
import { FolderOpen, Search, Plus } from 'lucide-react';
import { api } from '../api/client';
import type { InspectWorkspaceResponse } from '../types';

interface ImportProjectDialogProps {
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
  onImported: (path: string) => void;
}

export const ImportProjectDialog: React.FC<ImportProjectDialogProps> = ({
  isOpen,
  onOpenChange,
  onImported,
}) => {
  const showToast = useToast();
  const [pathInput, setPathInput] = useState('');
  const [inspecting, setInspecting] = useState(false);
  const [adding, setAdding] = useState(false);
  const [inspection, setInspection] = useState<InspectWorkspaceResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState('');

  const handleBrowse = async () => {
    setErrorMsg('');
    const res = await api.pickPath('folder');
    if (res.cancelled) return;
    if (!res.success || !res.path) {
      setErrorMsg(res.error || 'Could not pick folder');
      return;
    }
    setPathInput(res.path);
    await runInspect(res.path);
  };

  const runInspect = async (targetPath: string) => {
    const clean = targetPath.trim();
    if (!clean) return;
    setInspecting(true);
    setErrorMsg('');
    setInspection(null);
    try {
      const res = await api.inspectPath(clean);
      if (!res.success) {
        setErrorMsg(res.error || 'Failed to inspect path');
      } else {
        setInspection(res);
      }
    } finally {
      setInspecting(false);
    }
  };

  const handleAdd = async () => {
    const target = (inspection?.path || pathInput).trim();
    if (!target) return;
    setAdding(true);
    setErrorMsg('');
    try {
      const res = await api.allowWorkspace(target);
      if (!res.success) {
        setErrorMsg(res.error || 'Failed to add project');
        return;
      }
      showToast({ body: `Imported project: ${inspection?.name || target}`, type: 'info' });
      setPathInput('');
      setInspection(null);
      onOpenChange(false);
      onImported(target);
    } finally {
      setAdding(false);
    }
  };

  return (
    <Dialog isOpen={isOpen} onOpenChange={onOpenChange} width={600} purpose="form">
      <Layout
        header={
          <DialogHeader
            title="Import Project"
            subtitle="Detect Flutter, React Native, native Android/iOS apps, Melos monorepos, or Dart pub workspaces."
            onOpenChange={onOpenChange}
            hasDivider
          />
        }
        content={
          <LayoutContent>
            <VStack gap={4}>
              <HStack gap={2} align="end">
                <div style={{ flex: 1 }}>
                  <TextInput
                    label="Project directory path"
                    placeholder="/path/to/mobile-repo"
                    value={pathInput}
                    onChange={setPathInput}
                    width="100%"
                  />
                </div>
                <Button
                  label="Browse..."
                  variant="secondary"
                  icon={<FolderOpen size={15} />}
                  onClick={handleBrowse}
                />
                <Button
                  label="Inspect"
                  variant="secondary"
                  icon={<Search size={15} />}
                  isLoading={inspecting}
                  isDisabled={!pathInput.trim()}
                  onClick={() => runInspect(pathInput)}
                />
              </HStack>

              {errorMsg && (
                <Banner status="error" title="Inspection failed" description={errorMsg} collapsible={false} />
              )}

              {inspection && (
                <Card variant="muted" padding={4}>
                  <VStack gap={3}>
                    <HStack gap={2} align="center" wrap="wrap">
                      <Text weight="semibold">{inspection.name || inspection.path}</Text>
                      {inspection.layout && <Badge variant="info" label={inspection.layout} />}
                      {inspection.isMelos && <Badge variant="purple" label="Melos" />}
                      {inspection.isDartWorkspace && <Badge variant="teal" label="Pub Workspace" />}
                    </HStack>
                    <Text type="supporting" color="secondary">
                      Detected {(inspection.apps || []).length} deployable app(s) and{' '}
                      {(inspection.packages || []).length} package(s).
                    </Text>
                    {(inspection.apps || []).length > 0 && (
                      <HStack gap={2} wrap="wrap">
                        {(inspection.apps || []).map((a) => (
                          <Badge key={a.id} variant="success" label={`${a.name || a.id} (${a.stack || 'app'})`} />
                        ))}
                      </HStack>
                    )}
                  </VStack>
                </Card>
              )}
            </VStack>
          </LayoutContent>
        }
        footer={
          <LayoutFooter hasDivider>
            <HStack gap={2} justify="end" width="100%">
              <Button label="Cancel" variant="ghost" onClick={() => onOpenChange(false)} />
              <Button
                label="Add Project"
                variant="primary"
                icon={<Plus size={15} />}
                isLoading={adding}
                isDisabled={!pathInput.trim()}
                onClick={handleAdd}
              />
            </HStack>
          </LayoutFooter>
        }
      />
    </Dialog>
  );
};
