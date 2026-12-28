import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { useTranslator } from '@astryxdesign/core/i18n';
import type { Draft, ModelPackage, State } from '../../shared/workbench';
import { ModelCatalog } from './model-catalog';
import { RemoteVoicePanel } from './remote-voice';

// 统一「模型与节点」入口：集中管理语音/声纹模型、创作模型与音色库、节点部署与模型准备。
export function ModelManagement({
  category,
  onCategoryChange,
  openPrepare,
  state,
  catalog,
  draft,
  run,
}: {
  category: 'models' | 'nodes';
  onCategoryChange: (next: 'models' | 'nodes') => void;
  openPrepare: () => void;
  state: State;
  catalog: ModelPackage[];
  draft: Draft;
  run: (task: () => Promise<unknown>) => void;
}) {
  const t = useTranslator();
  return <VStack gap={3} style={{ flex: 1, minHeight: 0 }} data-testid="model-management">
    <HStack paddingInline={4} paddingBlock={3} gap={3} hAlign="between" vAlign="center" wrap="wrap">
      <TabList
        value={category}
        onChange={value => onCategoryChange(value === 'nodes' ? 'nodes' : 'models')}
        role="tablist"
        hasDivider
      >
        <Tab value="models" label={t('@vvoice.models.manage')} panelId="models-panel" />
        <Tab value="nodes" label={t('@yovoice.remoteVoice.manage')} panelId="nodes-panel" />
      </TabList>
      <HStack gap={2} vAlign="center" wrap="wrap">
        <Button data-testid="prepare-models" size="sm" label={t('@vvoice.models.prepare')} aria-haspopup="dialog" onClick={openPrepare} />
      </HStack>
    </HStack>
    {category === 'nodes'
      ? <VStack id="nodes-panel" className="settings-page remote-voice-page" gap={5} style={{ overflowY: 'auto' }}><RemoteVoicePanel /></VStack>
      : <ModelCatalog state={state} catalog={catalog} draft={draft} run={run} />}
  </VStack>;
}
