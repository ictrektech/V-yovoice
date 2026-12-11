import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { useTranslator } from '@astryxdesign/core/i18n';
import type { Draft, ModelPackage, State } from '../../shared/workbench';
import { ModelGroups } from '../settings/model-list';
import { SpeechService } from './speech-service';
import { RemoteVoicePanel } from './remote-voice';
import { useSharedModelInventory } from '../../shared/lib/model-inventory';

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
  category: 'speech' | 'creative' | 'nodes';
  onCategoryChange: (next: 'speech' | 'creative' | 'nodes') => void;
  openPrepare: () => void;
  state: State;
  catalog: ModelPackage[];
  draft: Draft;
  run: (task: () => Promise<unknown>) => void;
}) {
  const t = useTranslator();
  const { models: shared, failed } = useSharedModelInventory(category === 'creative');
  return <VStack gap={3} style={{ flex: 1, minHeight: 0 }} data-testid="model-management">
    <HStack paddingInline={4} paddingBlock={3} gap={3} hAlign="between" vAlign="center" wrap="wrap">
      <TabList
        value={category}
        onChange={value => onCategoryChange(value === 'creative' ? 'creative' : value === 'nodes' ? 'nodes' : 'speech')}
        role="tablist"
        hasDivider
      >
        <Tab value="speech" label={t('@vvoice.models.speechNav')} panelId="speech-models-panel" />
        <Tab value="creative" label={t('@vvoice.models.creativeNav')} panelId="creative-models-panel" />
        <Tab value="nodes" label={t('@yovoice.remoteVoice.manage')} panelId="nodes-panel" />
      </TabList>
      <HStack gap={2} vAlign="center" wrap="wrap">
        <Button data-testid="prepare-models" size="sm" label={t('@vvoice.models.prepare')} aria-haspopup="dialog" onClick={openPrepare} />
      </HStack>
    </HStack>
    {category === 'speech'
      ? <VStack id="speech-models-panel" style={{ flex: 1, minHeight: 0 }}><SpeechService page="models" /></VStack>
      : category === 'nodes'
        ? <VStack id="nodes-panel" className="settings-page remote-voice-page" gap={5} style={{ overflowY: 'auto' }}><RemoteVoicePanel /></VStack>
        : <VStack id="creative-models-panel" className="settings-page" gap={6} style={{ overflowY: 'auto' }}>
        <VStack as="header" gap={2} style={{ height: 'auto', alignItems: 'stretch' }}>
          <h1>{t('@vvoice.models.creativeTab')}</h1>
          <p>{t('@vvoice.models.sharedHint')}</p>
          <a href="https://modelscope.cn/models/vivibit/v-voice-audiocpp-gguf" target="_blank" rel="noreferrer">ModelScope · vivibit/v-voice-audiocpp-gguf</a>
        </VStack>
        {failed ? <p role="alert">{t('@vvoice.models.inventoryError')}</p> : null}
        <ModelGroups models={catalog} state={state} draft={draft} run={run} shared={shared} />
      </VStack>}
  </VStack>;
}
