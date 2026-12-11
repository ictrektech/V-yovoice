import { useEffect, useState } from 'react';
import { HStack } from '@astryxdesign/core/Layout';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Selector } from '../../shared/selector';
import {
  fetchWorkbenchCompute,
  readSavedWorkbenchNode,
  saveWorkbenchNode,
  setWorkbenchComputeState,
  workbenchChoiceKey,
  type ComputeNode,
  type WorkbenchPlacement,
} from '../../shared/lib/runtime';

export function WorkbenchExecutionNode({ actual, selected, busy, visible = true }: { actual?: string; selected?: string; busy: boolean; visible?: boolean }) {
  const t = useTranslator();
  const [node, setNode] = useState<WorkbenchPlacement | undefined>(() => {
    const saved = readSavedWorkbenchNode();
    if (saved) saveWorkbenchNode(saved);
    return saved;
  });
  const [placements, setPlacements] = useState<WorkbenchPlacement[]>([]);
  const [nodes, setNodes] = useState<ComputeNode[]>([]);
  const [unavailable, setUnavailable] = useState(false);
  // 按 deployment_id 合并全部运行中的远端算力节点与已登记部署，优先使用已登记项中的真实调度器 node_id。
  const byDeployment = new Map<string, WorkbenchPlacement>();
  for (const row of placements) {
    if (!byDeployment.has(row.deployment_id)) byDeployment.set(row.deployment_id, row);
  }
  for (const row of nodes) {
    if (!byDeployment.has(row.deployment_id)) {
      byDeployment.set(row.deployment_id, {
        deployment_id: row.deployment_id,
        node_id: row.node_id,
        node_name: row.node_name,
        profile: row.profile,
        model_id: row.ready_models[0] ?? '',
      });
    }
  }
  const options = new Map(Array.from(byDeployment.values(), row => [workbenchChoiceKey(row), row]));
  // 若本地保存的节点在首次登记前记录了旧的 target_id，收到真实调度器 node_id 后自动静默同步，避免提交任务时节点 ID 不匹配。
  useEffect(() => {
    if (!node) return;
    const fromPlacement = placements.find(row => row.deployment_id === node.deployment_id);
    const fromNode = nodes.find(row => row.deployment_id === node.deployment_id);
    const fresh: WorkbenchPlacement | undefined = fromPlacement ?? (fromNode ? {
      deployment_id: fromNode.deployment_id,
      node_id: fromNode.node_id,
      node_name: fromNode.node_name,
      profile: fromNode.profile,
      model_id: fromNode.ready_models[0] ?? '',
    } : undefined);
    if (fresh && fresh.node_id !== node.node_id) {
      setNode(fresh);
      saveWorkbenchNode(fresh);
    }
  }, [node, placements, nodes]);
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const result = await fetchWorkbenchCompute(controller.signal);
        if (!controller.signal.aborted) {
          setPlacements(result.items);
          setNodes(result.nodes);
          setWorkbenchComputeState(result.items, result.nodes);
          setUnavailable(false);
        }
      } catch {
        if (!controller.signal.aborted) setUnavailable(true);
      } finally { pending = false; }
    }
    void refresh();
    const timer = window.setInterval(refresh, 4500);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, []);
  const stale = !!node && !options.has(workbenchChoiceKey(node));
  const label = (value: string) => t(`@yovoice.remoteVoice.${value}`);
  if (!visible) return null;
  return <HStack gap={2} wrap="wrap" vAlign="end" data-testid="workbench-execution-node">
    <Selector label={label('workbenchNode')} value={node ? workbenchChoiceKey(node) : 'local'} isDisabled={busy} size="sm"
      options={[
        { value: 'local', label: label('primary') },
        ...Array.from(options, ([value, row]) => ({ value, label: `${row.node_name || row.node_id} · ${row.profile}` })),
        ...(stale ? [{ value: workbenchChoiceKey(node), label: `${node.node_name || node.node_id} · ${label('placementUnavailable')}`, disabled: true }] : []),
      ]}
      onChange={value => {
        const row = options.get(value);
        setNode(row);
        saveWorkbenchNode(row);
      }} />
    {unavailable ? <small role="status">{label('workbenchUnavailable')}</small> : null}
    {actual ? <small role="status">{label('actualNode')} {actual}</small> : selected ? <small role="status">{label('workbenchQueued')} {selected}</small> : null}
  </HStack>;
}
