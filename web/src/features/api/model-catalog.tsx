import { useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { TextInput } from '@astryxdesign/core/TextInput';
import { ProgressBar } from '@astryxdesign/core/ProgressBar';
import { useTranslator } from '@astryxdesign/core/i18n';
import { FileText, Search, RefreshCw } from 'lucide-react';
import { vosFetch } from '../../shared/lib/vos';
import { useModelInventory, useSharedModelInventory, type SharedModelStatus } from '../../shared/lib/model-inventory';
import { formatBytes, groupModels, isSfxOnlyModel, type Draft, type ModelPackage, type State } from '../../shared/workbench';
import { AppDialog } from '../../shared/ui/app-dialog';
import { modelDescription, ModelGroups } from '../settings/model-list';

const categories = {
  all: '@yovoice.hotkeys.filterAll', asr: '@vvoice.nav.asr', tts: '@vvoice.nav.tts',
  speaker: '@vvoice.nav.speaker', music: '@yovoice.project.music', sfx: '@yovoice.project.sfx', soundfont: '@yovoice.score.soundFont',
  dialogue: '@vvoice.nav.dialogue', auxiliary: '@vvoice.models.auxiliary', other: '@yovoice.score.role.other',
};
type Kind = keyof typeof categories;
type ServiceModel = SharedModelStatus & {
  key: string; name: string; kind: Exclude<Kind, 'all'>; family: string; backend?: string;
  loaded?: boolean; import_required?: boolean; modelscope_repo?: string; description?: string;
  progress?: number; languages?: string[]; streaming?: boolean; translation?: boolean; voices?: Record<string, unknown>;
  inference_error?: string; preferred?: boolean; hotwords?: { supported: boolean };
  shared_files?: { path: string; size?: number; sha256?: string }[];
};

function creativeKind(model: ModelPackage): Kind {
  if (model.auxiliary || model.task === 'align') return 'auxiliary';
  switch (model.task) {
    case 'asr': return 'asr';
    case 'gen': return isSfxOnlyModel(model.id) ? 'sfx' : 'music';
    case 'instrument': return 'soundfont';
    case 'midi': case 'sep': return 'other';
    default: return 'tts';
  }
}

function statusLabelKey(status?: string) {
  if (status === 'ready') return 'ready';
  if (status === 'failed') return 'failed';
  if (status === 'downloading' || status === 'pending') return 'downloading';
  if (status === 'verifying') return 'verifying';
  return 'not_installed';
}

function activeStatus(model: SharedModelStatus) {
  return !!model.task || model.status === 'downloading' || model.status === 'verifying';
}

// 两个目录独立轮询，任一接口较晚返回时都不能把进行中或已就绪状态降级为旧状态。
function mergeSharedStatus(current: SharedModelStatus | undefined, service: SharedModelStatus) {
  if (!current) return service;
  const currentActive = activeStatus(current);
  const serviceActive = activeStatus(service);
  if (current.status === 'ready' || service.status === 'ready') {
    const active = serviceActive ? service : currentActive ? current : current.status === 'ready' ? current : service;
    return { ...active, status: 'ready' };
  }
  if (serviceActive !== currentActive) return serviceActive ? service : current;
  if (service.task) return service;
  if (current.task) return current;
  if (service.status === 'failed') return service;
  if (current.status === 'failed' && service.status === 'not_installed') return current;
  return service;
}

export function ModelCatalog({ state, catalog, draft, run }: {
  state: State; catalog: ModelPackage[]; draft: Draft; run: (task: () => Promise<unknown>) => void;
}) {
  const t = useTranslator();
  const [kind, setKind] = useState<Kind>('all');
  const [query, setQuery] = useState('');
  const [revision, refresh] = useState(0);
  const [licenseOpen, setLicenseOpen] = useState(false);
  const service = useModelInventory<ServiceModel>('models', true, revision);
  const shared = useSharedModelInventory(true, revision);
  const terms = query.toLowerCase().trim().split(/\s+/);
  function matches(text: string) {
    const normalized = text.toLowerCase();
    return terms.every(term => normalized.includes(term));
  }
  const catalogById = new Map(catalog.map(model => [model.id, model]));
  // 语音目录也包含 audio.cpp 模型，优先保留支持精度切换、版本更新和依赖管理的创作行。
  const directKeys = new Set(catalog.map(model => 'audiocpp-' + model.id));
  const fileOwners = new Map<string, string>();
  for (const model of catalog) {
    const files = model.files?.length ? model.files : model.remotePath ? [{ path: model.remotePath }] : [];
    for (const file of files) {
      if (file.path && !fileOwners.has(file.path)) fileOwners.set(file.path, model.id);
    }
  }
  function creativeIdForService(model: ServiceModel) {
    if (directKeys.has(model.key)) return model.key.slice('audiocpp-'.length);
    for (const file of model.shared_files ?? []) {
      const id = file.path ? fileOwners.get(file.path) : undefined;
      if (id) return id;
    }
    return undefined;
  }
  const serviceCreativeIds = new Map<string, string>();
  const serviceByCreativeId = new Map<string, ServiceModel>();
  for (const model of service.rows) {
    const id = creativeIdForService(model);
    if (!id) continue;
    serviceCreativeIds.set(model.key, id);
    if (!serviceByCreativeId.has(id)) serviceByCreativeId.set(id, model);
  }
  const native = service.rows.filter(model => !serviceCreativeIds.has(model.key));
  // 两个目录独立刷新，创作目录尚未返回时也能识别已就绪的合成模型。
  const inventory: Record<string, SharedModelStatus> = { ...shared.models };
  for (const model of service.rows) {
    if (!directKeys.has(model.key)) continue;
    const id = model.key.slice('audiocpp-'.length);
    inventory[id] = mergeSharedStatus(inventory[id], model);
  }
  const groups = groupModels(catalog);
  const counts = (value: Kind) => native.filter(model => value === 'all' || model.kind === value).length
    + groups.filter(([model]) => value === 'all' || creativeKind(model) === value).length;
  const models = catalog.filter(model => kind === 'all' || creativeKind(model) === kind)
    .filter(model => !query || matches(`audiocpp-${model.id} ${model.name} ${model.family} ${model.precision} ${modelDescription(t, model)} ${t(categories[creativeKind(model)])} ${(model.dependencies ?? []).map(id => catalogById.get(id)?.name ?? id).join(' ')}`));
  const visible = native.filter(model => (kind === 'all' || kind === model.kind)
    && matches([model.key, model.name, model.family, model.description, model.backend, t(categories[model.kind]), ...(model.languages ?? [])].join(' ')));
  const row = (model: ServiceModel) => <ServiceRow key={model.key} model={model} refresh={() => refresh(n => n + 1)} />;
  const extra = {
    details: (item: ModelPackage) => {
      const serviceModel = serviceByCreativeId.get(item.id);
      const dependencies = (item.dependencies ?? []).map(id => {
        const dependency = catalogById.get(id);
        return `${dependency?.name ?? id} · ${t('@vvoice.music.status.' + statusLabelKey(shared.models[id]?.status))}`;
      });
      const partialReady = serviceModel?.status === 'ready' && shared.models[item.id]?.status !== 'ready';
      if (!serviceModel && !dependencies.length) return null;
      return <VStack key={item.id} gap={1}>
        {serviceModel ? <ServiceRow key={serviceModel.key} model={serviceModel} compact refresh={() => refresh(n => n + 1)} /> : null}
        {partialReady ? <small>{t('@vvoice.models.partialReady')}</small> : null}
        {dependencies.length ? <small>{t('@vvoice.models.dependencies')} · {dependencies.join(' · ')}</small> : null}
      </VStack>;
    },
    installed: visible.filter(model => model.status === 'ready').map(row),
    available: visible.filter(model => model.status !== 'ready').map(row),
  };
  return <>
  <VStack id="models-panel" role="tabpanel" className="settings-page" gap={4} style={{ overflowY: 'auto' }}>
    <HStack gap={3} wrap="wrap" vAlign="center" hAlign="between">
      <TextInput size="sm" label={t('@yovoice.ai.searchModels')} isLabelHidden startIcon={<Search />}
        placeholder={t('@yovoice.ai.searchModels')} value={query} onChange={setQuery} />
      <Button size="sm" icon={<RefreshCw />} label={t('@yovoice.logs.refresh')} onClick={() => refresh(n => n + 1)} />
    </HStack>
    <HStack gap={1} wrap="wrap">
      {(Object.keys(categories) as Kind[]).map(value => {
        const count = counts(value);
        return count || value === 'all' || value === kind ? <Button key={value} size="sm" aria-pressed={kind === value}
          variant={kind === value ? 'secondary' : 'ghost'} label={t(categories[value]) + ' · ' + count} onClick={() => setKind(value)} /> : null;
      })}
    </HStack>
    <small>{t('@vvoice.models.sharedHint')} <a href="https://modelscope.cn/models/vivibit/v-voice-audiocpp-gguf" target="_blank" rel="noreferrer">ModelScope · vivibit/v-voice-audiocpp-gguf</a></small>
    {shared.failed || service.failed ? <p role="alert">{t('@vvoice.models.inventoryError')}</p> : null}
    {!models.length && !visible.length ? <p>{t('@yovoice.settings.noModelMatch')}</p> : null}
    <ModelGroups models={models} state={state} draft={draft} run={run} shared={inventory} extra={extra} />
    <Button size="sm" variant="ghost" icon={<FileText size={16} />} label={t('@yovoice.settings.licenseInfo')} onClick={() => setLicenseOpen(true)} />
  </VStack>
  {licenseOpen ? <AppDialog title={t('@yovoice.settings.licenseInfo')} width={560} onClose={() => setLicenseOpen(false)}
    actions={<Button label={t('@yovoice.settings.closeLicense')} onClick={() => setLicenseOpen(false)} />}>
    <VStack gap={3}>
      <p>{t('@yovoice.settings.licenseBlurb')}</p>
      <p><a href="./model-license.txt" target="_blank" rel="noreferrer">{t('@yovoice.settings.licenseButton')}</a></p>
    </VStack>
  </AppDialog> : null}
  </>;
}

function ServiceRow({ model, refresh, compact }: { compact?: boolean; model: ServiceModel; refresh: () => void }) {
  const t = useTranslator();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function act(action: 'pull' | 'pull?force=true' | 'stop' | 'unload') {
    setBusy(true);
    setError('');
    try {
      const response = await vosFetch(`/api/v1/models/${encodeURIComponent(model.key)}/${action}`, { method: 'POST' });
      if (!response.ok) throw new Error((await response.text()).slice(0, 300));
      refresh();
    } catch (reason) { setError(reason instanceof Error ? reason.message : String(reason)); }
    finally { setBusy(false); }
  }
  const ready = model.status === 'ready';
  const status = model.task?.phase ?? model.status;
  const downloading = status === 'downloading' || status === 'pending';
  const verifying = status === 'verifying';
  const progress = model.task?.progress ?? model.progress ?? 0;
  const statusKey = downloading ? 'downloading' : verifying ? 'verifying' : status === 'failed' ? 'failed' : ready ? 'ready' : 'not_installed';
  const message = error || model.task?.error || model.error || model.inference_error;
  const features = [
    model.preferred && t('@vvoice.models.recommended'),
    model.streaming && t('@vvoice.models.streaming'),
    model.hotwords?.supported && t('@vvoice.models.hotwords'),
    model.kind === 'asr' && model.translation !== false && t('@vvoice.models.translation'),
    model.kind === 'speaker' && t('@vvoice.models.speakerOps'),
    model.voices && t('@vvoice.models.voices') + ' · ' + Object.keys(model.voices).length,
    model.loaded && t('@yovoice.runtime.modelReady'),
    ready && !model.loaded && t('@vvoice.models.onDemand'),
  ].filter(Boolean).join(' · ');
  const unload = <Button size="sm" variant="ghost" isDisabled={busy || !model.loaded} label={t('@vvoice.models.unloadService')} onClick={() => void act('unload')} />;
  if (compact) return <VStack gap={1} style={{ overflowWrap: 'anywhere' }}>
    <HStack gap={2} wrap="wrap" vAlign="center">
      <small>{[model.key, features].filter(Boolean).join(' · ')}</small>
      {model.loaded ? unload : null}
      {ready && !model.import_required && !downloading && !verifying ? <Button size="sm" variant="ghost" isDisabled={busy} label={t('@vvoice.models.redownload')} onClick={() => void act('pull?force=true')} /> : null}
    </HStack>
    {error ? <p role="alert">{error}</p> : null}
  </VStack>;
  return <VStack className="model-row settings-row" data-service-key={model.key} gap={2}>
    <HStack gap={3} wrap="wrap" vAlign="center">
      <VStack className="grow" gap={1} style={{ overflowWrap: 'anywhere' }}>
        <p className="settings-row-title">{model.name} · {t(categories[model.kind])}</p>
        <small>{[model.key, model.backend || 'sherpa-onnx', model.family, model.languages?.join(', '), features].filter(Boolean).join(' · ')}</small>
        <small>{model.description} {model.modelscope_repo ? <a href={'https://modelscope.cn/models/' + model.modelscope_repo} target="_blank" rel="noreferrer">ModelScope</a> : null}</small>
      </VStack>
      <HStack gap={2} wrap="wrap" vAlign="center">
        <small>{t('@vvoice.music.status.' + statusKey)}</small>
        {model.import_required && !ready ? <small>{t('@vvoice.models.importRequired')}</small> : null}
        {downloading ? <Button size="sm" isDisabled={busy} label={t('@yovoice.remoteVoice.cancelDownload')} onClick={() => void act('stop')} />
          : !verifying && !model.import_required ? <Button size="sm" isDisabled={busy} label={t(ready ? '@vvoice.models.redownload' : '@yovoice.settings.downloadModel')} onClick={() => void act(ready ? 'pull?force=true' : 'pull')} /> : null}
        {ready ? unload : null}
      </HStack>
    </HStack>
    {downloading ? <>
      <ProgressBar label={model.name} value={progress} max={1} isIndeterminate={!progress} />
      <small>{Math.round(progress * 100)}% · {formatBytes(model.downloaded_bytes ?? 0)} / {formatBytes(model.total_bytes ?? 0)}</small>
    </> : null}
    {message ? <p role="alert">{message}</p> : null}
  </VStack>;
}
