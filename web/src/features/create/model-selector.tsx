import { useState, useSyncExternalStore } from 'react';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { ProgressBar } from '@astryxdesign/core/ProgressBar';
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl';
import { StatusDot } from '@astryxdesign/core/StatusDot';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Download, LoaderCircle, Pause } from 'lucide-react';
import { call, isDesktop } from '../../shared/lib/client';
import { noticeMessage } from '../../shared/lib/call-error';
import { formatNotice } from '../../shared/i18n/format';
import { useSharedModelInventory } from '../../shared/lib/model-inventory';
import {
  getWorkbenchNodeState,
  prepareRemoteModel,
  runtimeCapabilities,
  subscribeWorkbenchNodeState,
} from '../../shared/lib/runtime';
import { Selector, SelectorOption } from '../../shared/selector';
import { formatBytes, groupModels, type ModelPackage, type State } from '../../shared/workbench';
import { overflowTitle } from '../../shared/ui/overflow-title';

// 可选模型：只列已就绪的，当前选中但未就绪的也保留；一个都没就绪时列出全部，方便首次选择后去下载或登记。
export function modelChoices(
  models: ModelPackage[],
  state: State,
  current: string,
  readyCheck?: (model: ModelPackage) => boolean,
) {
  const isReady = readyCheck ?? (model => state.models.some(item => item.id === model.id));
  const installed = models.filter(isReady);
  if (!installed.length) return models;
  const selected = models.find(model => model.id === current);
  return selected && !installed.includes(selected) ? [selected, ...installed] : installed;
}

// 显存装不下的模型：模型文件超过内核报告的显存 85% 时返回显存字节数，否则返回 0。
// 只比较当前后端与显卡的记录；音色库不占显存。权重之外还有缓存和中间结果，超出后驱动把数据挪到内存，生成会慢到几个小时。
export function vramShortfall(state: State, model: ModelPackage | undefined) {
  const gpu = state.gpu, device = state.preferences.engine?.device ?? 0;
  if (!gpu || !model || model.family === 'soundfont' || gpu.backend !== state.preferences.backend || gpu.device !== device) return 0;
  return model.size > gpu.bytes * 0.85 ? gpu.bytes : 0;
}

// 配音、音乐、编曲共用的模型选择器：按“已就绪 / 未下载（或远端节点未登记）”分组并用状态点标示，
// 同一模型的多种量化只列一项，已就绪多个精度时在下方切换精度；末尾是“管理模型…”。
export function ModelSelector({ label, models, state, value, isDisabled, manage, onChange, name = model => model.name }: {
  label: string; models: ModelPackage[]; state: State; value: string; isDisabled?: boolean;
  manage?: () => void; onChange: (modelId: string) => void; name?: (model: ModelPackage) => string;
}) {
  const t = useTranslator();
  const nodeState = useSyncExternalStore(subscribeWorkbenchNodeState, getWorkbenchNodeState);
  const remoteModels = nodeState.remoteModelIds;
  const isRemote = remoteModels !== null;
  const isLocalInstalled = (item: ModelPackage) => state.models.some(entry => entry.id === item.id);
  const model = models.find(item => item.id === value);
  const installed = isLocalInstalled(model ?? { id: value } as ModelPackage);
  const { models: shared } = useSharedModelInventory(runtimeCapabilities.isVos ? !isRemote : (!!model && !installed));
  const isModelReady = (item: ModelPackage) => isRemote
    ? remoteModels.has(item.id)
    : isLocalInstalled(item) || shared[item.id]?.status === 'ready';

  const hub = shared[value];
  const activity = state.modelActivity?.kind === 'download' && state.modelActivity.modelId === value ? state.modelActivity : null;
  const ready = model ? isModelReady(model) : installed;
  const downloading = !isRemote && (hub ? hub.status === 'downloading' : activity?.status === 'running');
  const verifying = !isRemote && hub?.status === 'verifying';
  const failed = !isRemote && (hub ? hub.status === 'failed' : activity?.status === 'failed');
  const received = hub?.downloaded_bytes ?? activity?.received ?? 0;
  const total = hub?.total_bytes || activity?.total || model?.size || 0;
  const [busy, setBusy] = useState(false); const [error, setError] = useState('');
  const [remoteBusy, setRemoteBusy] = useState(false); const [remoteError, setRemoteError] = useState('');
  const remoteComputeNode = nodeState.selectedComputeNode;
  const remoteModelKey = `audiocpp-${value}`;
  const remotePrep = remoteComputeNode?.preparations.find(item => item.model_id === remoteModelKey);
  const remotePreparing = remotePrep?.state === 'preparing';
  const remoteFailed = remotePrep?.state === 'failed' || remotePrep?.state === 'interrupted';

  async function prepareOnRemoteNode() {
    if (!remoteComputeNode) return;
    setRemoteBusy(true); setRemoteError('');
    try {
      await prepareRemoteModel(remoteComputeNode.deployment_id, remoteModelKey);
    } catch (reason) {
      const message = noticeMessage(reason);
      setRemoteError(/administrator|403/i.test(message) ? t('@vvoice.music.adminRequired') : formatNotice(t, message));
    } finally {
      setRemoteBusy(false);
    }
  }

  async function download(method: 'model.download' | 'model.cancel') {
    setBusy(true); setError('');
    try { await call(method, { id: value }); }
    catch (reason) {
      const message = noticeMessage(reason);
      // VOS 只有模型管理员可以下载；其余错误保留原始原因。
      setError(/administrator/i.test(message) ? t('@vvoice.music.adminRequired') : formatNotice(t, message));
    }
    finally { setBusy(false); }
  }

  const groups = groupModels(modelChoices(models, state, value, isModelReady));
  const readyLabel = t(isRemote ? '@vvoice.models.nodeReady' : '@yovoice.create.modelInstalled');
  const notReadyLabel = t(isRemote ? '@vvoice.models.nodeNotRegistered' : '@yovoice.create.modelMissing');
  const optionReady = new Map<string, boolean>();

  const toOption = (group: ModelPackage[]) => {
    const picked = group.find(item => item.id === value) ?? group.find(isModelReady) ?? group[0];
    const groupReady = group.some(isModelReady);
    optionReady.set(picked.id, groupReady);
    const precisions = group.map(item => item.precision).join(' · ');
    let status: string;
    if (groupReady) {
      status = `${precisions} · ${readyLabel}`;
    } else if (!isRemote && shared[picked.id]?.status === 'downloading') {
      status = `${precisions} · ${t('@yovoice.settings.download.running')}`;
    } else if (!isRemote && shared[picked.id]?.status === 'verifying') {
      status = `${precisions} · ${t('@yovoice.settings.download.verifying')}`;
    } else if (isRemote) {
      status = `${precisions} · ${notReadyLabel}`;
    } else {
      status = group.length > 1
        ? `${precisions} · ${notReadyLabel}`
        : `${precisions} · ${notReadyLabel} · ${formatBytes(picked.size)}`;
    }
    return { value: picked.id, label: name(picked), description: status };
  };

  const readyGroups = groups.filter(group => group.some(isModelReady));
  const notReadyGroups = groups.filter(group => !group.some(isModelReady));
  const nodeName = nodeState.selectedNode?.node_name || nodeState.selectedNode?.node_id || '';
  const readySectionTitle = isRemote
    ? (nodeName ? `${t('@vvoice.models.nodeReady')} · ${nodeName}` : t('@vvoice.models.nodeReady'))
    : t('@yovoice.create.readyModels');
  const notReadySectionTitle = t(isRemote ? '@vvoice.models.nodeNotRegistered' : '@yovoice.create.notInstalledModels');

  const selectorOptions = [
    ...(readyGroups.length ? [{ type: 'section' as const, title: readySectionTitle, options: readyGroups.map(toOption) }] : []),
    ...(notReadyGroups.length ? [{ type: 'section' as const, title: notReadySectionTitle, options: notReadyGroups.map(toOption) }] : []),
    ...(manage ? [{ value: 'manage', label: t('@yovoice.create.manageModels') }] : []),
  ];

  const current = groups.find(group => group.some(item => item.id === value));
  const selected = models.find(model => model.id === value), vram = vramShortfall(state, selected);
  return <VStack gap={2}>
    <Selector label={label} isLabelHidden width="100%" className="model-selector" value={value} isDisabled={isDisabled}
      renderOption={option => {
        if (option.value === 'manage') return <SelectorOption label={option.label} layout="inline" />;
        const isReady = optionReady.get(option.value) ?? false;
        return <HStack gap={2} vAlign="center" style={isReady ? undefined : { opacity: 0.68 }}>
          <span aria-hidden="true"><StatusDot variant={isReady ? 'success' : 'neutral'} label={isReady ? readyLabel : notReadyLabel} /></span>
          <SelectorOption label={option.label} description={option.description} layout="inline" />
        </HStack>;
      }}
      renderValue={option => {
        const picked = models.find(item => item.id === option.value);
        const text = picked && picked.family !== 'soundfont' ? `${option.label} · ${picked.precision}` : option.label;
        if (!picked) return text;
        const isReady = isModelReady(picked);
        return <HStack gap={2} vAlign="center">
          <span aria-hidden="true"><StatusDot variant={isReady ? 'success' : 'neutral'} label={isReady ? readyLabel : notReadyLabel} /></span>
          {text}
        </HStack>;
      }}
      options={selectorOptions}
      onChange={modelId => { if (modelId === 'manage') manage?.(); else onChange(modelId); }} />
    {current && current.length > 1 ? <SegmentedControl size="sm" layout="fill" label={t('@yovoice.create.precision')} value={value} isDisabled={isDisabled} onChange={onChange}>
      {current.map(item => <SegmentedControlItem onPointerEnter={overflowTitle} key={item.id} value={item.id} label={item.precision} />)}
    </SegmentedControl> : null}
    {model && !ready && isRemote ? (
      remoteComputeNode?.can_prepare ? <VStack gap={2} className="create-remote-prepare" data-state={remotePreparing ? 'preparing' : remoteFailed ? 'failed' : 'idle'} data-testid="model-remote-prepare">
        <HStack gap={2} vAlign="center" wrap="wrap">
          {remotePreparing ? <LoaderCircle size={14} className="generation-spinner" aria-hidden /> : null}
          <small className="grow" role={remotePreparing ? 'status' : undefined}>
            {remotePreparing
              ? `${t('@vvoice.models.nodePreparing')}${remotePrep?.total_bytes ? ` · ${formatBytes(remotePrep.received_bytes ?? 0)} / ${formatBytes(remotePrep.total_bytes)} (${Math.min(100, Math.round(((remotePrep.received_bytes ?? 0) / remotePrep.total_bytes) * 100))}%)` : ''}`
              : remoteFailed
                ? t('@vvoice.models.nodePrepareFailed')
                : `${t('@vvoice.models.nodeNotRegistered')} · ${formatBytes(model.size)}`}
          </small>
          {!remotePreparing ? <Button size="sm" variant="secondary"
            label={remoteFailed ? t('@vvoice.models.nodePrepareRetry') : t('@vvoice.models.nodePrepare')}
            icon={<Download size={14} />} isLoading={remoteBusy} onClick={() => void prepareOnRemoteNode()} /> : null}
        </HStack>
        {remotePreparing ? <>
          <ProgressBar
            label={t('@vvoice.models.nodePreparing')}
            isLabelHidden
            value={remotePrep?.received_bytes ?? 0}
            max={remotePrep?.total_bytes || 1}
            isIndeterminate={!remotePrep?.total_bytes}
          />
          <small>{t('@vvoice.models.nodePreparingHint')}</small>
        </> : null}
        {remoteFailed && remotePrep?.error ? <small role="alert">{remotePrep.error}</small> : null}
        {remoteError ? <small role="alert">{remoteError}</small> : null}
      </VStack> : <small role="status" data-testid="model-remote-missing">{t('@vvoice.models.nodeNotRegisteredHint')}</small>
    ) : null}
    {model && !ready && !isRemote && (isDesktop || runtimeCapabilities.isVos) ? <VStack gap={2} data-testid="model-download-inline">
      <HStack gap={2} vAlign="center" wrap="wrap">
        <small className="grow" role={downloading ? 'status' : undefined}>
          {downloading ? `${t('@yovoice.settings.download.running')} · ${formatBytes(received)} / ${formatBytes(total)}`
            : verifying ? t('@yovoice.settings.download.verifying')
              : failed ? t('@yovoice.settings.download.failed')
                : `${t('@yovoice.create.modelMissing')} · ${formatBytes(total)}`}
        </small>
        {downloading ? <Button size="sm" variant="ghost" label={t('@yovoice.action.pause')} icon={<Pause size={14} />} isLoading={busy} onClick={() => void download('model.cancel')} />
          : <Button size="sm" variant="ghost" label={failed ? t('@yovoice.settings.resumeDownload') : t('@yovoice.settings.downloadModel')} icon={<Download size={14} />} isLoading={busy} isDisabled={verifying} onClick={() => void download('model.download')} />}
      </HStack>
      {downloading || verifying ? <ProgressBar label={t('@yovoice.settings.downloadModel')} isLabelHidden value={received} max={total || 1} isIndeterminate={verifying || !total} /> : null}
      {failed && hub?.error ? <small role="alert">{hub.error}</small> : null}
      {error ? <small role="alert">{error}</small> : null}
    </VStack> : null}
    {selected && vram ? <Banner status="warning" title={t('@yovoice.create.vramShortTitle')} description={t('@yovoice.create.vramShort', { model: formatBytes(selected.size), vram: formatBytes(vram) })} /> : null}
  </VStack>;
}
