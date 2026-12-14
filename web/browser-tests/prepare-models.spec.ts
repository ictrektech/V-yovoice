import { test, expect } from '@playwright/test';
import { emptyState } from '../src/shared/workbench';
import { readFileSync } from 'node:fs';
const catalog = JSON.parse(readFileSync(new URL('../../internal/catalog/catalog.json', import.meta.url), 'utf8')).models;

test('模型页可原地准备相关模型，关闭不离开原页面，未暴露 PyTorch 配乐', async ({ page }) => {
  test.setTimeout(60000);
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await page.addInitScript(() => {
    localStorage.setItem('v-voice-creator-locale', 'zh-CN');
    window.vos_platform = { getState: async () => ({ locale: 'zh-CN' }), api: { v1000: { oauth2: {
      authorize: async input => ({ code: 'fixture-code', state: input.state }),
      token: async () => ({ access_token: 'fixture-token', expires_in: 3600 }),
    } } } };
  });
  await page.route('**/service/**', route => route.fulfill({ contentType: 'text/html', body: '<html><body>Speech model preparation</body></html>' }));
  let downloading = '';
  await page.route('**/studio-api/call', route => {
    const request = route.request().postDataJSON();
    if (request.method === 'model.download') downloading = request.data.id;
    if (request.method === 'model.cancel') downloading = '';
    return route.fulfill({ json: { result: { state: emptyState(), catalog, engine: { version: 'v0.9.1', minimum: 'v0.9.1' }, desktop: false } } });
  });
  await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true, approved_model_count: 1 } }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: downloading ? [{ key: `audiocpp-${downloading}`, status: 'downloading', downloaded_bytes: 100, total_bytes: 1000 }] : [] }));
  await page.goto('/');
  await expect(page.getByTestId('nav-background-music')).toHaveCount(0);
  await expect(page.getByTestId('nav-transcribe')).toBeVisible();
  await expect(page.getByRole('button', { name: '识别文字', exact: true })).toHaveCount(0);

  // 「模型与节点」页提供准备模型入口，打开与关闭不离开当前页面。
  await page.getByTestId('nav-models').click();
  await page.getByTestId('prepare-models').click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('[data-model-id]').first()).toBeVisible();
  await dialog.getByRole('button', { name: '关闭', exact: true }).last().click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTestId('nav-models')).toHaveClass(/selected/);
});
