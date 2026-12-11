import { useEffect, useState, type ReactNode } from 'react';
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput';
import { HStack } from '@astryxdesign/core/Layout';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Selector } from '../../shared/selector';
import {
  fetchTranscribeModels,
  fetchTranscribePlacements,
  readSavedTranscribeModel,
  readSavedTranscribeTarget,
  runtimeCapabilities,
  saveTranscribeModel,
  saveTranscribeTarget,
  transcribePlacementKey,
  type TranscribeModel,
  type TranscribePlacement,
} from '../../shared/lib/runtime';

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
  const [canForceAdmission, setCanForceAdmission] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [target, setTarget] = useState<string>(readSavedTranscribeTarget);
  const [modelKey, setModelKey] = useState<string>(readSavedTranscribeModel);
  const [forceAdmission, setForceAdmission] = useState(false);
  const [actualNode, setActualNode] = useState('');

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
          fetchTranscribePlacements(controller.signal).catch(() => ({ items: [] as TranscribePlacement[], canForceAdmission: false })),
        ]);
        if (controller.signal.aborted) return;
        setModels(localModels);
        setPlacements(remote.items);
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
  const selectedPlacement = target !== 'local' ? placementMap.get(target) : undefined;
  const staleRemote = target !== 'local' && !selectedPlacement;
  const effectiveTarget = selectedPlacement ? target : staleRemote ? target : 'local';
  const effectiveModel = models.some(item => item.key === modelKey) ? modelKey : (models[0]?.key ?? '');
  const hasTarget = Boolean(selectedPlacement || models.length > 0 || placements.length > 0);

  const nodeOptions = [
    { value: 'local', label: t('@yovoice.remoteVoice.primary') },
    ...Array.from(placementMap, ([value, row]) => ({
      value,
      label: `${row.node_name || row.node_id} · ${row.profile} · ${row.model_id}`,
    })),
    ...(staleRemote ? [{ value: target, label: t('@yovoice.remoteVoice.placementUnavailable'), disabled: true }] : []),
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
        if (value === 'local') setForceAdmission(false);
      }}
    />
    {!selectedPlacement && models.length > 0 ? <Selector
      label={t('@vvoice.transcribe.model')}
      size="sm"
      isDisabled={busy}
      value={effectiveModel}
      options={models.map(item => ({ value: item.key, label: item.name || item.key }))}
      onChange={value => {
        setModelKey(value);
        saveTranscribeModel(value);
      }}
    /> : null}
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
