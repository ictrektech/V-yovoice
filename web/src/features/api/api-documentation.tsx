import { VStack } from '@astryxdesign/core/Layout';
import { useLocale, useTranslator } from '@astryxdesign/core/i18n';
import { applyServiceTheme, serviceFrameStyle } from './service-theme';

// 复用兼容服务的完整文档与多语言词库，独立文档视图不卸载编辑器或丢失草稿。
export function ApiDocumentation() {
  const locale = useLocale();
  const t = useTranslator();
  const src = `./service/?page=api&standalone=1&locale=${encodeURIComponent(locale === 'en' ? 'en-US' : locale)}`;
  return <VStack gap={0} style={{ flex: 1, minHeight: 0 }} data-testid="api-documentation">
    <VStack
      as="header"
      gap={1}
      paddingInline={10}
      paddingBlockStart={5}
      paddingBlockEnd={3}
      style={{ width: '100%', maxWidth: 'calc(var(--spacing-10) * 24)', marginInline: 'auto', flexShrink: 0 }}
    >
      <h1 style={{ fontSize: 'var(--font-size-2xl)' }}>{t('@vvoice.nav.api')}</h1>
      <p className="muted">{t('@vvoice.api.hint')}</p>
      <a href={locale.startsWith('zh') ? './voice-import.html' : './voice-import.en.html'} target="_blank" rel="noopener">
        {locale.startsWith('zh') ? 'HybRAG 转写导入与引用回听 API' : 'HybRAG transcript import and audio citations API'}
      </a>
    </VStack>
    <iframe key={src} onLoad={applyServiceTheme} title={t('@vvoice.nav.api')} src={src} style={serviceFrameStyle} />
  </VStack>;
}
