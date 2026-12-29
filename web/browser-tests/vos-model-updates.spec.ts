import { test, expect, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { emptyState } from '../src/shared/workbench';

const catalog = JSON.parse(readFileSync(new URL('../../internal/catalog/catalog.json', import.meta.url), 'utf8')).models;
const previous = JSON.parse(readFileSync(new URL('../../internal/catalog/previous-model-files.json', import.meta.url), 'utf8'));

async function prepareVos(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('v-voice-creator-locale', 'zh-CN');
    window.vos_platform = { getState: async () => ({ locale: 'zh-CN' }), api: { v1000: { oauth2: {
      authorize: async input => ({ code: 'fixture-code', state: input.state }),
      token: async () => ({ access_token: 'fixture-token', expires_in: 3600 }),
    } } } };
  });
}

test('VOS 两个模型目录独立刷新时保留已安装和下载进度', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await prepareVos(page);
  const state = emptyState();
  const id = 'index-2.5-q8';
  await page.route('**/api/v1/models', route => route.fulfill({ json: [
    { key: `audiocpp-${id}`, kind: 'tts', name: 'Index', status: 'downloading',
      task: { phase: 'downloading', progress: 0.5, error: '' } },
  ] }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [{ key: `audiocpp-${id}`, status: 'ready' }] }));
  await page.route('**/studio-api/call', route => route.fulfill({ json: { result: { state, catalog, catalogRevision: 'skewed-catalog', assistant: { available: false } } } }));

  await page.goto('/');
  await page.getByTestId('nav-models').click();
  const row = page.locator(`[data-model-id="${id}"]`);
  await expect(row).toHaveAttribute('data-installed', 'true');
  await expect(row.getByRole('progressbar')).toBeVisible();
  await expect(row.getByRole('button', { name: '暂停' })).toBeVisible();
});

test('VOS 对齐权重作为独立辅助模型并合并重复的 ASR 行', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await prepareVos(page);
  const state = emptyState();
  const asr = 'qwen3-asr-0.6b-q8';
  const aligner = 'qwen3-forced-aligner-0.6b-q8';
  await page.route('**/api/v1/models', route => route.fulfill({ json: [{
    key: 'qwen3-asr-0.6b', kind: 'asr', name: 'Qwen3-ASR 0.6B Q8', status: 'ready', loaded: true,
    shared_files: [{ path: 'Qwen3-ASR-0.6B-GGUF/qwen3-asr-0.6b-q8_0.gguf' }],
  }] }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [
    { key: `audiocpp-${asr}`, status: 'not_installed', error: 'shared model files are incomplete' },
    { key: `audiocpp-${aligner}`, status: 'not_installed' },
  ] }));
  await page.route('**/studio-api/call', route => route.fulfill({ json: { result: { state, catalog, catalogRevision: 'dependency-catalog', assistant: { available: false } } } }));

  await page.goto('/');
  await page.getByTestId('nav-models').click();
  const panel = page.locator('#models-panel');
  await expect(panel.locator('[data-service-key="qwen3-asr-0.6b"]')).toHaveCount(0);
  const asrRow = panel.locator(`[data-model-id="${asr}"]`);
  await expect(asrRow).toBeVisible();
  await expect(asrRow).toContainText('主模型已就绪，缺少依赖模型');
  await expect(asrRow).toContainText('依赖 · Qwen3 Forced Aligner 0.6B · 未安装');
  await expect(panel.locator(`[data-model-id="${aligner}"]`)).toBeVisible();
  await expect(panel.getByRole('button', { name: /辅助模型/ })).toBeVisible();
});

test('VOS 旧模型更新使用管理员共享更新接口，时间轴导入走真实传输', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await prepareVos(page);
  const state = emptyState();
  const id = 'index-2.5-q8';
  state.models = [{ id, path: '/modelhub/shared/index.gguf', managed: false, sha256: previous.find((model: { id: string }) => model.id === id).sha256 }];
  let installed = false;
  let loaded = true;
  await page.route('**/api/v1/models', route => route.fulfill({ json: [
    { key: 'audiocpp-' + id, kind: 'tts', name: 'Index', status: 'ready', loaded },
    { key: 'sense-test', name: 'Sense Test', kind: 'asr', family: 'sense', status: installed ? 'ready' : 'not_installed' },
  ] }));
  await page.route('**/api/v1/models/audiocpp-index-2.5-q8/unload', route => {
    loaded = false;
    return route.fulfill({ json: { status: 'unloaded' } });
  });
  await page.route('**/api/v1/models/sense-test/pull', route => {
    expect(route.request().headers().authorization).toBe('Bearer fixture-token');
    installed = true;
    return route.fulfill({ json: { status: 'active' } });
  });
  let updated = false;
  let imported = false;
  await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true, approved_model_count: 1 } }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [{ key: `audiocpp-${id}`, status: 'ready', ...(updated ? { task: { phase: 'downloading', progress: 0.5, error: '' } } : {}) }] }));
  await page.route('**/api/v1/models/audiocpp-index-2.5-q8/pull?force=true', route => {
    expect(route.request().headers().authorization).toBe('Bearer fixture-token');
    updated = true;
    return route.fulfill({ status: 202, json: { status: 'active' } });
  });
  await page.route('**/studio-api/call', route => {
    const request = route.request().postDataJSON();
    if (request.method === 'timeline.fromGeneration') {
      expect(request.data.id).toBe('confirmed-generation');
      imported = true;
      return route.fulfill({ json: { result: { id: 'server-asset', name: 'Server audio', fileName: 'server.wav', duration: 1 } } });
    }
    return route.fulfill({ json: { result: { state, catalog, catalogRevision: 'new-catalog', assistant: { available: false } } } });
  });
  await page.goto('/');
  await page.getByTestId('nav-models').click();
  const panel = page.locator('#models-panel');
  const native = panel.locator('[data-service-key="sense-test"]');
  await expect(native).toBeVisible();
  await expect(panel.locator('[data-service-key^="audiocpp-"]')).toHaveCount(0);
  await expect(panel.locator('[data-model-ids~="' + id + '"]')).toHaveCount(1);
  await expect(panel.getByText('OmniVoice 仅限非商业用途', { exact: true })).toHaveCount(0);
  await panel.getByRole('button', { name: '模型许可说明' }).click();
  const licenses = page.getByRole('dialog');
  await expect(licenses.getByRole('heading', { name: '模型许可说明' })).toBeVisible();
  await expect(licenses.getByText('OmniVoice 仅限非商业用途', { exact: true })).toBeVisible();
  await expect(licenses.getByRole('link', { name: 'IndexTTS 协议' })).toHaveAttribute('href', './model-license.txt');
  await licenses.getByRole('button', { name: '关闭协议' }).click();
  await expect(licenses).toHaveCount(0);
  const ids = await panel.locator('[data-model-ids]').evaluateAll(rows => rows.flatMap(row => row.getAttribute('data-model-ids')!.split(' ')));
  expect(ids.sort()).toEqual(catalog.map((model: { id: string }) => model.id).sort());
  await page.setViewportSize({ width: 768, height: 860 });
  expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
  await page.setViewportSize({ width: 1440, height: 920 });
  await panel.getByRole('button', { name: /语音识别 ASR/ }).click();
  await expect(panel.locator('[data-model-ids~="' + id + '"]')).toHaveCount(0);
  await native.getByRole('button', { name: '下载模型' }).click();
  await expect(native.getByText('已就绪')).toBeVisible();
  await panel.getByRole('button', { name: /全部/ }).click();
  const search = panel.getByPlaceholder('搜索模型');
  await search.fill(id);
  const unload = panel.getByRole('button', { name: '卸载语音服务实例' });
  await unload.click();
  await expect(unload).toHaveCount(0);
  await expect(page.locator(`[data-model-id="${id}"]`)).toContainText('按需加载');
  await expect(native).toHaveCount(0);
  await page.locator(`[data-model-id="${id}"]`).getByRole('button', { name: '更新', exact: true }).click();
  await expect.poll(() => updated).toBeTruthy();
  const progress = page.locator(`[data-model-id="${id}"] [role="progressbar"]`);
  await expect(progress).toBeVisible();
  await expect.poll(() => progress.evaluate(bar => {
    const now = Number(bar.getAttribute('aria-valuenow') ?? 0);
    const max = Number(bar.getAttribute('aria-valuemax') ?? 1);
    return max > 0 ? now / max : 0;
  })).toBe(0.5);
  await page.getByTestId('nav-settings').click();
  await expect(page.locator('[data-model-ids]')).toHaveCount(0);
  await expect(page.getByTestId('settings-open-models')).toHaveCount(0);
  const asset = await page.evaluate(async () => {
    const clientPath = '/src/shared/lib/client.ts';
    const { importTimelineGeneration } = await import(/* @vite-ignore */ clientPath);
    return importTimelineGeneration('confirmed-generation');
  });
  expect(imported).toBeTruthy();
  expect(asset.id).toBe('server-asset');
});

test('VOS 卸载创作模型运行时显示等待和完成反馈', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await prepareVos(page);
  const state = emptyState();
  const id = 'qwen3-tts-customvoice-q8';
  let forgetCalled = false;
  let releaseForget: () => void = () => undefined;
  const forgetReleased = new Promise<void>(resolve => { releaseForget = resolve; });
  await page.route('**/api/v1/models', route => route.fulfill({ json: [
    { key: `audiocpp-${id}`, kind: 'tts', name: 'Qwen3-TTS 1.7B CustomVoice Q8', status: 'ready', loaded: false },
  ] }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [{ key: `audiocpp-${id}`, status: 'ready' }] }));
  await page.route('**/studio-api/call', async route => {
    const request = route.request().postDataJSON();
    if (request.method === 'model.forget') {
      expect(request.data).toEqual({ id });
      forgetCalled = true;
      await forgetReleased;
      return route.fulfill({ json: { result: true } });
    }
    return route.fulfill({ json: { result: { state, catalog, catalogRevision: 'unload-catalog', assistant: { available: false } } } });
  });
  await page.goto('/');
  await page.getByTestId('nav-models').click();
  const row = page.locator(`[data-model-id="${id}"]`);
  const unload = row.getByRole('button', { name: '卸载运行时' });
  await unload.click();
  await expect.poll(() => forgetCalled).toBe(true);
  await expect(unload).toBeDisabled();
  releaseForget();
  await expect(row.getByTestId('runtime-unload-notice')).toHaveText('运行时已卸载');
  await expect(unload).toBeEnabled();
});

test('VOS 暂停更新后清除下载任务并提示已暂停', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await prepareVos(page);
  const state = emptyState();
  const id = 'qwen3-tts-customvoice-q8';
  let cancelled = false;
  await page.route('**/api/v1/models', route => route.fulfill({ json: [
    { key: `audiocpp-${id}`, kind: 'tts', name: 'Qwen3-TTS 1.7B CustomVoice Q8', status: 'ready', loaded: false },
  ] }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [{
    key: `audiocpp-${id}`, status: 'ready',
    ...(cancelled ? {} : { task: { id: 'task-download', phase: 'downloading', progress: 0.5, error: '' } }),
  }] }));
  await page.route('**/studio-api/call', route => {
    const request = route.request().postDataJSON();
    if (request.method === 'model.cancel') {
      expect(request.data).toEqual({ id });
      cancelled = true;
      return route.fulfill({ json: { result: true } });
    }
    return route.fulfill({ json: { result: { state, catalog, catalogRevision: 'pause-catalog', assistant: { available: false } } } });
  });
  await page.goto('/');
  await page.getByTestId('nav-models').click();
  const row = page.locator(`[data-model-id="${id}"]`);
  await row.getByRole('button', { name: '暂停' }).click();
  await expect.poll(() => cancelled).toBe(true);
  await expect(row.getByTestId('download-paused-notice')).toHaveText('已暂停');
  await expect(row.getByRole('progressbar')).toHaveCount(0, { timeout: 8000 });
  await expect(row.getByText('下载未完成')).toHaveCount(0);
});

test('VOS 下载失败提示可关闭并记住，新的失败任务仍会提示', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await prepareVos(page);
  const state = emptyState();
  const id = 'qwen3-tts-customvoice-q8';
  let taskId = 'task-failed-1';
  let dismissCalled = false;
  await page.route('**/api/v1/models', route => route.fulfill({ json: [
    { key: `audiocpp-${id}`, kind: 'tts', name: 'Qwen3-TTS 1.7B CustomVoice Q8', status: 'ready', loaded: false },
  ] }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [{
    key: `audiocpp-${id}`, status: 'ready',
    task: { id: taskId, phase: 'failed', progress: 0, error: 'Download failed (DOWNLOAD_FAILED)' },
  }] }));
  await page.route(`**/api/v1/models/audiocpp-${id}/dismiss`, route => {
    dismissCalled = true;
    return route.fulfill({ json: { status: 'dismissed', tasks: [taskId] } });
  });
  await page.route('**/studio-api/call', route => route.fulfill({ json: { result: { state, catalog, catalogRevision: 'dismiss-catalog', assistant: { available: false } } } }));
  await page.goto('/');
  await page.getByTestId('nav-models').click();
  const row = page.locator(`[data-model-id="${id}"]`);
  await expect(row.getByText('更新未完成')).toBeVisible();
  await expect(row.getByRole('progressbar')).toHaveCount(0);
  await row.getByRole('button', { name: '关闭提示' }).click();
  await expect.poll(() => dismissCalled).toBe(true);
  await expect(row.getByText('更新未完成')).toHaveCount(0);
  await page.reload();
  await page.getByTestId('nav-models').click();
  const reloaded = page.locator(`[data-model-id="${id}"]`);
  await expect(reloaded).toBeVisible();
  await expect(reloaded.getByText('更新未完成')).toHaveCount(0);
  taskId = 'task-failed-2';
  await expect(reloaded.getByText('更新未完成')).toBeVisible({ timeout: 8000 });
});
