import { useState, type ReactNode } from 'react';
import { ResizeHandle, type ResizableProps } from '@astryxdesign/core/Resizable';
import { Button } from '@astryxdesign/core/Button';
import { Divider } from '@astryxdesign/core/Divider';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { useTranslator } from '@astryxdesign/core/i18n';
import { AudioLines, Captions, ChevronRight, Disc3, Library, Mic, Music, Pencil, Settings2, Trash2, Wrench } from 'lucide-react';
import { featureHidden, projectKind, type Draft, type ModelPackage, type State } from '../shared/workbench';
import { overflowTitle } from '../shared/ui/overflow-title';
import { UpdateSidebarCard } from '../features/update/update-notice';
import { ModelUpdateSidebarCard } from '../features/settings/model-update-card';
import { runtimeCapabilities } from '../shared/lib/runtime';
import { readLocal, writeLocal } from '../shared/lib/local-store';
import { serviceToolTabs } from '../features/api/service-tools';

// 侧栏：按上游顺序展示主业务入口，VOS 专属能力收敛为「模型与节点」与「服务工具」分组。
export function SidebarNav(props: {
  page: string;
  setPage: (id: string) => void;
  newDraft: ReactNode;
  state: State;
  catalog: ModelPackage[];
  catalogRevision: string;
  openSettings: (modelId: string) => void;
  draft: Draft;
  selectDraft: (item: Draft) => void;
  removeDraft: (item: Draft) => void;
  resizable: ResizableProps;
}) {
  const t = useTranslator();
  const { page, setPage, newDraft, state, catalog, catalogRevision, openSettings, draft, selectDraft, removeDraft, resizable } = props;
  const [recentOpen, setRecentOpen] = useState(() => readLocal('yovoice-recent-open') !== 'false');
  const projectActive = page === 'create' || page === 'history';
  const modelsActive = page === 'models' || page === 'models-creative' || page === 'models-nodes';
  const toolsActive = page === 'service-tools' || serviceToolTabs.has(page);

  return <VStack as="nav" className="sidebar" aria-label={t('@yovoice.nav.main')} gap={6} data-testid="sidebar" style={runtimeCapabilities.isVos ? { overflowY: 'auto' } : undefined}>
    {newDraft}
    <VStack className="sidebar-destinations" gap={2}>
      {/* 上游主入口顺序：语音生成、语音转写、故事配音、音乐生成、我的声音、社区音乐。 */}
      {(['text', 'transcribe', 'story', 'music'] as const).filter(kind => kind === 'text' || !featureHidden(state.preferences, kind)).map(kind => {
        if (kind === 'transcribe') {
          return <Button key={kind} data-testid="nav-transcribe" label={t('@yovoice.nav.transcribe')} variant="ghost" icon={<Captions />} className={`nav-item ${page === 'transcribe' ? 'selected' : ''}`} aria-current={page === 'transcribe' ? 'page' : undefined} onClick={() => setPage('transcribe')} />;
        }
        // 编曲与音效并入音乐生成：三类作品都高亮「音乐生成」。
        const group = (k: string) => k === 'score' || k === 'sfx' ? 'music' : k;
        const selected = group(page) === kind || (projectActive && group(projectKind(draft)) === kind);
        return <Button key={kind} data-testid={`nav-${kind}`} label={t(`@yovoice.project.${kind}`)} variant="ghost" icon={kind === 'text' ? <Mic /> : kind === 'story' ? <Pencil /> : <Music />} className={`nav-item ${selected ? 'selected' : ''}`} aria-current={selected ? 'page' : undefined} onClick={() => setPage(kind)} />;
      })}
      <Button data-testid="nav-characters" label={t('@yovoice.nav.characters')} variant="ghost" icon={<AudioLines />} className={`nav-item ${page === 'characters' || page === 'voices' ? 'selected' : ''}`} aria-current={page === 'characters' || page === 'voices' ? 'page' : undefined} onClick={() => setPage('characters')} />
      {runtimeCapabilities.hasCommunityMusic && !featureHidden(state.preferences, 'music') ? <Button data-testid="nav-community-music" label={t('@yovoice.nav.communityMusic')} variant="ghost" icon={<Disc3 />} className={`nav-item ${page === 'community-music' ? 'selected' : ''}`} aria-current={page === 'community-music' ? 'page' : undefined} onClick={() => setPage('community-music')} /> : null}
      {runtimeCapabilities.hasServiceTools ? <>
        <Divider />
        <VStack gap={1} data-testid="nav-vos-group">
          <Button data-testid="nav-models" label={t('@vvoice.nav.models')} variant="ghost" icon={<Library />} className={`nav-item ${modelsActive ? 'selected' : ''}`} aria-current={modelsActive ? 'page' : undefined} onClick={() => setPage('models')} />
          <Button data-testid="nav-service-tools" label={t('@vvoice.nav.serviceTools')} variant="ghost" icon={<Wrench />} className={`nav-item ${toolsActive ? 'selected' : ''}`} aria-current={toolsActive ? 'page' : undefined} onClick={() => setPage('service-tools')} />
        </VStack>
      </> : null}
    </VStack>
    <details className="recent-projects" open={recentOpen}>
      <summary onClick={event => { event.preventDefault(); const open = !recentOpen; setRecentOpen(open); writeLocal('yovoice-recent-open', String(open)); }}><ChevronRight aria-hidden />{t('@yovoice.nav.recent')}</summary>
      <VStack className="project-list" gap={1}>{[...state.drafts].sort((a, b) => (b.updatedAt ?? '').localeCompare(a.updatedAt ?? '')).slice(0, 5).map(item => <HStack key={item.id} className={`project-row ${item.id === draft.id && page === 'create' ? 'current' : ''}`} gap={0}>
        <Button label={item.id === draft.id ? draft.title : item.title} variant="ghost" size="sm" className="project-link grow" onPointerEnter={overflowTitle} aria-current={item.id === draft.id && page === 'create' ? 'page' : undefined} onClick={() => selectDraft(item)} />
        <Button className="project-quick-delete" label={t('@yovoice.nav.deleteProject', { title: item.id === draft.id ? draft.title : item.title })} icon={<Trash2 />} isIconOnly size="sm" variant="ghost" onClick={() => removeDraft(item.id === draft.id ? draft : item)} />
      </HStack>)}</VStack>
    </details>
    <VStack className="sidebar-bottom" gap={3}><ModelUpdateSidebarCard state={state} catalog={catalog} revision={catalogRevision} openSettings={openSettings} /><UpdateSidebarCard />
      <Button data-testid="nav-settings" label={t('@yovoice.nav.settings')} icon={<Settings2 size={18} />} variant="ghost" className={`nav-item ${page === 'settings' ? 'selected' : ''}`} aria-current={page === 'settings' ? 'page' : undefined} onClick={() => setPage('settings')} /></VStack>
    <ResizeHandle label={t('@yovoice.nav.resize')} direction="horizontal" position="overlay" pillPlacement="center" resizable={resizable} isAlwaysVisible={false} />
  </VStack>;
}
