import { lazy, Suspense } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { Tab, TabList } from '@astryxdesign/core/TabList';
import { useTranslator } from '@astryxdesign/core/i18n';
import { SpeechService } from './speech-service';

const ApiDocumentation = lazy(() => import('./api-documentation').then(module => ({ default: module.ApiDocumentation })));
const DialoguePage = lazy(() => import('../dialogue/dialogue-page').then(module => ({ default: module.DialoguePage })));

export type ServiceToolTab = 'tts' | 'speaker' | 'hotwords' | 'dialogue' | 'api-docs';

export const serviceToolTabs = new Set<string>(['tts', 'speaker', 'hotwords', 'dialogue', 'api-docs']);

// 统一「服务工具」入口：收拢 TTS、声纹、热词、实时对话和 API 文档，不再占用主侧栏顶层位置。
export function ServiceToolsPage({
  tab,
  onTabChange,
  dialogueAvailable,
  openPrepare,
}: {
  tab: ServiceToolTab;
  onTabChange: (next: ServiceToolTab) => void;
  dialogueAvailable: boolean;
  openPrepare: () => void;
}) {
  const t = useTranslator();
  const activeTab: ServiceToolTab = tab === 'dialogue' && !dialogueAvailable ? 'tts' : tab;
  return <VStack gap={0} style={{ flex: 1, minHeight: 0 }} data-testid="service-tools-page">
    <HStack paddingInline={4} paddingBlock={3} gap={3} hAlign="between" vAlign="center" wrap="wrap">
      <TabList
        value={activeTab}
        onChange={value => onTabChange(value as ServiceToolTab)}
        role="tablist"
        hasDivider
      >
        <Tab value="tts" label={t('@vvoice.nav.tts')} panelId="service-tool-tts" />
        <Tab value="speaker" label={t('@vvoice.nav.speaker')} panelId="service-tool-speaker" />
        <Tab value="hotwords" label={t('@vvoice.nav.hotwords')} panelId="service-tool-hotwords" />
        {dialogueAvailable ? <Tab value="dialogue" label={t('@vvoice.nav.dialogue')} panelId="service-tool-dialogue" /> : null}
        <Tab value="api-docs" label={t('@vvoice.nav.api')} panelId="service-tool-api-docs" />
      </TabList>
      <Button data-testid="prepare-models" size="sm" label={t('@vvoice.models.prepare')} aria-haspopup="dialog" onClick={openPrepare} />
    </HStack>
    <VStack id={`service-tool-${activeTab}`} style={{ flex: 1, minHeight: 0 }} gap={0}>
      {activeTab === 'api-docs'
        ? <Suspense fallback={<p role="status">{t('@yovoice.app.loading')}</p>}><ApiDocumentation /></Suspense>
        : activeTab === 'dialogue'
          ? <Suspense fallback={<p className="loading" role="status">{t('@yovoice.app.loading')}</p>}><DialoguePage /></Suspense>
          : <SpeechService page={activeTab} />}
    </VStack>
  </VStack>;
}
