import { test, expect, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { emptyState, type State, type Transcript, type TranscriptCaption, type TranscriptContent, type TranscriptTurn } from '../src/shared/workbench';

// VOS 专项：按真实 VOS 入口（/app/com.ictrek.v-voice/ 前缀、VITE_VOS=true、OAuth 桥接）验证说话人校对全流程。
// 运行：VITE_VOS=true PLAYWRIGHT_TEST_PORT=4188 pnpm --dir web exec playwright test browser-tests/vos-speakers.spec.ts

const vosEntry = '/app/com.ictrek.v-voice/';
const mossModel = 'audiocpp-moss-transcribe-diarize-q8';
const mossReady = { key: mossModel, name: 'MOSS-Transcribe-Diarize Q8', kind: 'asr', status: 'ready', family: 'moss_transcribe_diarize' };
const senseVoiceReady = { key: 'sensevoice-int8', name: 'SenseVoice INT8', kind: 'asr', status: 'ready' };

interface SeedRecord {
  name: string;
  duration: number;
  captions: TranscriptCaption[];
  turns?: TranscriptTurn[];
  speakerNames?: string[];
  legacyNoSpeakers?: boolean;
}

interface MockHandle {
  saves: Array<{ id: string; captions: TranscriptCaption[]; speakerNames?: string[] }>;
  creates: Array<Record<string, unknown>>;
  preferenceSaves: Array<Record<string, unknown>>;
  rpcMethods: string[];
  failedSaveAttempts: number;
  failSaves: boolean;
  offline: boolean;
  state: State;
  records: Map<string, { transcript: Transcript; content: TranscriptContent }>;
}

async function mockVosBackend(page: Page, options: { seeds?: SeedRecord[]; models?: unknown[]; inputLimitSeconds?: number; transcribeMaxMinutes?: number; catalog?: unknown[] } = {}): Promise<MockHandle> {
  const state = emptyState();
  if (options.transcribeMaxMinutes !== undefined) state.preferences.transcribe = { maxMinutes: options.transcribeMaxMinutes };
  const handle: MockHandle = {
    saves: [], creates: [], preferenceSaves: [], rpcMethods: [],
    failedSaveAttempts: 0, failSaves: false, offline: false,
    state,
    records: new Map(),
  };

  let seq = 0;
  for (const seed of options.seeds ?? []) {
    const id = `seed-${++seq}`;
    const record: Transcript = {
      id, name: seed.name, duration: seed.duration, fileName: `${id}.json`,
      excerpt: seed.captions[0]?.text ?? '', createdAt: '2026-12-28T08:00:00Z',
    };
    const content: TranscriptContent = {
      text: seed.captions.map(c => c.text).join('\n'),
      words: [],
      captions: seed.captions.map(c => ({ ...c })),
      ...(!seed.legacyNoSpeakers && seed.turns ? { speakers: seed.turns.map(t => ({ ...t })) } : {}),
      ...(seed.speakerNames ? { speakerNames: [...seed.speakerNames] } : {}),
    };
    handle.records.set(id, { transcript: record, content });
    state.transcripts = [record, ...(state.transcripts ?? [])];
  }

  await page.addInitScript(() => {
    localStorage.setItem('v-voice-creator-locale', 'zh-CN');
    if (!localStorage.getItem('yovoice-active-page')) localStorage.setItem('yovoice-active-page', 'transcribe');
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

  await page.route('**/*', route => {
    if (handle.offline) return route.abort('internetdisconnected');
    return route.continue();
  });

  await page.route('**/v1/**', route => route.fulfill({ status: 404, json: { detail: 'Not found' } }));
  await page.route('**/v1000/**', route => route.fulfill({ json: { code: 10007 } }));
  await page.route('**/knowledge-bases**', route => route.fulfill({ json: { voice_targets: [] } }));
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [] }));
  await page.route('**/api/v1/scheduler/binding', route => route.fulfill({ json: { configured: true } }));
  await page.route('**/api/v1/dialogue/status', route => route.fulfill({ json: { supported: false } }));
  await page.route('**/api/v1/dialogue/settings', route => route.fulfill({ json: { idle_unload_seconds: 120 } }));
  await page.route('**/api/v1/compute/placements**', route => route.fulfill({ json: { items: [] } }));
  await page.route('**/api/v1/voice/compute/placements', route => route.fulfill({ json: { can_force_admission: false, items: [] } }));
  await page.route('**/api/v1/models', route => route.fulfill({ json: options.models ?? [senseVoiceReady] }));
  await page.route('**/api/v1/models/*/input-limits', route => route.fulfill({
    json: {
      limits: { duration_seconds: options.inputLimitSeconds ?? 600, input_bytes: 200000000, sample_rate: 16000 },
      max_upload_bytes: 200 * 1024 * 1024,
      full_transcription: { enabled: true },
    },
  }));
  await page.route('**/studio-api/import-scope', route => route.fulfill({ json: { scope: 'alice' } }));
  await page.route('**/studio-api/media/**', route => route.fulfill({ status: 404, body: 'not found' }));
  await page.route('**/studio-api/transcript-media**', route => {
    const id = new URL(route.request().url()).searchParams.get('id') ?? '';
    const entry = handle.records.get(id);
    if (entry) {
      entry.transcript = { ...entry.transcript, audioFile: `${id}.wav` };
      handle.state.transcripts = (handle.state.transcripts ?? []).map(t => t.id === id ? entry!.transcript : t);
    }
    return route.fulfill({ json: entry?.transcript ?? {} });
  });
  await page.route('**/studio-api/call', route => {
    const body = route.request().postDataJSON() as { method: string; data?: Record<string, unknown> };
    handle.rpcMethods.push(body.method);
    const data = body.data ?? {};
    if (body.method === 'state.get') {
      return route.fulfill({
        json: { result: { state: handle.state, catalog: options.catalog ?? [], engine: { version: 'v0.10.0', minimum: 'v0.10.0' }, desktop: false } },
      });
    }
    if (body.method === 'transcript.read') {
      const entry = handle.records.get(String(data.id));
      return route.fulfill({ json: { result: entry ? entry.content : { text: '', words: [], captions: [] } } });
    }
    if (body.method === 'transcript.save') {
      if (handle.failSaves) {
        handle.failedSaveAttempts++;
        return route.fulfill({ status: 503, body: 'Service Unavailable' });
      }
      const entry = handle.records.get(String(data.id));
      if (!entry) return route.fulfill({ json: { error: { code: '@yovoice.error.transcriptMissing' } } });
      const captions = (data.captions as TranscriptCaption[]) ?? [];
      entry.content = {
        ...entry.content,
        captions: captions.map(c => ({ ...c })),
        ...(data.speakerNames !== undefined ? { speakerNames: [...(data.speakerNames as string[])] } : {}),
      };
      handle.saves.push({ id: String(data.id), captions, speakerNames: data.speakerNames as string[] | undefined });
      return route.fulfill({ json: { result: true } });
    }
    if (body.method === 'transcript.create') {
      handle.creates.push(data);
      const id = `tr-${handle.creates.length}`;
      const captions = ((data.captions as TranscriptCaption[]) ?? []).map(c => ({ ...c }));
      const record: Transcript = {
        id,
        name: String(data.name ?? '录音'),
        duration: Number(data.duration ?? 0),
        fileName: `${id}.json`,
        language: String(data.language ?? ''),
        excerpt: String(data.text ?? ''),
        createdAt: new Date().toISOString(),
      };
      const turns: TranscriptTurn[] = captions.filter(c => c.speaker).map(c => ({ speaker: c.speaker!, start: c.start, end: c.end }));
      handle.records.set(id, {
        transcript: record,
        content: { text: String(data.text ?? ''), words: [], captions, ...(turns.length ? { speakers: turns } : {}) },
      });
      handle.state.transcripts = [record, ...(handle.state.transcripts ?? [])];
      return route.fulfill({ json: { result: record } });
    }
    if (body.method === 'preferences.save') {
      handle.preferenceSaves.push(data);
      if (data.uiLocale) handle.state.preferences.uiLocale = data.uiLocale as State['preferences']['uiLocale'];
      if (data.transcribe) handle.state.preferences.transcribe = data.transcribe as State['preferences']['transcribe'];
      return route.fulfill({ json: { result: true } });
    }
    return route.fulfill({ json: { result: true } });
  });
  return handle;
}

async function openTranscribeList(page: Page) {
  await page.goto(`${vosEntry}?v=0.0.55`);
  await expect(page.getByTestId('nav-transcribe')).toBeVisible();
  await page.getByTestId('nav-transcribe').click();
  await expect(page.getByTestId('transcribe-page')).toBeVisible();
}

async function openRecord(page: Page, name: string, expectRows = true) {
  await openTranscribeList(page);
  await page.getByTestId('transcribe-page').getByRole('button', { name, exact: true }).click();
  const editor = page.getByTestId('transcript-editor');
  await expect(editor.getByRole('heading', { name, exact: true })).toBeVisible();
  if (expectRows) await expect(editor.locator('.transcribe-line').first()).toBeVisible();
  else await expect(editor.locator('.transcribe-line')).toHaveCount(0);
  return editor;
}

const speakerLabels = (editor: ReturnType<Page['getByTestId']>) => editor.getByTestId('transcribe-speaker').allTextContents();
const lineBox = (editor: ReturnType<Page['getByTestId']>, n: number) => editor.getByRole('textbox', { name: `第 ${n} 行字幕`, exact: true });
// Windows 系统剪贴板会把 \n 写成 \r\n，读取后统一归一化。
const readCopiedText = async (page: Page) => (await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, '\n');

async function exportFile(page: Page, editor: ReturnType<Page['getByTestId']>, label: '导出 SRT' | '导出 WebVTT', testInfo: { outputPath: (name: string) => string }) {
  const pending = page.waitForEvent('download');
  await editor.getByRole('button', { name: '导出字幕', exact: true }).click();
  await page.getByRole('menuitem', { name: label, exact: true }).click();
  const file = await pending;
  const target = testInfo.outputPath(file.suggestedFilename());
  await file.saveAs(target);
  return { filename: file.suggestedFilename(), text: await readFile(target, 'utf8') };
}

const speakerRowInDialog = (dialog: ReturnType<Page['getByRole']>, name: string) =>
  dialog.locator('strong').filter({ hasText: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`) }).locator('..');

test('VOS 入口加载与 MOSS 本地分段跨段编号：互不冲突的编号、时间偏移、静音间隔与手动合并提示', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const handle = await mockVosBackend(page, {
    models: [senseVoiceReady, mossReady],
    inputLimitSeconds: 60,
    transcribeMaxMinutes: 3,
  });

  const rate = 16000, totalSeconds = 130;
  const wav = Buffer.alloc(44 + totalSeconds * rate * 2);
  wav.write('RIFF', 0); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVE', 8);
  wav.write('fmt ', 12); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(rate, 24); wav.writeUInt32LE(rate * 2, 28); wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34);
  wav.write('data', 36); wav.writeUInt32LE(totalSeconds * rate * 2, 40);

  const chunkDataBytes: number[] = [];
  await page.route('**/app/com.ictrek.v-voice/v1/audio/transcriptions', route => {
    const request = route.request();
    expect(request.method()).toBe('POST');
    expect(request.headers()['authorization']).toBe('Bearer fixture-token');
    const body = request.postDataBuffer()!;
    const riff = body.indexOf(Buffer.from('RIFF'));
    expect(riff).toBeGreaterThan(0);
    chunkDataBytes.push(body.readUInt32LE(riff + 40));
    const index = chunkDataBytes.length - 1;
    return route.fulfill({
      json: {
        text: `第${index + 1}段`, language: 'zh', duration: index < 2 ? 60 : 10,
        segments: [
          { start: 1, end: 4, text: `第${index + 1}段甲`, speaker: 'S01' },
          { start: 6, end: 9, text: `第${index + 1}段乙`, speaker: 'S02' },
        ],
        words: [],
      },
    });
  });

  await openTranscribeList(page);
  const nodeControls = page.getByTestId('transcribe-node-controls');
  await expect(nodeControls).toBeVisible();
  await nodeControls.getByRole('combobox', { name: '识别模型' }).click();
  await page.getByRole('option', { name: /MOSS-Transcribe-Diarize/ }).click();
  await expect(nodeControls.getByRole('combobox', { name: '识别模型' })).toContainText('MOSS-Transcribe-Diarize');

  await page.getByTestId('transcribe-page').locator('input[type="file"]').setInputFiles({
    name: 'long-meeting.wav', mimeType: 'audio/wav', buffer: wav,
  });

  const editor = page.getByTestId('transcript-editor');
  await expect(editor.getByRole('heading', { name: 'long-meeting', exact: true })).toBeVisible({ timeout: 30000 });
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S02', 'S03', 'S04', 'S05', 'S06']);
  expect(chunkDataBytes).toEqual([60 * 16000 * 2, 60 * 16000 * 2, 10 * 16000 * 2]);

  expect(handle.creates).toHaveLength(1);
  const created = handle.creates[0];
  const captions = created.captions as TranscriptCaption[];
  expect(captions.map(c => [c.start, c.end, c.speaker])).toEqual([
    [1, 4, 'S01'], [6, 9, 'S02'],
    [61, 64, 'S03'], [66, 69, 'S04'],
    [121, 124, 'S05'], [126, 129, 'S06'],
  ]);

  await expect(editor.getByTestId('transcribe-speaker-parts-hint')).toContainText('手动合并');
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('长录音可能分段识别');
  await expect(dialog.locator('strong')).toHaveText(['S01', 'S02', 'S03', 'S04', 'S05', 'S06']);
  await dialog.getByRole('button', { name: '完成', exact: true }).click();

  await page.reload();
  await expect(page.getByTestId('transcribe-node-controls').getByRole('combobox', { name: '识别模型' })).toContainText('MOSS-Transcribe-Diarize');
});

test('VOS MOSS 超时长上限拒绝且不误建记录；容器无法本地解码时走 /full 并处理结构化错误与偏移编号', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const handle = await mockVosBackend(page, {
    models: [mossReady],
    inputLimitSeconds: 30,
    transcribeMaxMinutes: 2,
  });

  let mode: 'tooLong' | 'ok' | 'partialError' = 'tooLong';
  await page.route('**/app/com.ictrek.v-voice/v1/audio/transcriptions/full', route => {
    if (mode === 'partialError') {
      return route.fulfill({
        status: 502,
        headers: { 'X-VVoice-Transcription-Complete': 'false' },
        json: {
          detail: '第 2 段推理失败：显存不足',
          complete: false,
          error: { code: 'part_failed', message: 'part failed', status: 502, part_number: 2 },
          partial: { complete: false, text: '半截文本', parts_completed: 1, parts_total: 3 },
        },
      });
    }
    const duration = mode === 'tooLong' ? 150 : 90;
    return route.fulfill({
      json: {
        text: '第一段第二段', language: 'zh', duration, complete: true,
        segments: [
          { start: 1, end: 5, text: '第一段', speaker: 'S01' },
          { start: duration - 10, end: duration - 2, text: '第二段', speaker: 'S02' },
        ],
        words: [],
      },
    });
  });

  await openTranscribeList(page);
  await expect(page.getByTestId('transcribe-node-controls').getByRole('combobox', { name: '识别模型' })).toContainText('MOSS');
  const fileInput = page.getByTestId('transcribe-page').locator('input[type="file"]');
  await fileInput.setInputFiles({ name: 'compressed.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('not a real mp3 container') });

  await expect(page.getByTestId('transcribe-page').getByRole('alert')).toContainText('2 分钟');
  expect(handle.creates).toHaveLength(0);
  await expect(page.getByTestId('transcript-editor')).toHaveCount(0);

  mode = 'partialError';
  await fileInput.setInputFiles({ name: 'partial.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('not a real mp3 container') });
  await expect(page.getByTestId('transcribe-page').getByRole('alert')).toContainText('第 2 段推理失败：显存不足');
  await expect(page.getByTestId('transcribe-page').getByRole('alert')).not.toContainText('[object Object]');
  expect(handle.creates).toHaveLength(0);

  mode = 'ok';
  await fileInput.setInputFiles({ name: 'ok.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('not a real mp3 container') });
  const editor = page.getByTestId('transcript-editor');
  await expect(editor.getByRole('heading', { name: 'ok', exact: true })).toBeVisible({ timeout: 30000 });
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S02']);
  expect((handle.creates[0].captions as TranscriptCaption[]).map(c => [c.start, c.end, c.speaker])).toEqual([[1, 5, 'S01'], [80, 88, 'S02']]);
});

test('VOS 时长上限默认 60 分钟，VOS 设置可调到 180 分钟并持久化到 preferences.save', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const handle = await mockVosBackend(page);
  await openTranscribeList(page);

  await page.getByTestId('nav-settings').click();
  const settings = page.getByTestId('vos-settings');
  await expect(settings).toBeVisible();
  const minutes = settings.getByRole('textbox', { name: '时长上限（分钟）' });
  const inputByLabel = settings.locator('label', { hasText: '时长上限（分钟）' }).locator('..').locator('input');
  const maxMinutesInput = (await minutes.count()) ? minutes : inputByLabel;
  await expect(maxMinutesInput).toHaveValue('60');
  await maxMinutesInput.fill('180');
  await maxMinutesInput.blur();
  await expect.poll(() => handle.preferenceSaves.some(item => (item.transcribe as { maxMinutes?: number })?.maxMinutes === 180)).toBe(true);

  await page.reload();
  await expect(page.getByTestId('vos-settings')).toBeVisible();
  await expect(page.getByTestId('vos-settings').locator('label', { hasText: '时长上限（分钟）' }).locator('..').locator('input')).toHaveValue('180');
});

test('VOS 说话人管理、Unicode NFC 与大小写/空白改名冲突、合并确认、单行纠错、撤销重做与恢复原始', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  test.setTimeout(60000);
  const seeds: SeedRecord[] = [{
    name: '多人会议',
    duration: 30,
    captions: [
      { start: 0, end: 2, text: '开场白', speaker: '张三' },
      { start: 2, end: 4, text: '插话', speaker: '张三' },
      { start: 4, end: 6, text: '提问', speaker: '李四' },
      { start: 6, end: 8, text: '补充', speaker: '李四' },
      { start: 8, end: 10, text: '无归属句' },
      { start: 15, end: 17, text: '跨说话人重叠句', speaker: 'S03' },
    ],
    turns: [
      { speaker: 'S03', start: 16, end: 20 },
      { speaker: 'S02', start: 2, end: 6 },
      { speaker: 'S01', start: 0, end: 2 },
      { speaker: 'S02', start: 12, end: 16 },
      { speaker: 'S04', start: 20, end: 24 },
    ],
    speakerNames: ['张三', '李四', 'S03', 'Café', '未引用的人'],
  }];

  const handle = await mockVosBackend(page, { seeds });
  const editor = await openRecord(page, '多人会议');
  expect(await speakerLabels(editor)).toEqual(['张三', '张三', '李四', '李四', '未分配', 'S03']);

  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(speakerRowInDialog(dialog, '张三')).toContainText('2 条字幕');
  await expect(speakerRowInDialog(dialog, '未引用的人')).toContainText('0 条字幕');
  await expect(speakerRowInDialog(dialog, 'Café')).toContainText('0 条字幕');

  // 名称冲突 NFC：把「未引用的人」改名为 NFD 的 Café（e + 组合重音）-> 与现有「Café」视为重名并提示合并。
  await speakerRowInDialog(dialog, '未引用的人').getByRole('button', { name: '改名', exact: true }).click();
  await dialog.getByRole('textbox', { name: '说话人名称', exact: true }).fill('Cafe\u0301');
  await dialog.getByRole('button', { name: '合并说话人', exact: true }).click();
  await expect(dialog).toContainText('确认合并');
  await dialog.getByRole('button', { name: '确认合并', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await speakerLabels(editor)).toEqual(['张三', '张三', '李四', '李四', '未分配', 'S03']);

  // 大小写与首尾空白折叠：先把「李四」改成「  li   si  」（折叠后 Li si，不与现有名冲突）→ 保存名规范化大小写保留输入的 Li si，
  // 随后再把它改名为带首尾空白的中文名「  李四  」？这里直接验证带首尾空白的重名冲突（源为 李四 -> 改名为「  张三  」与张三重名，提示合并后取消）。
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await speakerRowInDialog(dialog, '李四').getByRole('button', { name: '改名', exact: true }).click();
  await dialog.getByRole('textbox', { name: '说话人名称', exact: true }).fill('  张三  ');
  await expect(dialog.getByText(/将「李四」合并到「张三」？共影响 2 条字幕/)).toBeVisible();
  // 用键盘 Esc / 取消回列表不改记录，随后直接关闭。
  await dialog.getByRole('button', { name: '取消', exact: true }).click();
  await dialog.getByRole('button', { name: '完成', exact: true }).click();

  // 单行纠错：第 3 行改派给张三（只改这一行）；第 4 行清除归属；第 1 行新建说话人「王五」。
  await editor.locator('[data-line="2"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '张三', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['张三', '张三', '张三', '李四', '未分配', 'S03']);

  await editor.locator('[data-line="3"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '清除本行归属', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['张三', '张三', '张三', '未分配', '未分配', 'S03']);

  await editor.locator('[data-line="0"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '添加说话人', exact: true }).click();
  await page.getByRole('dialog').getByRole('textbox', { name: '说话人名称', exact: true }).fill('王五');
  await page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', 'S03']);

  await editor.getByRole('button', { name: '撤销', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['张三', '张三', '张三', '未分配', '未分配', 'S03']);
  await editor.getByRole('button', { name: '重做', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', 'S03']);

  // 合并 S03 到李四：确认信息含来源、目标、影响 1 条；先取消，再确认。
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await speakerRowInDialog(dialog, 'S03').getByRole('button', { name: '合并说话人', exact: true }).click();
  await dialog.getByRole('combobox', { name: '合并到', exact: true }).click();
  await page.getByRole('option', { name: '李四', exact: true }).click();
  await dialog.getByRole('button', { name: '合并说话人', exact: true }).click();
  await expect(dialog).toContainText('将「S03」合并到「李四」？共影响 1 条字幕');
  await dialog.getByRole('button', { name: '取消', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', 'S03']);
  await dialog.getByRole('button', { name: '完成', exact: true }).click();

  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await speakerRowInDialog(dialog, 'S03').getByRole('button', { name: '合并说话人', exact: true }).click();
  await dialog.getByRole('combobox', { name: '合并到', exact: true }).click();
  await page.getByRole('option', { name: '李四', exact: true }).click();
  await dialog.getByRole('button', { name: '合并说话人', exact: true }).click();
  await dialog.getByRole('button', { name: '确认合并', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', '李四']);

  await editor.getByRole('button', { name: '撤销', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', 'S03']);

  // 改第 1 行正文后恢复原始说话人：按与原始发言最大重叠匹配，平局取最早，无重叠留空。
  await lineBox(editor, 1).fill('修改过的开场正文');
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await dialog.getByRole('button', { name: '恢复原始说话人', exact: true }).click();
  await dialog.getByRole('button', { name: '取消', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', 'S03']);
  await dialog.getByRole('button', { name: '恢复原始说话人', exact: true }).click();
  await dialog.getByRole('button', { name: '恢复原始说话人', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['S01', 'S02', 'S02', '未分配', '未分配', 'S02']);
  await expect(lineBox(editor, 1)).toHaveValue('修改过的开场正文');
  await expect(editor.locator('.transcribe-line')).toHaveCount(6);

  await editor.getByRole('button', { name: '撤销', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['王五', '张三', '张三', '未分配', '未分配', 'S03']);
  await editor.getByRole('button', { name: '重做', exact: true }).click();
  expect(await speakerLabels(editor)).toEqual(['S01', 'S02', 'S02', '未分配', '未分配', 'S02']);

  await expect(editor.getByText('已自动保存', { exact: true })).toBeVisible();
  expect(handle.saves.length).toBeGreaterThan(0);
  expect(handle.saves.at(-1)!.speakerNames).toBeDefined();
  await editor.getByRole('button', { name: '返回转写列表', exact: true }).click();
  await expect(page.getByTestId('transcribe-page')).toBeVisible();
  await page.getByTestId('transcribe-page').getByRole('button', { name: '多人会议', exact: true }).click();
  const reopened = page.getByTestId('transcript-editor');
  await expect.poll(() => speakerLabels(reopened)).toEqual(['S01', 'S02', 'S02', '未分配', '未分配', 'S02']);
  await expect(lineBox(reopened, 1)).toHaveValue('修改过的开场正文');
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await reopened.getByRole('button', { name: /的更多操作/ }).click();
  await page.getByRole('menuitem', { name: '复制全文', exact: true }).click();
  await expect.poll(() => readCopiedText(page)).toBe(
    'S01: 修改过的开场正文\nS02: 插话\nS02: 提问\n补充\n无归属句\nS02: 跨说话人重叠句',
  );
});

test('VOS 跨人合行确认沿用前一行、保存失败保留修改与重试、离开前提示（Q39）', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const handle = await mockVosBackend(page, {
    seeds: [{
      name: '校对保存',
      duration: 20,
      captions: [
        { start: 0, end: 2, text: '你好', speaker: '张三' },
        { start: 2, end: 4, text: '再见', speaker: '李四' },
        { start: 4, end: 6, text: '谢谢', speaker: '李四' },
      ],
      turns: [
        { speaker: '张三', start: 0, end: 2 },
        { speaker: '李四', start: 2, end: 6 },
      ],
    }],
  });
  const editor = await openRecord(page, '校对保存');

  await lineBox(editor, 2).focus();
  await lineBox(editor, 2).evaluate((el: HTMLTextAreaElement) => el.setSelectionRange(el.value.length, el.value.length));
  await page.keyboard.press('Delete');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(editor.locator('.transcribe-line')).toHaveCount(2);
  await expect(lineBox(editor, 2)).toHaveValue('再见谢谢');

  await editor.getByRole('button', { name: '撤销', exact: true }).click();
  await expect(editor.locator('.transcribe-line')).toHaveCount(3);
  await editor.locator('[data-line="0"]').getByRole('button', { name: '与下一行合并', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('沿用前一行的归属「张三」');
  await page.getByRole('dialog').getByRole('button', { name: '取消', exact: true }).click();
  await expect(editor.locator('.transcribe-line')).toHaveCount(3);

  handle.failSaves = true;
  await editor.locator('[data-line="0"]').getByRole('button', { name: '与下一行合并', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '与下一行合并', exact: true }).click();
  await expect(editor.locator('.transcribe-line')).toHaveCount(2);
  await expect(lineBox(editor, 1)).toHaveValue('你好再见');
  expect(await speakerLabels(editor)).toEqual(['张三', '李四']);

  await expect(editor.getByRole('button', { name: '保存失败，重试', exact: true })).toBeVisible();
  expect(handle.failedSaveAttempts).toBeGreaterThan(0);
  await expect(editor.getByText('已自动保存', { exact: true })).toHaveCount(0);
  await expect(lineBox(editor, 1)).toHaveValue('你好再见');

  const prevented = await page.evaluate(() => {
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  });
  expect(prevented).toBe(true);

  await editor.getByRole('button', { name: '返回转写列表', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('修改尚未保存');
  await expect(page.getByRole('dialog')).toContainText('放弃修改并离开');
  await page.getByRole('dialog').getByRole('button', { name: '取消', exact: true }).click();
  await expect(editor).toBeVisible();
  await expect(lineBox(editor, 1)).toHaveValue('你好再见');

  handle.failSaves = false;
  await editor.getByRole('button', { name: '保存失败，重试', exact: true }).click();
  await expect(editor.getByRole('button', { name: '保存失败，重试', exact: true })).toHaveCount(0);
  await expect(editor.getByText('已自动保存', { exact: true })).toBeVisible();
  expect(handle.saves.at(-1)!.captions.map(c => [c.text, c.speaker])).toEqual([['你好再见', '张三'], ['谢谢', '李四']]);

  const notPrevented = await page.evaluate(() => {
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  });
  expect(notPrevented).toBe(false);

  await editor.getByRole('button', { name: '返回转写列表', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByTestId('transcribe-page').getByRole('button', { name: '校对保存', exact: true }).click();
  await expect.poll(() => lineBox(page.getByTestId('transcript-editor'), 1).inputValue()).toBe('你好再见');
  await expect(page.getByTestId('transcript-editor').locator('.transcribe-line')).toHaveCount(2);
});

test('VOS 离线双格式导出与复制使用当前可见校对结果、未分配行不加名字，导出成功不改变保存状态', async ({ page }, testInfo) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const handle = await mockVosBackend(page, {
    seeds: [{
      name: '双语访谈',
      duration: 30,
      captions: [
        { start: 0.125, end: 2.5, text: '欢迎 <大家> & 朋友', speaker: 'S01' },
        { start: 3, end: 6.001, text: 'Hello & <world>\n\nSecond line', speaker: 'S02' },
        { start: 7, end: 9, text: '没有名字的一行' },
        { start: 10, end: 12, text: '最后一行', speaker: 'S03' },
      ],
      turns: [
        { speaker: 'S01', start: 0, end: 2.5 },
        { speaker: 'S02', start: 3, end: 6.001 },
      ],
      speakerNames: ['S01', 'S02', 'S03'],
    }],
  });
  const editor = await openRecord(page, '双语访谈');

  handle.failSaves = true;
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await speakerRowInDialog(dialog, 'S01').getByRole('button', { name: '改名', exact: true }).click();
  await dialog.getByRole('textbox', { name: '说话人名称', exact: true }).fill('张三 & <A>');
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  await expect.poll(() => speakerLabels(editor)).toEqual(['张三 & <A>', 'S02', '未分配', 'S03']);
  await expect(editor.getByRole('button', { name: '保存失败，重试', exact: true })).toBeVisible();
  expect(handle.saves).toHaveLength(0);

  handle.offline = true;
  await page.context().setOffline(true);

  const srt = await exportFile(page, editor, '导出 SRT', testInfo);
  expect(srt.filename).toBe('双语访谈.srt');
  expect(srt.text).toBe(
    '1\n00:00:00,125 --> 00:00:02,500\n张三 & <A>: 欢迎 <大家> & 朋友\n\n' +
    '2\n00:00:03,000 --> 00:00:06,001\nS02: Hello & <world>\nSecond line\n\n' +
    '3\n00:00:07,000 --> 00:00:09,000\n没有名字的一行\n\n' +
    '4\n00:00:10,000 --> 00:00:12,000\nS03: 最后一行\n',
  );

  const vtt = await exportFile(page, editor, '导出 WebVTT', testInfo);
  expect(vtt.filename).toBe('双语访谈.vtt');
  expect(vtt.text).toBe(
    'WEBVTT\n\n' +
    '00:00:00.125 --> 00:00:02.500\n<v 张三 &amp; &lt;A&gt;>欢迎 &lt;大家&gt; &amp; 朋友\n\n' +
    '00:00:03.000 --> 00:00:06.001\n<v S02>Hello &amp; &lt;world&gt;\nSecond line\n\n' +
    '00:00:07.000 --> 00:00:09.000\n没有名字的一行\n\n' +
    '00:00:10.000 --> 00:00:12.000\n<v S03>最后一行\n',
  );

  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await editor.getByRole('button', { name: /的更多操作/ }).click();
  await page.getByRole('menuitem', { name: '复制全文', exact: true }).click();
  await expect.poll(() => readCopiedText(page)).toBe(
    '张三 & <A>: 欢迎 <大家> & 朋友\nS02: Hello & <world>\nSecond line\n没有名字的一行\nS03: 最后一行',
  );

  await expect(editor.getByRole('button', { name: '保存失败，重试', exact: true })).toBeVisible();
  expect(handle.saves).toHaveLength(0);
  expect(await speakerLabels(editor)).toEqual(['张三 & <A>', 'S02', '未分配', 'S03']);
  const stillPending = await page.evaluate(() => {
    const event = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  });
  expect(stillPending).toBe(true);
  expect(handle.rpcMethods).not.toContain('captions.format');
});

test('VOS 旧记录与普通转写默认原界面可主动人工标注；无原始归属时隐藏恢复；已清空的字幕重开不重新分行', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const handle = await mockVosBackend(page, {
    seeds: [{
      name: '旧记录',
      duration: 12,
      captions: [
        { start: 0, end: 3, text: '第一句旧字幕' },
        { start: 3, end: 6, text: '第二句旧字幕' },
      ],
      legacyNoSpeakers: true,
    }],
  });
  const editor = await openRecord(page, '旧记录');
  await expect(editor.getByTestId('transcribe-speaker')).toHaveCount(0);

  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('button', { name: '恢复原始说话人', exact: true })).toHaveCount(0);
  await dialog.getByRole('button', { name: '添加说话人', exact: true }).click();
  await dialog.getByRole('textbox', { name: '说话人名称', exact: true }).fill('人工甲');
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['未分配', '未分配']);
  await editor.locator('[data-line="0"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '人工甲', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['人工甲', '未分配']);
  await expect(editor.getByText('已自动保存', { exact: true })).toBeVisible();

  for (let i = 0; i < 2; i++) {
    await editor.locator('[data-line="0"]').getByRole('button', { name: '删除这一行', exact: true }).click();
  }
  await expect(editor.locator('.transcribe-line')).toHaveCount(0);
  await expect(editor.getByText('已自动保存', { exact: true })).toBeVisible();
  await page.reload();
  const reopened = await openRecord(page, '旧记录', false);
  await expect(reopened.locator('.transcribe-line')).toHaveCount(0);
  expect(handle.records.get('seed-1')!.content.captions).toEqual([]);
});

test('VOS 跨模块契约：2xx 但 complete=false 拒绝落盘、空识别不建记录、MOSS 卸载调用 Python 服务', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  const fullCatalog = JSON.parse(await readFile(new URL('../../internal/catalog/catalog.json', import.meta.url), 'utf8')).models as Array<Record<string, unknown>>;
  const handle = await mockVosBackend(page, { models: [mossReady], transcribeMaxMinutes: 10, catalog: fullCatalog });
  let unloadCalled = false;
  await page.route('**/app/com.ictrek.v-voice/api/v1/models', route => route.fulfill({
    json: [{ ...mossReady, loaded: false }, { ...senseVoiceReady }],
  }));
  await page.route('**/app/com.ictrek.v-voice/api/v1/models/audiocpp-moss-transcribe-diarize-q8/unload', route => {
    unloadCalled = true;
    return route.fulfill({ json: { status: 'unloaded' } });
  });

  let mode: 'incompleteHeader' | 'incompleteBody' | 'silent' | 'plain' = 'incompleteHeader';
  await page.route('**/app/com.ictrek.v-voice/v1/audio/transcriptions', route => {
    const headers = { 'Content-Type': 'application/json', ...(mode === 'incompleteHeader' ? { 'X-VVoice-Transcription-Complete': 'false' } : {}) };
    const json = mode === 'incompleteHeader' || mode === 'incompleteBody'
      ? { text: '半截文本', duration: 5, complete: false, detail: '段 2 中途失败', segments: [{ start: 0, end: 5, text: '半截文本', speaker: 'S01' }] }
      : mode === 'silent'
        ? { text: '', language: 'zh', duration: 5, segments: [], words: [] }
        : { text: '完整的一句', language: 'zh', duration: 5, segments: [{ start: 0.2, end: 4.5, text: '完整的一句', speaker: 'S01' }], words: [] };
    return route.fulfill({ status: 200, headers, json });
  });

  await openTranscribeList(page);
  const fileInput = page.getByTestId('transcribe-page').locator('input[type="file"]');
  const selectMoss = async () => {
    const nodeControls = page.getByTestId('transcribe-node-controls');
    if (!(await nodeControls.getByRole('combobox', { name: '识别模型' }).textContent())?.includes('MOSS')) {
      await nodeControls.getByRole('combobox', { name: '识别模型' }).click();
      await page.getByRole('option', { name: /MOSS-Transcribe-Diarize/ }).click();
    }
  };
  await selectMoss();
  const upload = async (name: string) => {
    const wav = Buffer.alloc(44 + 5 * 16000 * 2);
    wav.write('RIFF', 0); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVE', 8);
    wav.write('fmt ', 12); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22);
    wav.writeUInt32LE(16000, 24); wav.writeUInt32LE(32000, 28); wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34);
    wav.write('data', 36); wav.writeUInt32LE(5 * 16000 * 2, 40);
    await fileInput.setInputFiles({ name, mimeType: 'audio/wav', buffer: wav });
  };

  // HTTP 200 但携带 X-VVoice-Transcription-Complete: false 时不得当成成功落盘。
  await upload('incomplete-header.wav');
  await expect(page.getByTestId('transcribe-page').getByRole('alert')).toContainText('段 2 中途失败');
  expect(handle.creates).toHaveLength(0);

  // HTTP 200 + JSON complete:false 同样拒绝。
  mode = 'incompleteBody';
  await upload('incomplete-body.wav');
  await expect(page.getByTestId('transcribe-page').getByRole('alert')).toContainText('段 2 中途失败');
  expect(handle.creates).toHaveLength(0);

  // 静音全空结果不建空转写记录，返回明确的人声提示。
  mode = 'silent';
  await upload('silent.wav');
  await expect(page.getByTestId('transcribe-page').getByRole('alert')).toContainText('没有识别出文字');
  expect(handle.creates).toHaveLength(0);

  mode = 'plain';
  await upload('ok.wav');
  await expect(page.getByTestId('transcript-editor')).toBeVisible();
  expect(handle.creates).toHaveLength(1);

  // 模型与节点页卸载 MOSS：既清 Go 工作台状态，也卸载 Python audio.cpp 子进程。
  await page.route('**/api/v1/creative-models', route => route.fulfill({ json: [{ key: mossModel, status: 'ready' }] }));
  await page.getByTestId('nav-models').click();
  const row = page.locator(`[data-model-id="moss-transcribe-diarize-q8"]`);
  await expect(row).toBeVisible();
  await expect(row).toContainText('MOSS-Transcribe-Diarize');
  await row.getByRole('button', { name: '卸载运行时' }).click();
  await expect.poll(() => unloadCalled).toBe(true);
  await expect(row.getByTestId('runtime-unload-notice')).toHaveText('运行时已卸载');
});

test('VOS 远端 placement 与本地 MOSS 并存时不把本地 MOSS 误标为远端执行模型', async ({ page }) => {
  test.skip(process.env.VITE_VOS !== 'true', '需要 VOS 构建');
  await mockVosBackend(page, { models: [mossReady] });
  const depId = 'a'.repeat(32);
  await page.route('**/api/v1/voice/compute/placements', route => route.fulfill({
    json: {
      can_force_admission: false,
      items: [{ deployment_id: depId, executor_id: 'exec-sv', node_id: 'node-1', node_name: '远端A', model_id: 'sensevoice-int8', profile: 'amd-cuda' }],
      nodes: [],
    },
  }));
  let remoteFormDeployment = '';
  let localMossCalled = false;
  await page.route('**/app/com.ictrek.v-voice/v1/audio/transcriptions', route => {
    localMossCalled = true;
    return route.fulfill({ status: 500, json: { detail: 'should not hit local MOSS when placement selected' } });
  });
  await page.route('**/api/com.ictrek.v-scheduler/api/v1/voice/compute/transcriptions', async route => {
    const body = route.request().postDataBuffer()!.toString('latin1');
    remoteFormDeployment = depId;
    expect(body).not.toContain('audiocpp-moss-transcribe-diarize-q8');
    return route.fulfill({
      json: {
        deployment_id: depId, executor_id: 'exec-sv', node_id: 'node-1', task_id: 't1', parts_total: 1,
        transcription: { text: '远端识别结果', language: 'zh', duration: 2, segments: [{ start: 0, end: 2, text: '远端识别结果' }], words: [] },
      },
    });
  });

  await openTranscribeList(page);
  const nodeControls = page.getByTestId('transcribe-node-controls');
  await nodeControls.getByRole('combobox', { name: '识别模型' }).click();
  await page.getByRole('option', { name: /MOSS-Transcribe-Diarize/ }).click();
  await nodeControls.getByRole('combobox', { name: '工作台执行节点' }).click();
  await page.getByRole('option', { name: /远端A/ }).click();

  await expect(page.getByTestId('transcribe-page').getByRole('button', { name: '上传音频', exact: true })).toBeEnabled();
  await page.getByTestId('transcribe-page').locator('input[type="file"]').setInputFiles({
    name: 'remote.wav', mimeType: 'audio/wav', buffer: Buffer.from('remote'),
  });
  await expect(page.getByTestId('transcript-editor')).toBeVisible();
  await expect(page.getByTestId('transcript-editor')).toContainText('远端识别结果');
  expect(remoteFormDeployment).toBe(depId);
  expect(localMossCalled).toBe(false);
});
