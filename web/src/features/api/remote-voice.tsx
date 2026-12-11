import { useEffect, useRef, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { Collapsible } from '@astryxdesign/core/Collapsible';
import { NumberInput } from '@astryxdesign/core/NumberInput';
import { ProgressBar } from '@astryxdesign/core/ProgressBar';
import { HStack, StackItem, VStack } from '@astryxdesign/core/Layout';
import { Text } from '@astryxdesign/core/Text';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Plus, RefreshCw } from 'lucide-react';
import { vosFetch } from '../../shared/lib/vos';
import { Selector } from '../../shared/selector';
import { ConfirmDelete } from '../../shared/ui/app-dialog';

type Target = { id: string; kind: 'ssh' | 'cluster'; profile: string; node_name?: string | null };
type WeightMode = 'auto' | 'shared' | 'copy';
type Preparation = {
  model_id: string; weight_mode: WeightMode; weight_source: 'shared' | 'copy' | 'local' | null;
  state: 'preparing' | 'registered' | 'failed' | 'interrupted'; phase: string;
  received_bytes: number; total_bytes: number; error: string | null;
};
type Deployment = {
  id: string; target_id: string; target_kind: Target['kind']; profile: string;
  node_name?: string | null; image: string; state: string; last_error?: string | null;
  shared_weights_enabled?: boolean; weight_policy?: 'nfs' | 'local' | 'copy';
  weight_reconfiguring?: boolean; preparations: Preparation[]; registered_models: string[];
};
type ComputeModel = { model_id: string; name: string; kind: string; ready: boolean; status: string; progress?: number; error?: string | null };
type ComputeNode = { id: string; kind: Target['kind']; name: string | null; profile: string | null; status: string | null; connection_error: string | null };
type Overview = { models: ComputeModel[]; targets: Target[]; images: Record<string, string>; deployments: Deployment[]; nodes?: ComputeNode[] | null };

const deploymentsPath = '/api/v1/compute/deployments';
const weights = ['auto', 'shared', 'copy'] as const;
const targetKey = (target: Target) => `${target.kind}:${target.id}:${target.profile}`;

async function payload<T>(response: Promise<Response>): Promise<T> {
  const result = await response;
  if (result.ok) return result.json() as Promise<T>;
  const body: { detail?: unknown; code?: unknown } = await result.json().catch(() => ({}));
  const code = body.detail ?? body.code;
  throw new Error(typeof code === 'string' ? code : String(result.status));
}

const errorLabels: Record<string, string> = {
  '403': 'adminRequired',
  VOICE_COMPUTE_ADMIN_REQUIRED: 'adminRequired',
  BACKEND_SHARED_MODEL_HUB_UNAVAILABLE: 'nfsUnavailable',
  VOICE_COMPUTE_SOURCE_NOT_SHARED: 'nfsSourceMissing',
  VOICE_COMPUTE_PREPARATION_INTERRUPTED: 'preparationInterrupted',
  VOICE_COMPUTE_PREPARATION_ACTIVE: 'preparationActive',
  BACKEND_EXECUTOR_TARGET_NOT_READY: 'nodeNotReady',
  VOICE_COMPUTE_PLACEMENT_UNAVAILABLE: 'placementUnavailable',
  VOICE_COMPUTE_PLACEMENT_MISMATCH: 'placementMismatch',
  VOICE_COMPUTE_DEPLOYMENT_NOT_FOUND: 'placementUnavailable',
  VOICE_COMPUTE_SOURCE_MODEL_UNAVAILABLE: 'sourceMissing',
  BACKEND_TASKS_ACTIVE: 'tasksActive',
  BACKEND_IMAGE_PULL_FAILED: 'imagePullFailed',
  VOICE_COMPUTE_TRANSCRIPTION_TIMEOUT: 'timeout',
};

const connectionLabels: Record<string, string> = {
  NODE_SSH_AUTH_REJECTED: 'sshAuthRejected',
  NODE_SSH_SUDO_FAILED: 'sshSudoFailed',
  NODE_SSH_CHECK_TIMEOUT: 'sshCheckTimeout',
  NODE_SSH_UNREACHABLE: 'sshUnreachable',
};

function nodeWarning(node: ComputeNode, overview: Overview) {
  const connection = node.connection_error && connectionLabels[node.connection_error];
  if (connection) return connection;
  if (node.status === 'offline') return 'nodeOffline';
  if (!node.profile) return 'profileUnknown';
  if (!overview.images[node.profile]) return 'profileImageMissing';
  if (!overview.targets.some(target => target.kind === node.kind && target.id === node.id)) return 'nodeNotOffered';
}

function deploymentTone(state: string, hasError: boolean): 'ok' | 'warn' | 'error' | 'muted' {
  if (hasError || state === 'failed' || state === 'cleanup_failed') return 'error';
  if (state === 'running') return 'ok';
  if (state === 'pending' || state === 'stopping' || state === 'deleting') return 'warn';
  return 'muted';
}

function primaryTone(model: ComputeModel): 'ok' | 'warn' | 'error' | 'muted' {
  if (model.ready) return 'ok';
  if (model.status === 'failed') return 'error';
  if (model.status === 'downloading' || model.status === 'verifying') return 'warn';
  return 'muted';
}

function weightPolicyKey(row: Deployment): string {
  if (row.weight_policy === 'local') return 'weight.local';
  if (row.weight_policy === 'nfs') return 'weight.nfs';
  if (row.weight_policy === 'copy') return 'weight.copy';
  return row.shared_weights_enabled ? 'weight.auto' : 'weight.copy';
}

export function RemoteVoicePanel() {
  const t = useTranslator();
  const tr = (key: string) => t(`@yovoice.remoteVoice.${key}`);
  const [overview, setOverview] = useState<Overview>();
  const [modelIds, setModelIds] = useState<Record<string, string>>({});
  const [modes, setModes] = useState<Record<string, WeightMode>>({});
  const [target, setTarget] = useState('');
  const [deployOpen, setDeployOpen] = useState(false);
  const [cpu, setCpu] = useState(0);
  const [memory, setMemory] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [remove, setRemove] = useState<{ row: Deployment; model?: string }>();
  const operation = useRef(false);
  const requestKeys = useRef(new Map<string, string>());

  const activeDeployments = overview?.deployments.filter(row => row.state !== 'removed') ?? [];
  const compatible = overview?.targets.filter(item => overview.images[item.profile]) ?? [];
  const eligible = compatible.filter(item =>
    !activeDeployments.some(row => row.target_id === item.id && row.target_kind === item.kind));
  const destination = eligible.find(item => targetKey(item) === target);
  const invalidBudget = (cpu > 0 && cpu < 100) || (memory > 0 && memory < 16);
  const targetOptions = eligible.map(item => {
    const name = item.node_name || item.id;
    const duplicate = eligible.some(other => other !== item && (other.node_name || other.id) === name);
    return { value: targetKey(item), label: duplicate ? `${name} (${item.id} · ${item.profile})` : name };
  });
  const localModels = overview?.models ?? [];
  const needsPrimaryWeights = activeDeployments.some(row => row.weight_policy !== 'local');
  const showDeployForm = eligible.length > 0 && (deployOpen || activeDeployments.length === 0);
  const noTargets = compatible.length ? 'nodesAlreadyDeployed'
    : overview?.nodes === null ? 'nodesUnavailable'
    : overview?.nodes?.length === 0 ? 'nodesNotRegistered' : 'nodesNoEligibleTargets';
  const warnings = overview?.nodes?.flatMap(node => {
    const warning = nodeWarning(node, overview);
    return warning ? [{ node, warning }] : [];
  }) ?? [];

  async function load(signal?: AbortSignal) {
    const catalog = await payload<Overview>(vosFetch(deploymentsPath, { signal }));
    if (!signal?.aborted) setOverview(catalog);
  }

  useEffect(() => {
    const controller = new AbortController();
    let checking = false;
    const refresh = async () => {
      if (operation.current || checking) return;
      checking = true;
      try { await load(controller.signal); }
      catch (reason) {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '');
      } finally { checking = false; }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 2500);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, []);

  async function run(label: string, action: () => Promise<unknown>) {
    if (operation.current) return;
    operation.current = true;
    setBusy(label);
    setError('');
    try { await action(); await load(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : ''); }
    finally { operation.current = false; setBusy(''); }
  }

  function deploy() {
    if (!destination || invalidBudget) return;
    const budgetKey = `${target}:${cpu}:${memory}`;
    const requestKey = requestKeys.current.get(budgetKey) ?? crypto.randomUUID();
    requestKeys.current.set(budgetKey, requestKey);
    void run('deploy', async () => {
      await payload(vosFetch(deploymentsPath, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          kind: destination.kind, node_id: destination.id, request_key: requestKey,
          cpu_millicores: cpu ? cpu : undefined, memory_mib: memory ? memory : undefined,
        }),
      }));
      requestKeys.current.delete(budgetKey);
      setTarget('');
      setCpu(0);
      setMemory(0);
      setDeployOpen(false);
    });
  }

  function control(id: string, action: 'start' | 'stop' | 'prepare' | 'remove' | 'removeModel', modelId?: string, mode?: WeightMode) {
    void run(`${action}:${id}`, async () => {
      const path = deploymentsPath + '/' + encodeURIComponent(id);
      const suffix = { start: '/start', stop: '/stop', prepare: '/models', remove: '', removeModel: '/models/' + encodeURIComponent(modelId ?? '') }[action];
      await payload(vosFetch(path + suffix, mode ? {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model_id: modelId, weight_mode: mode }),
      } : { method: action === 'remove' || action === 'removeModel' ? 'DELETE' : 'POST' }));
      setRemove(undefined);
    });
  }

  const labelError = (code: string) => errorLabels[code] ? tr(errorLabels[code]) : `${tr('error')} (${code})`;
  const findModel = (id: string) => localModels.find(model => model.model_id === id);
  const modelName = (id: string) => findModel(id)?.name ?? id;
  const imageDetails = (profile: string, image: string) => <VStack gap={1} className="remote-voice-details">
    <Text type="supporting">{tr('hardwareProfile')} · {profile}</Text>
    <Text type="label">{tr('backendImage')}</Text>
    <Text type="code" wordBreak="break-all">{image}</Text>
  </VStack>;

  return <>
    <VStack gap={4} data-testid="remote-voice-panel">
      <HStack className="remote-voice-header" hAlign="between" vAlign="center" gap={3} wrap="wrap">
        <VStack gap={1}>
          <h1>{tr('manage')}</h1>
          {overview && !eligible.length && activeDeployments.length > 0
            ? <Text type="supporting" role="status">{tr(noTargets)}</Text>
            : null}
        </VStack>
        <HStack gap={2} vAlign="center" wrap="wrap">
          {eligible.length > 0 && activeDeployments.length > 0 ? <Button
            label={tr('deployNew')}
            variant={showDeployForm ? 'secondary' : 'primary'}
            size="sm"
            icon={<Plus size={15} />}
            isDisabled={!!busy}
            onClick={() => setDeployOpen(open => !open)}
          /> : null}
          <Button
            label={tr('refresh')}
            variant="ghost"
            size="sm"
            icon={<RefreshCw size={15} />}
            isDisabled={!!busy}
            onClick={() => void run('refresh', async () => {})}
          />
        </HStack>
      </HStack>

      {error ? <div className="remote-voice-alert" role="alert">{labelError(error)}</div> : null}
      {!overview && !error ? <Text type="supporting" role="status">{tr('loading')}</Text> : null}

      {overview ? <>
        {showDeployForm ? <VStack className="remote-voice-card remote-voice-deploy-card" gap={3}>
          <HStack gap={2} wrap="wrap" vAlign="end">
            <StackItem size="fill">
              <Selector label={tr('target')} placeholder={tr('selectTarget')} options={targetOptions} width="100%"
                value={target} onChange={setTarget} isDisabled={!!busy || !eligible.length} />
            </StackItem>
            <Button label={tr('deploy')} variant="primary" isDisabled={!!busy || !destination || invalidBudget}
              isLoading={busy === 'deploy'} onClick={deploy} />
          </HStack>
          {destination ? <Collapsible className="remote-voice-disclosure" trigger={tr('advanced')} defaultIsOpen={false} chevronPosition="start">
            <VStack gap={3} paddingBlock={2}>
              {imageDetails(destination.profile, overview.images[destination.profile])}
              <HStack gap={2} wrap="wrap" vAlign="end">
                <NumberInput label={tr('cpuBudget')} value={cpu} onChange={value => setCpu(Math.round(value || 0))}
                  min={0} max={128000} step={100} isDisabled={!!busy} />
                <NumberInput label={tr('memoryBudget')} value={memory} onChange={value => setMemory(Math.round(value || 0))}
                  min={0} max={1048576} step={16} isDisabled={!!busy} />
              </HStack>
            </VStack>
          </Collapsible> : null}
          {destination && invalidBudget ? <Text type="supporting" role="alert">{tr('budgetInvalid')}</Text> : null}
        </VStack> : null}

        {(activeDeployments.length === 0 && !eligible.length) || warnings.length > 0 ? <VStack className="remote-voice-notice" gap={2}>
          {activeDeployments.length === 0 && !eligible.length
            ? <Text type="supporting" role="status">{tr(noTargets)}</Text>
            : null}
          {warnings.map(({ node, warning }) => <Text type="supporting" key={`${node.kind}:${node.id}`}>
            {node.name || node.id}{node.profile ? ` · ${node.profile}` : ''} · {tr(warning)}
          </Text>)}
        </VStack> : null}

        {activeDeployments.map(row => {
          const name = row.node_name || row.target_id;
          const preparations = row.preparations ?? [];
          const registered = row.registered_models ?? [];
          const running = row.state === 'running' && !row.last_error && !row.weight_reconfiguring;
          const preparing = preparations.some(item => item.state === 'preparing');
          const available = localModels.filter(item => !registered.includes(item.model_id));
          const initial = available.find(item => item.ready) ?? available[0];
          const previous = preparations.find(item => item.model_id === (modelIds[row.id] ?? initial?.model_id));
          const mode = row.weight_policy ? 'auto' : modes[row.id] ?? previous?.weight_mode ?? 'auto';
          const candidates = available.filter(item => item.ready || row.weight_policy === 'local' ||
            (!row.weight_policy && row.shared_weights_enabled && mode !== 'copy'));
          const modelId = candidates.find(item => item.model_id === (modelIds[row.id] ?? initial?.model_id))?.model_id ?? candidates[0]?.model_id;
          const stateKey = row.last_error && row.state === 'running' ? 'failed' : row.state;
          const tone = deploymentTone(row.state, !!row.last_error);
          const listedIds = [...new Set([...registered, ...preparations.map(item => item.model_id)])];

          return <VStack key={row.id} className="remote-voice-card" gap={0} role="group" aria-label={name}>
            <HStack className="remote-voice-card-head" gap={3} wrap="wrap" vAlign="center" hAlign="between">
              <HStack gap={2} wrap="wrap" vAlign="center">
                <span className="remote-voice-node-name">{name}</span>
                <span className="remote-voice-status" data-tone={tone} role="status">
                  <span className="remote-voice-status-dot" aria-hidden />
                  {tr(`state.${stateKey}`)}
                </span>
                <span className="remote-voice-tag mono">{row.profile}</span>
                <span className="remote-voice-tag">{tr(weightPolicyKey(row))}</span>
              </HStack>
              <HStack gap={2} wrap="wrap">
                {row.state === 'failed' || row.state === 'stopped' ? <Button size="sm" label={tr('start')} isDisabled={!!busy} onClick={() => control(row.id, 'start')} /> : null}
                {row.state === 'running' || row.state === 'pending' ? <Button size="sm" label={tr('stop')} isDisabled={!!busy || preparing} onClick={() => control(row.id, 'stop')} /> : null}
                {row.state !== 'deleting' && row.state !== 'stopping' ? <Button size="sm" label={tr('remove')} variant="ghost" isDisabled={!!busy || preparing} onClick={() => setRemove({ row })} /> : null}
              </HStack>
            </HStack>

            {row.last_error ? <div className="remote-voice-card-alert" role="alert">{labelError(row.last_error)}</div> : null}

            {running ? <VStack className="remote-voice-card-body" gap={3}>
              {listedIds.length > 0 ? <VStack className="remote-voice-model-list" gap={0}>
                {listedIds.map(id => {
                  const item = preparations.find(entry => entry.model_id === id);
                  const ready = registered.includes(id);
                  const meta = findModel(id);
                  const percentage = item?.total_bytes ? Math.floor(100 * item.received_bytes / item.total_bytes) : null;
                  return <VStack key={id} className="remote-voice-model-row" gap={1}>
                    <HStack gap={2} wrap="wrap" vAlign="center" hAlign="between">
                      <HStack gap={2} wrap="wrap" vAlign="center">
                        <span className="remote-voice-model-name">{modelName(id)}</span>
                        {meta?.kind ? <span className="remote-voice-tag mono">{meta.kind.toUpperCase()}</span> : null}
                        <Text type="supporting" role="status">
                          {ready ? tr('registered') : item?.state === 'preparing' ? tr(`phase.${item.phase}`) : ''}
                          {item?.state === 'preparing' && percentage !== null ? ` · ${percentage}%` : ''}
                        </Text>
                      </HStack>
                      {!preparing && (ready || item?.error) ? <Button size="sm" variant="ghost" label={tr('removeModel')} isDisabled={!!busy} onClick={() => setRemove({ row, model: id })} /> : null}
                    </HStack>
                    {item?.state === 'preparing' && percentage !== null ? <ProgressBar label={modelName(id)} isLabelHidden value={percentage} max={100} /> : null}
                    {!ready && item?.error ? <Text type="supporting" role="alert">{labelError(item.error)}</Text> : null}
                  </VStack>;
                })}
              </VStack> : !preparing && modelId ? <Text type="supporting" role="status">{tr('remoteModelNotRegistered')}</Text> : null}

              {row.weight_policy === 'nfs' ? <Text type="supporting" role="status">{tr('nfsAutomatic')}</Text> : null}
              {!preparing && row.weight_policy !== 'nfs' && (modelId || (!row.weight_policy && row.shared_weights_enabled && available.length > 0)) ? <HStack className="remote-voice-add-bar" gap={2} wrap="wrap" vAlign="end">
                {modelId ? <Selector label={tr('model')} value={modelId} options={candidates.map(item => ({
                  value: item.model_id, label: item.name,
                }))} onChange={value => setModelIds(current => ({ ...current, [row.id]: value }))} isDisabled={!!busy} /> : null}
                {!row.weight_policy ? <Selector label={tr('weightMode')} value={mode}
                  options={weights.map(value => ({ value, label: tr(`weight.${value}`) }))}
                  onChange={value => setModes(current => ({ ...current, [row.id]: value as WeightMode }))} isDisabled={!!busy} /> : null}
                {modelId ? <Button label={tr(row.weight_policy === 'local' ? 'downloadOnNode' : 'prepare')} variant="secondary" isDisabled={!!busy} onClick={() => control(row.id, 'prepare', modelId, mode)} /> : null}
              </HStack> : null}
              {!preparing && row.weight_policy !== 'nfs' && !modelId && available.length > 0 ? <Text type="supporting">{tr('sourceMissing')}</Text> : null}
            </VStack> : null}

            <div className="remote-voice-card-foot">
              <Collapsible className="remote-voice-disclosure" trigger={tr('deploymentDetails')} defaultIsOpen={false} chevronPosition="start">
                {imageDetails(row.profile, row.image)}
              </Collapsible>
            </div>
          </VStack>;
        })}

        {needsPrimaryWeights && localModels.length > 0 ? <div className="remote-voice-card remote-voice-local-card">
          <Collapsible className="remote-voice-disclosure" trigger={tr('localModels')} defaultIsOpen={false} chevronPosition="start">
            <VStack gap={3} paddingBlockStart={2}>
              <Text type="supporting">{tr('localModelsHint')}</Text>
              <VStack className="remote-voice-model-list" gap={0}>
                {localModels.map(model => {
                  const pct = model.status === 'downloading' && model.progress != null ? Math.floor(model.progress * 100) : null;
                  return <VStack key={model.model_id} className="remote-voice-model-row" gap={1}>
                    <HStack gap={2} wrap="wrap" vAlign="center" hAlign="between">
                      <HStack gap={2} wrap="wrap" vAlign="center">
                        <span className="remote-voice-model-name">{model.name}</span>
                        {model.kind ? <span className="remote-voice-tag mono">{model.kind.toUpperCase()}</span> : null}
                        <span className="remote-voice-status" data-tone={primaryTone(model)} role="status">
                          <span className="remote-voice-status-dot" aria-hidden />
                          {tr(`primaryState.${model.ready ? 'ready' : model.status}`)}
                          {pct !== null ? ` · ${pct}%` : ''}
                        </span>
                      </HStack>
                      {!model.ready && model.status !== 'verifying' ? <Button
                        size="sm"
                        variant={model.status === 'downloading' ? 'ghost' : 'secondary'}
                        label={tr(model.status === 'downloading' ? 'cancelDownload' : 'install')}
                        isDisabled={!!busy}
                        onClick={() => {
                          const action = model.status === 'downloading' ? '/stop' : '/pull';
                          const path = '/api/v1/models/' + encodeURIComponent(model.model_id) + action;
                          void run(`install:${model.model_id}`, () => payload(vosFetch(path, { method: 'POST' })));
                        }}
                      /> : null}
                    </HStack>
                    {pct !== null ? <ProgressBar label={model.name} isLabelHidden value={pct} max={100} /> : null}
                    {model.error ? <Text type="supporting" role="alert">{model.error}</Text> : null}
                  </VStack>;
                })}
              </VStack>
            </VStack>
          </Collapsible>
        </div> : null}
      </> : null}
    </VStack>

    {remove ? <ConfirmDelete title={tr(remove.model ? 'removeModel' : 'remove')}
      description={[remove.row.node_name || remove.row.target_id, remove.model ? modelName(remove.model) : '',
        tr(remove.model ? 'removeModelDescription' : 'removeDescription')].filter(Boolean).join(' · ')}
      confirmLabel={tr(remove.model ? 'removeModel' : 'remove')} busy={!!busy} onClose={() => setRemove(undefined)}
      onConfirm={() => control(remove.row.id, remove.model ? 'removeModel' : 'remove', remove.model)} /> : null}
  </>;
}
