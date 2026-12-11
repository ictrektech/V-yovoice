import { test, expect } from '@playwright/test';
import { emptyState } from '../src/shared/workbench';
import { readFileSync } from 'node:fs';

const catalog = JSON.parse(readFileSync(new URL('../../internal/catalog/catalog.json', import.meta.url), 'utf8')).models;

for (const locale of ['zh-CN', 'en-US']) {
  test(`VOS API 文档同源内嵌可见：${locale}`, async ({ page }) => {
    test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 前端构建');
    await page.addInitScript((locale) => {
      localStorage.setItem('v-voice-creator-locale', locale);
      window.vos_platform = { getState: async () => ({ locale }), api: { v1000: { oauth2: {
        authorize: async input => ({ code: 'fixture-code', state: input.state }),
        token: async () => ({ access_token: 'fixture-token', expires_in: 3600 }),
      } } } };
    }, locale);
    const state = emptyState();
    state.preferences.introSeen = true;
    state.preferences.tourSeen = true;
    await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true, approved_model_count: 0 } }));
    await page.route('**/api/v1/discovery', route => route.fulfill({ json: { models: [] } }));
    await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [] }));
    await page.route('**/studio-api/call', route => route.fulfill({ json: { result: { state, catalog, catalogRevision: 'fixture', assistant: { available: false } } } }));
    let loadImage!: () => void;
    const imageReady = new Promise<void>(resolve => { loadImage = resolve; });
    await page.route('**/service/theme-delay.svg', async route => {
      await imageReady;
      await route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>' });
    });
    await page.route('**/service/?**', route => route.fulfill({ contentType: 'text/html', body: '<!doctype html><main><h1>API contract fixture</h1><img src="theme-delay.svg" alt=""></main>' }));
    await page.goto('/');
    await page.getByTestId('nav-service-tools').click();
    await page.getByRole('tab', { name: locale === 'zh-CN' ? 'API 文档' : 'API documentation' }).click();
    const frame = page.getByTestId('api-documentation').locator('iframe');
    const content = page.frameLocator('[data-testid="api-documentation"] iframe');
    try {
      await expect(frame).toHaveAttribute('src', new RegExp(`locale=${locale}`));
      await expect(content.locator('h1')).toHaveText('API contract fixture');
      await expect(frame).toHaveCSS('visibility', 'hidden');
    } finally {
      loadImage();
    }
    await expect(content.locator('html')).toHaveAttribute('data-workbench-theme', 'true');
    await expect(content.getByRole('heading', { name: 'API contract fixture' })).toBeVisible();
  });
}
