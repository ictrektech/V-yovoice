import { test, expect } from '@playwright/test';
import { emptyState, type Transcript } from '../src/shared/workbench';

test('VOS 侧栏恢复上游顺序，移除重复标题栏，语音转写改用原生页面并支持远端节点与刷新恢复', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const transcripts: Transcript[] = [];
  const contents = new Map<string, { text: string; words: unknown[]; captions: { start: number; end: number; text: string }[] }>();
  const placement = {
    deployment_id: 'dep-b',
    executor_id: 'exec-b',
    node_id: 'worker-b',
    node_name: 'Spark B',
    model_id: 'sensevoice-int8',
    profile: 'dgx-spark',
  };

  await page.addInitScript(() => {
    localStorage.setItem('v-voice-creator-locale', 'zh-CN');
    window.vos_platform = {
      getState: async () => ({ locale: 'zh-CN' }),
      api: {
        v1000: {
          oauth2: {
            authorize: async input => ({ code: 'fixture-code', state: input.state }),
            token: async () => ({ access_token: 'fixture-token', expires_in: 3600 }),
          },
        },
      },
    };
  });

  await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true } }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/dialogue/status', route => route.fulfill({ json: { supported: false } }));
  await page.route('**/api/v1/compute/placements**', route => route.fulfill({ json: { items: [] } }));
  await page.route('**/api/v1/models', route => route.fulfill({
    json: [{ key: 'sensevoice-int8', name: 'SenseVoice INT8', kind: 'asr', status: 'ready' }],
  }));
  await page.route('**/api/v1/voice/compute/placements', route => route.fulfill({
    json: { can_force_admission: false, items: [placement] },
  }));
  await page.route('**/api/v1/voice/compute/transcriptions', route => {
    const body = route.request().postDataBuffer()?.toString() ?? '';
    expect(body).toContain('name="deployment_id"\r\n\r\ndep-b');
    expect(body).toContain('name="executor_id"\r\n\r\nexec-b');
    return route.fulfill({
      json: {
        ...placement,
        task_id: 'task-1',
        transcription: {
          text: '远端原生转写成功',
          language: 'zh',
          duration: 3.2,
          segments: [{ start: 0, end: 3.2, text: '远端原生转写成功' }],
        },
      },
    });
  });
  await page.route('**/studio-api/call', route => {
    const request = route.request().postDataJSON() as { method: string; data?: Record<string, unknown> };
    if (request.method === 'transcript.create') {
      const id = `tr-${transcripts.length + 1}`;
      const record: Transcript = {
        id,
        name: String(request.data?.name ?? 'sample'),
        language: String(request.data?.language ?? ''),
        duration: Number(request.data?.duration ?? 0),
        fileName: `${id}.json`,
        excerpt: String(request.data?.text ?? ''),
        createdAt: new Date().toISOString(),
      };
      transcripts.unshift(record);
      contents.set(id, {
        text: String(request.data?.text ?? ''),
        words: [],
        captions: (request.data?.captions as { start: number; end: number; text: string }[]) ?? [],
      });
      return route.fulfill({ json: { result: record } });
    }
    if (request.method === 'transcript.read') {
      const id = String(request.data?.id ?? '');
      return route.fulfill({ json: { result: contents.get(id) ?? { text: '', words: [], captions: [] } } });
    }
    if (request.method === 'transcript.save') {
      return route.fulfill({ json: { result: true } });
    }
    return route.fulfill({
      json: {
        result: {
          state: { ...emptyState(), transcripts },
          catalog: [],
          engine: { version: 'v0.10.0', minimum: 'v0.10.0' },
          desktop: false,
        },
      },
    });
  });

  await page.route('**/studio-api/import-scope', route => route.fulfill({ json: { scope: 'alice' } }));
  await page.route('**/studio-api/transcript-media?**', route => {
    transcripts[0].audioFile = 'meeting.wav';
    return route.fulfill({ json: transcripts[0] });
  });
  await page.route('**/studio-api/media/outputs/meeting.wav', route => route.fulfill({ body: 'RIFF', contentType: 'audio/wav' }));
  await page.route('**/knowledge-bases?voice_targets=1', route => route.fulfill({ json: { voice_targets: [{ id: 'kb1', name: '研发会议' }] } }));
  let attempts = 0;
  const receipt = { id: 'doc1', version: 'v1', status: 'completed', ready: true, action: 'existing' };
  await page.route('**/knowledge-bases/kb1/knowledge/voice/*', route => route.fulfill({ json: receipt }));
  await page.route('**/knowledge-bases/kb1/knowledge/voice', route => {
    const body = route.request().postDataBuffer()?.toString() ?? '';
    if (attempts++ === 0) {
      expect(body).toContain('远端原生转写成功');
      expect(body).toContain('sample.wav');
      return route.fulfill({ json: { ...receipt, status: 'failed', ready: false } });
    }
    if (attempts > 2) {
      if (attempts === 3) return route.fulfill({ json: receipt });
      if (attempts === 4) return route.fulfill({ json: { ...receipt, status: 'failed', ready: false } });
      expect(body).toContain('tr-1');
    }
    expect(body).toContain('name="retry"');
    expect(body).not.toContain('name="file"');
    return route.fulfill({ json: receipt });
  });
  await page.goto('/');

  // 无多余浏览器预览标题栏，主侧栏只保留上游入口 + VOS 分组（模型与节点、API 文档）。
  await expect(page.locator('.browser-titlebar')).toHaveCount(0);
  await expect(page.getByTestId('nav-asr')).toHaveCount(0);
  await expect(page.getByTestId('nav-tts')).toHaveCount(0);
  await expect(page.getByTestId('nav-service-tools')).toHaveCount(0);
  await expect(page.getByTestId('nav-dialogue')).toHaveCount(0);
  await expect(page.getByTestId('nav-transcribe')).toBeVisible();
  await expect(page.getByTestId('nav-models')).toBeVisible();
  await expect(page.getByTestId('nav-api-docs')).toBeVisible();

  // 打开原生语音转写页，确认无旧 frontend/ iframe。
  await page.getByTestId('nav-transcribe').click();
  await expect(page.getByTestId('transcribe-page')).toBeVisible();
  await expect(page.locator('iframe')).toHaveCount(0);

  // 选择远端执行节点并刷新页面，确认节点选择恢复。
  const nodeCombo = page.getByTestId('transcribe-node-controls').getByRole('combobox').first();
  await nodeCombo.click();
  await page.getByRole('option', { name: /Spark B/ }).click();
  await page.reload();
  await expect(page.getByTestId('transcribe-page')).toBeVisible();
  await expect(page.getByTestId('transcribe-node-controls').getByRole('combobox').first()).toContainText('Spark B');

  // 上传音频并验证进入原生字幕编辑视图。
  await page.getByTestId('transcribe-page').locator('input[type="file"]').setInputFiles({
    name: 'sample.wav',
    mimeType: 'audio/wav',
    buffer: Buffer.from('RIFF0000WAVEfmt '),
  });
  await expect(page.getByText('远端原生转写成功')).toBeVisible();
  await page.getByRole('button', { name: '导入知识库', exact: true }).click();
  await page.getByRole('button', { name: '确认导入' }).click();
  await expect(page.getByRole('dialog')).toContainText('索引失败');
  await page.getByRole('button', { name: '仅重试失败项' }).click();
  await expect(page.getByRole('dialog')).toContainText('已可问答');
  expect(attempts).toBe(2);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);

  // 批量导入的失败项重试不得重发成功的第一条。
  await page.getByRole('button', { name: '返回转写列表' }).click();
  await page.getByTestId('transcribe-page').locator('input[type="file"]').setInputFiles({
    name: 'second.wav', mimeType: 'audio/wav', buffer: Buffer.from('RIFF0000WAVEfmt '),
  });
  await expect(page.getByRole('button', { name: '导入到 研发会议' })).toBeVisible();
  await page.getByRole('button', { name: '返回转写列表' }).click();
  const select = page.getByRole('button', { name: '选择', exact: true });
  await expect(select).toHaveCount(2);
  await select.first().click();
  await select.first().click();
  await page.getByRole('button', { name: '批量导入知识库' }).click();
  await page.getByRole('button', { name: '确认导入' }).click();
  await expect(page.getByRole('dialog')).toContainText('索引失败');
  await page.getByRole('button', { name: '仅重试失败项' }).click();
  await expect(page.getByRole('dialog').getByText('已可问答')).toHaveCount(1);
  await expect(page.getByRole('dialog')).toContainText('未重复创建文档');
  expect(attempts).toBe(5);
  await page.keyboard.press('Escape');

  // 检查模型与节点、服务工具入口以及不同宽度下无横向溢出。
  await page.getByTestId('nav-models').click();
  await expect(page.getByTestId('model-management')).toBeVisible();
  await expect(page.getByRole('tab', { name: '节点部署管理' })).toBeVisible();
  await expect(page.getByTestId('prepare-models')).toBeVisible();

  await page.getByTestId('nav-api-docs').click();
  await expect(page.getByTestId('api-documentation')).toBeVisible();
  await expect(page.getByTestId('prepare-models')).toHaveCount(0);

  for (const width of [1440, 1024, 768]) {
    await page.setViewportSize({ width, height: 860 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
    expect(overflow).toBeFalsy();
  }
});
