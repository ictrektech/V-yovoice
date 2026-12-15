import { test, expect } from '@playwright/test';
import { resolve } from 'node:path';
import { emptyState } from '../src/shared/workbench';

for (const weightMode of ['copy', 'shared'] as const) test(`VOS 语音识别页在所选节点部署、登记模型并核对转写回执（${weightMode}）`, async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true' || !process.env.VVOICE_SERVICE_DIST, '需要 VOS 构建');
  const targets = [
    { kind: 'ssh', id: 'gpu-a', profile: 'dgx-spark', node_name: 'Spark A' },
    { kind: 'ssh', id: 'gpu-b', profile: 'dgx-spark', node_name: 'Spark B' },
  ];
  const selected = {
    deployment_id: 'second-deployment', executor_id: 'second-executor', node_id: 'worker-b',
    model_id: 'sensevoice-int8', profile: 'dgx-spark', node_name: 'Spark B',
  };
  let deployed = false;
  let prepared = false;
  let calls = 0;
  let localReady = false;
  let inventoryState: 'empty' | 'blocked' | 'ready' = 'empty';
  await page.addInitScript(() => {
    localStorage.setItem('v-voice-creator-locale', 'zh-CN');
    window.vos_platform = { getState: async () => ({ locale: 'zh-CN' }), api: { v1000: { oauth2: {
      authorize: async input => ({ code: 'fixture-code', state: input.state }),
      token: async () => ({ access_token: 'fixture-token', expires_in: 3600 }),
    } } } };
  });
  await page.route('**/studio-api/call', route => route.fulfill({ json: { result: { state: emptyState(), catalog: [], engine: { version: 'v0.9.1', minimum: 'v0.9.1' }, desktop: false } } }));
  await page.route('**/service/**', route => {
    const path = new URL(route.request().url()).pathname.split('/service/')[1];
    if (path === 'runtime-config.js') return route.fulfill({ contentType: 'text/javascript', body: '' });
    return route.fulfill({ path: resolve(process.env.VVOICE_SERVICE_DIST!, path || 'index.html') });
  });
  await page.route('**/api/v1/models', route => route.fulfill({ json: [
    { key: 'sensevoice-int8', name: 'SenseVoice INT8', kind: 'asr', status: 'ready', languages: [] },
  ] }));
  await page.route('**/api/v1/hotwords', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/models/sensevoice-int8/input-limits', route => route.fulfill({ json: {
    limits: null, max_upload_bytes: 2_000_000,
  } }));
  await page.route('**/v1/audio/transcriptions', route => {
    expect(route.request().postData()).toContain('sensevoice-int8');
    return route.fulfill({ json: { text: '主节点转写结果' } });
  });
  await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true } }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/compute/deployments', route => {
    expect(route.request().headers().authorization).toBe('Bearer fixture-token');
    if (route.request().method() === 'POST') {
      expect(route.request().postDataJSON()).toMatchObject({ kind: 'ssh', node_id: 'gpu-b', cpu_millicores: 1000 });
      expect(route.request().postDataJSON()).not.toHaveProperty('memory_mib');
      deployed = true;
      return route.fulfill({ json: { id: selected.deployment_id } });
    }
    const nodes = inventoryState === 'blocked' ? [
      { id: 'bad-auth', kind: 'ssh', profile: 'dgx-spark', name: 'SSH Node', status: 'offline', connection_error: 'NODE_SSH_AUTH_REJECTED' },
      { id: 'no-image', kind: 'ssh', profile: 'arm-cpu', name: 'CPU Node', status: 'online', connection_error: null },
    ] : [];
    return route.fulfill({ json: {
      nodes, targets: inventoryState === 'ready' ? targets : [],
      models: [{ model_id: selected.model_id, name: 'SenseVoice INT8', kind: 'asr', ready: localReady, status: localReady ? 'ready' : 'verifying' }],
      images: { 'dgx-spark': 'registry.example/voice:thor' },
      deployments: deployed ? [{ id: selected.deployment_id, target_id: 'gpu-b', target_kind: 'ssh',
        profile: 'dgx-spark', node_name: 'Spark B', image: 'registry.example/voice:thor', state: 'running', shared_weights_enabled: true,
        registered_models: prepared ? [selected.model_id] : [], preparations: [] }] : [],
    } });
  });
  await page.route('**/api/v1/compute/deployments/second-deployment/models', route => {
    expect(route.request().method()).toBe('POST');
    expect(route.request().postDataJSON()).toEqual({ model_id: 'sensevoice-int8', weight_mode: weightMode });
    prepared = true;
    return route.fulfill({ json: selected });
  });
  await page.route('**/api/v1/voice/compute/placements', route => route.fulfill({ json: { can_force_admission: true, items: [
    { ...selected, deployment_id: 'first-deployment', executor_id: 'first-executor', node_id: 'worker-a', node_name: 'Spark A' },
    ...(prepared ? [selected] : []),
  ] } }));
  await page.route('**/api/v1/voice/compute/transcriptions', route => {
    expect(route.request().headers().authorization).toBe('Bearer fixture-token');
    const body = route.request().postDataBuffer()?.toString() ?? '';
    expect(body).toContain('name="deployment_id"\r\n\r\nsecond-deployment');
    expect(body).toContain('name="executor_id"\r\n\r\nsecond-executor');
    if (calls === 0) expect(body).not.toContain('name="force_admission"');
    else expect(body).toContain('name="force_admission"\r\n\r\ntrue');
    return route.fulfill({ json: { ...selected, node_id: ++calls === 1 ? 'worker-a' : 'worker-b',
      task_id: 'qa-task', transcription: { text: '这是一条测试转写' } } });
  });

  await page.goto('/');
  await page.getByTestId('nav-models').click();
  await page.getByRole('tab', { name: '节点部署管理', exact: true }).click();
  const panel = page.getByTestId('remote-voice-panel');
  await expect(panel.getByText(/尚未登记远端算力节点/)).toBeVisible();
  inventoryState = 'blocked';
  await panel.getByRole('button', { name: '刷新' }).click();
  await expect(panel.getByText(/SSH Node.*SSH 鉴权失败/)).toBeVisible();
  await expect(panel.getByText(/CPU Node.*没有此 Profile 的后端镜像/)).toBeVisible();
  inventoryState = 'ready';
  await panel.getByRole('button', { name: '刷新' }).click();
  const target = panel.getByRole('combobox', { name: '目标节点' });
  await target.click();
  await page.getByRole('option', { name: 'Spark B', exact: true }).click();
  const deploy = panel.getByRole('button', { name: '部署后端' });
  const advanced = panel.getByRole('button', { name: '高级选项' });
  const cpu = panel.getByRole('spinbutton', { name: /CPU 上限/ });
  await expect(deploy).toBeEnabled();
  await expect(cpu).toBeHidden();
  await advanced.click();
  await cpu.fill('50');
  await cpu.press('Tab');
  await expect(deploy).toBeDisabled();
  await cpu.fill('1000');
  await cpu.press('Tab');
  await advanced.click();
  await deploy.click();
  const node = panel.getByRole('group', { name: 'Spark B' });
  const prepare = node.getByRole('button', { name: '准备并登记模型' });
  await expect(prepare).toBeVisible();
  await node.getByRole('combobox', { name: '模型文件来源' }).click();
  await page.getByRole('option', { name: weightMode === 'copy' ? '传输到节点' : 'Model Hub 只读挂载' }).click();
  if (weightMode === 'copy') {
    await expect(prepare).toBeHidden();
    localReady = true;
    await panel.getByRole('button', { name: '刷新' }).click();
  }
  await prepare.click();
  await expect(node.getByText(/已在此节点登记/)).toBeVisible();
  await page.getByTestId('nav-transcribe').click();

  // 转写已迁移到工作台，上传即开始，成功后进入字幕编辑页。
  const records = new Map<string, {text: string; captions: unknown[]}>();
  await page.route('**/studio-api/call', async route => {
    const { method, data } = route.request().postDataJSON();
    if (method === 'transcript.create') {
      const id = String(records.size + 1);
      records.set(id, data);
      return route.fulfill({ json: { result: { id, name: data.name, excerpt: data.text, fileName: id + '.json', createdAt: new Date().toISOString() } } });
    }
    if (method === 'transcript.read') return route.fulfill({ json: { result: { ...records.get(data.id), words: [] } } });
    return route.fallback();
  });
  await page.route('**/studio-api/transcript-media?**', route => route.fulfill({ status: 422 }));
  const nodes = page.getByTestId('transcribe-node-controls').getByRole('combobox').first();
  await expect(nodes).toContainText('主节点（本机）');
  const upload = () => page.getByTestId('transcribe-page').locator('input[type=file]').first().setInputFiles({
    name: 'qa.wav', mimeType: 'audio/wav', buffer: Buffer.from('RIFF0000WAVEfmt '),
  });
  await upload();
  await expect(page.getByText('主节点转写结果')).toBeVisible();
  await page.getByRole('button', { name: '返回转写列表' }).click();
  await nodes.click();
  await page.getByRole('option', { name: /Spark B/ }).click();
  await upload();
  await expect(page.getByText('执行回执与所选节点或执行器不一致。')).toBeVisible();
  expect(records.size).toBe(1);
  await page.getByRole('checkbox', { name: '本次直接放行' }).check();
  await upload();
  await expect(page.getByText('这是一条测试转写')).toBeVisible();
  await page.getByRole('button', { name: '返回转写列表' }).click();
  await expect(page.getByTestId('transcribe-actual-node')).toContainText('worker-b');
});

test('工作台的计算请求共用节点选择，取消和项目保存不携带节点', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const target = { deployment_id: '00000000000000000000000000000001', node_id: 'spark-worker' };
  const calls: Record<string, unknown>[] = [];
  await page.addInitScript(() => {
    localStorage.setItem('v-voice-creator-locale', 'zh-CN');
    window.vos_platform = { getState: async () => ({ locale: 'zh-CN' }), api: { v1000: { oauth2: {
      authorize: async input => ({ code: 'fixture-code', state: input.state }),
      token: async () => ({ access_token: 'fixture-token', expires_in: 3600 }),
    } } } };
  });
  await page.route('**/api/v1/compute/placements?task_type=voice.workbench', route => route.fulfill({ json: {
    items: [{ ...target, node_name: 'Spark A', profile: 'dgx-spark', model_id: 'audiocpp-yue2-3b-q4' }],
  } }));
  await page.route('**/studio-api/call', route => {
    const body = route.request().postDataJSON();
    if (body.method === 'state.get') return route.fulfill({ json: {
      result: { state: emptyState(), catalog: [], engine: { version: 'v0.9.1', minimum: 'v0.9.1' }, desktop: false },
    } });
    calls.push(body);
    return route.fulfill({ json: { result: true } });
  });
  await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true } }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [] }));
  await page.goto('/');
  const node = page.getByRole('combobox', { name: '工作台执行节点' });
  await node.click();
  await page.getByRole('option', { name: 'Spark A · dgx-spark' }).click();
  const methods = ['generation.start', 'generation.cue', 'character.preview', 'generation.alignLyrics',
    'melody.plan', 'melody.cover', 'melody.listen', 'operation.cancel', 'draft.save'];
  await page.evaluate(async names => {
    const { vosCall } = await import(/* @vite-ignore */ '/src/shared/lib/vos.ts' as string);
    for (const method of names) await vosCall(method, {});
  }, methods);
  for (const [index, method] of methods.entries()) {
    const request = calls.find(row => row.method === method);
    expect(request?.method).toBe(method);
    expect(request?.executionNode).toEqual(index < 7 ? target : undefined);
  }
  await node.click();
  await page.getByRole('option', { name: '主节点（本机）' }).click();
  await page.evaluate(async () => {
    const { vosCall } = await import(/* @vite-ignore */ '/src/shared/lib/vos.ts' as string);
    await vosCall('generation.start', {});
  });
  expect(calls.filter(row => row.method === 'generation.start').at(-1)?.executionNode).toBeUndefined();
});
