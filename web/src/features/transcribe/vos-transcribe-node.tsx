import { useEffect, useState, type ReactNode } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { HStack } from '@astryxdesign/core/Layout';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Download } from 'lucide-react';
import { Selector } from '../../shared/selector';
import { noticeMessage } from '../../shared/lib/call-error';
import {
  fetchTranscribeModels,
  mossModel,
  fetchTranscribePlacements,
  prepareRemoteModel,
  readSavedTranscribeModel,
  readSavedTranscribeTarget,
  runtimeCapabilities,
  saveTranscribeModel,
  saveTranscribeTarget,
  transcribePlacementKey,
  type ComputeNode,
  type TranscribeModel,
  type TranscribePlacement,
} from '../../shared/lib/runtime';

const DEFAULT_REMOTE_ASR_MODEL = 'sensevoice-int8';
const unreadyNodePrefix = 'node:';

export interface VosTranscribeNodeState {
  loaded: boolean;
  hasTarget: boolean;
  selectedPlacement?: TranscribePlacement;
  selectedModel: string;
  forceAdmission: boolean;
  actualNode: string;
  setActualNode: (value: string) => void;
  controls: ReactNode;
}

// VOS 语音转写执行节点与识别模型选择：选择状态持久化到本地，刷新后自动恢复。
export function useVosTranscribeNode(active: boolean, busy: boolean): VosTranscribeNodeState {
  const t = useTranslator();
  const [models, setModels] = useState<TranscribeModel[]>([]);
  const [placements, setPlacements] = useState<TranscribePlacement[]>([]);
  const [nodes, setNodes] = useState<ComputeNode[]>([]);
  const [canForceAdmission, setCanForceAdmission] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [target, setTarget] = useState<string>(readSavedTranscribeTarget);
  const [modelKey, setModelKey] = useState<string>(readSavedTranscribeModel);
  const [forceAdmission, setForceAdmission] = useState(false);
  const [actualNode, setActualNode] = useState('');
  const [preparingBusy, setPreparingBusy] = useState(false);
  const [prepareError, setPrepareError] = useState('');

  useEffect(() => {
    if (!runtimeCapabilities.isVos || !active) return;
    const controller = new AbortController();
    let pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const [localModels, remote] = await Promise.all([
          fetchTranscribeModels(controller.signal).catch(() => [] as TranscribeModel[]),
          fetchTranscribePlacements(controller.signal).catch(() => ({
            items: [] as TranscribePlacement[],
            nodes: [] as ComputeNode[],
            canForceAdmission: false,
          })),
        ]);
        if (controller.signal.aborted) return;
        setModels(localModels);
        setPlacements(remote.items);
        setNodes(remote.nodes);
        setCanForceAdmission(remote.canForceAdmission);
        setLoaded(true);
      } finally {
        pending = false;
      }
    }
    void refresh();
    const timer = window.setInterval(refresh, 4500);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [active]);

  if (!runtimeCapabilities.isVos) {
    return {
      loaded: true,
      hasTarget: true,
      selectedModel: '',
      forceAdmission: false,
      actualNode: '',
      setActualNode: () => undefined,
      controls: null,
    };
  }

  const placementMap = new Map(placements.map(item => [transcribePlacementKey(item), item]));
  const readyDeploymentIds = new Set(placements.map(item => item.deployment_id));
  const unreadyNodeMap = new Map(
    nodes
      .filter(row => !readyDeploymentIds.has(row.deployment_id))
      .map(row => [`${unreadyNodePrefix}${row.deployment_id}`, row]),
  );

  // 如果之前选中的是未就绪远端节点，一旦该节点登记完成则自动切换到新 placement。
  let resolvedTarget = target;
  if (target.startsWith(unreadyNodePrefix)) {
    const depId = target.slice(unreadyNodePrefix.length);
    const readyPlacement = placements.find(item => item.deployment_id === depId);
    if (readyPlacement) {
      resolvedTarget = transcribePlacementKey(readyPlacement);
    }
  }

  const selectedPlacement = resolvedTarget !== 'local' ? placementMap.get(resolvedTarget) : undefined;
  const selectedUnreadyNode = resolvedTarget.startsWith(unreadyNodePrefix) ? unreadyNodeMap.get(resolvedTarget) : undefined;
  const staleRemote = resolvedTarget !== 'local' && !selectedPlacement && !selectedUnreadyNode;
  const effectiveTarget = selectedPlacement || selectedUnreadyNode ? resolvedTarget : staleRemote ? resolvedTarget : 'local';
  // 远端 placement 固定由调度器选定的远端模型执行，不能把本地选择的 MOSS 当成实际执行模型。
  const effectiveModel = selectedPlacement
    ? selectedPlacement.model_id
    : modelKey === mossModel || models.some(item => item.key === modelKey) ? modelKey : (models[0]?.key ?? '');
  const missingMoss = effectiveModel === mossModel && !models.some(item => item.key === mossModel);
  const hasTarget = Boolean(selectedPlacement || (!selectedUnreadyNode && models.some(item => item.key === effectiveModel)));

  const remotePrep = selectedUnreadyNode?.preparations.find(item => item.model_id === DEFAULT_REMOTE_ASR_MODEL);
  const remotePreparing = remotePrep?.state === 'preparing';
  const remoteFailed = remotePrep?.state === 'failed' || remotePrep?.state === 'interrupted';

  async function triggerRemotePrepare() {
    if (!selectedUnreadyNode) return;
    setPreparingBusy(true);
    setPrepareError('');
    try {
      await prepareRemoteModel(selectedUnreadyNode.deployment_id, DEFAULT_REMOTE_ASR_MODEL);
    } catch (reason) {
      setPrepareError(noticeMessage(reason));
    } finally {
      setPreparingBusy(false);
    }
  }

  const nodeOptions = [
    { value: 'local', label: t('@yovoice.remoteVoice.primary') },
    ...Array.from(placementMap, ([value, row]) => ({
      value,
      label: `${row.node_name || row.node_id} · ${row.profile} · ${row.model_id}`,
    })),
    ...Array.from(unreadyNodeMap, ([value, row]) => ({
      value,
      label: `${row.node_name || row.node_id} · ${row.profile} · ${t('@vvoice.models.nodeNotRegistered')}`,
    })),
    ...(staleRemote ? [{ value: resolvedTarget, label: t('@yovoice.remoteVoice.placementUnavailable'), disabled: true }] : []),
  ];

  const controls = <HStack gap={3} wrap="wrap" vAlign="end" data-testid="transcribe-node-controls">
    <Selector
      label={t('@yovoice.remoteVoice.workbenchNode')}
      size="sm"
      isDisabled={busy}
      value={effectiveTarget}
      options={nodeOptions}
      onChange={value => {
        setTarget(value);
        saveTranscribeTarget(value);
        setActualNode('');
        setPrepareError('');
        if (value === 'local') setForceAdmission(false);
      }}
    />
    {!selectedPlacement && !selectedUnreadyNode && models.length > 0 ? <Selector
      label={t('@vvoice.transcribe.model')}
      size="sm"
      isDisabled={busy}
      value={effectiveModel}
      options={[
        ...(missingMoss ? [{ value: mossModel, label: 'MOSS · ' + t('@yovoice.transcribe.openModels'), disabled: true }] : []),
        ...models.map(item => ({ value: item.key, label: item.key === mossModel
          ? item.name + ' · ' + t('@vvoice.speakers.diarize') : item.name || item.key })),
      ]}
      onChange={value => {
        setModelKey(value);
        saveTranscribeModel(value);
      }}
    /> : null}
    {selectedUnreadyNode ? (
      selectedUnreadyNode.can_prepare ? (
        remotePreparing
          ? <small role="status">{t('@vvoice.models.nodePreparing')}</small>
          : <Button size="sm" variant="ghost"
              label={remoteFailed ? t('@vvoice.models.nodePrepareRetry') : t('@vvoice.models.nodePrepare')}
              icon={<Download size={14} />} isLoading={preparingBusy} onClick={() => void triggerRemotePrepare()} />
      ) : <small role="status">{t('@vvoice.models.nodeNotRegisteredHint')}</small>
    ) : null}
    {prepareError ? <small role="alert">{prepareError}</small> : null}
    {selectedPlacement && canForceAdmission ? <CheckboxInput
      size="sm"
      label={t('@vvoice.transcribe.forceAdmission')}
      value={forceAdmission}
      isDisabled={busy}
      onChange={checked => setForceAdmission(Boolean(checked))}
    /> : null}
    {actualNode ? <small role="status" data-testid="transcribe-actual-node">{t('@yovoice.remoteVoice.actualNode')} {actualNode}</small> : null}
  </HStack>;

  return {
    loaded,
    hasTarget,
    selectedPlacement,
    selectedModel: effectiveModel,
    forceAdmission,
    actualNode,
    setActualNode,
    controls,
  };
}
