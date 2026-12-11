import { useEffect, useState } from 'react';
import { HStack } from '@astryxdesign/core/Layout';
import { useTranslator } from '@astryxdesign/core/i18n';
import { Selector } from '../../shared/selector';
import {
  fetchWorkbenchPlacements,
  readSavedWorkbenchNode,
  saveWorkbenchNode,
  setWorkbenchPlacements,
  workbenchChoiceKey,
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
  const [unavailable, setUnavailable] = useState(false);
  const options = new Map(placements.map(row => [workbenchChoiceKey(row), row]));
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const items = await fetchWorkbenchPlacements(controller.signal);
        if (!controller.signal.aborted) { setPlacements(items); setWorkbenchPlacements(items); setUnavailable(false); }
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
