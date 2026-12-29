import { test, expect, type Page } from '@playwright/test';
import { formatCaptions } from '../src/shared/lib/format-captions';
import { emptyState, type InstalledModel, type TranscriptCaption } from '../src/shared/workbench';
import { seedState } from './seed';

// 说话人编辑的规则与预览模式交互：普通浏览器预览（非 VOS）也会执行这些用例。

const parseClock = (value: string) => {
  const match = /^(\d+):(\d{2}):(\d{2})[,.](\d{3})$/.exec(value.trim());
  if (!match) throw new Error(`无效字幕时间：${value}`);
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]) + Number(match[4]) / 1000;
};
const unescapeVtt = (value: string) => value.replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&amp;', '&');

function parseSrt(input: string) {
  return input.trim().split(/\n\n+/).map(block => {
    const lines = block.split('\n');
    const [start, end] = lines[1].split(' --> ');
    const body = lines.slice(2).join('\n');
    const colon = body.indexOf(': ');
    return colon > 0
      ? { start: parseClock(start), end: parseClock(end), speaker: body.slice(0, colon), text: body.slice(colon + 2) }
      : { start: parseClock(start), end: parseClock(end), text: body };
  });
}

function parseVtt(input: string) {
  return input.replace(/^WEBVTT\n\n?/, '').trim().split(/\n\n+/).map(block => {
    const lines = block.split('\n');
    const [start, end] = lines[0].split(' --> ');
    const raw = lines.slice(1).join('\n');
    const match = /^<v ([^>]*)>([\s\S]*)$/.exec(raw);
    return match
      ? { start: parseClock(start), end: parseClock(end), speaker: unescapeVtt(match[1]), text: unescapeVtt(match[2]) }
      : { start: parseClock(start), end: parseClock(end), text: unescapeVtt(raw) };
  });
}

test('说话人字幕格式化：SRT 名字前缀、VTT <v> 与特殊字符转义、未分配行不加名字、空行合并且与 Go 规则一致', () => {
  const captions = [
    { start: 0.5, end: 3, text: '第一句', speaker: '旁白' },
    { start: 4, end: 7, text: '第二句\n\n换行', speaker: '小明' },
    { start: 59.9996, end: 3661.2345, text: '  <静音> & "引用"  ', speaker: 'A  & <B>' },
    { start: 10, end: 11, text: '没有说话人' },
  ];
  expect(formatCaptions({ captions: captions.slice(0, 2), format: 'srt', speaker: true })).toBe(
    '1\n00:00:00,500 --> 00:00:03,000\n旁白: 第一句\n\n2\n00:00:04,000 --> 00:00:07,000\n小明: 第二句\n换行\n',
  );
  expect(formatCaptions({ captions: captions.slice(0, 2), format: 'vtt', speaker: true })).toBe(
    'WEBVTT\n\n00:00:00.500 --> 00:00:03.000\n<v 旁白>第一句\n\n00:00:04.000 --> 00:00:07.000\n<v 小明>第二句\n换行\n',
  );
  expect(formatCaptions({ captions: [captions[2]], format: 'vtt', speaker: true })).toBe(
    'WEBVTT\n\n00:01:00.000 --> 01:01:01.235\n<v A &amp; &lt;B&gt;>  &lt;静音&gt; &amp; "引用"  \n',
  );
  expect(formatCaptions({ captions: [{ start: 1, end: 4, text: '<静音>' }], format: 'vtt', speaker: false })).toBe(
    'WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n&lt;静音&gt;\n',
  );
  expect(formatCaptions({ captions: [captions[2]], format: 'srt', speaker: true })).toBe(
    '1\n00:01:00,000 --> 01:01:01,235\nA & <B>:   <静音> & "引用"  \n',
  );
  // 带 speaker=false 时不输出名字；txt 格式与 Go 一致（withSpeaker 时也带名字前缀）。
  expect(formatCaptions({ captions: captions.slice(0, 1), format: 'srt', speaker: false })).toBe('1\n00:00:00,500 --> 00:00:03,000\n第一句\n');
  expect(formatCaptions({ captions, format: 'txt', speaker: true })).toBe('旁白: 第一句\n小明: 第二句\n换行\nA & <B>: <静音> & "引用"\n没有说话人\n');
  expect(formatCaptions({ captions, format: 'txt', speaker: false })).toBe('第一句\n第二句\n换行\n<静音> & "引用"\n没有说话人\n');
  expect(() => formatCaptions({ captions, format: 'doc' })).toThrow('@yovoice.error.requestInvalid');
});

test('SRT / WebVTT / 复制文本往返解析：名称与正文一致、起止点误差 ≤ 1 毫秒', () => {
  const captions: TranscriptCaption[] = [
    { start: 0, end: 1.234, text: '你好，世界', speaker: '张三' },
    { start: 1.5, end: 3.001, text: 'English & <tag>\n第二行', speaker: 'Alice & Bob' },
    { start: 3.2, end: 4.8, text: '这行没有归属' },
    { start: 5.05, end: 8.999, text: '最后一句\n带换行', speaker: 'Сергей' },
  ];
  const srt = formatCaptions({ captions, format: 'srt', speaker: true });
  const vtt = formatCaptions({ captions, format: 'vtt', speaker: true });
  const copy = captions.map(c => { const body = c.text.replace(/\n\s*\n+/g, '\n').trim(); return c.speaker ? `${c.speaker}: ${body}` : body; }).join('\n');

  const srtRows = parseSrt(srt);
  const vttRows = parseVtt(vtt);
  expect(srtRows).toHaveLength(captions.length);
  expect(vttRows).toHaveLength(captions.length);
  captions.forEach((c, i) => {
    expect(srtRows[i].speaker).toBe(c.speaker);
    expect(vttRows[i].speaker).toBe(c.speaker);
    expect(srtRows[i].text).toBe(c.text);
    expect(vttRows[i].text).toBe(c.text);
    expect(Math.abs(srtRows[i].start - c.start)).toBeLessThanOrEqual(0.001);
    expect(Math.abs(srtRows[i].end - c.end)).toBeLessThanOrEqual(0.001);
    expect(Math.abs(vttRows[i].start - c.start)).toBeLessThanOrEqual(0.001);
    expect(Math.abs(vttRows[i].end - c.end)).toBeLessThanOrEqual(0.001);
  });
  expect(copy.split('\n')).toEqual([
    '张三: 你好，世界',
    'Alice & Bob: English & <tag>',
    '第二行',
    '这行没有归属',
    'Сергей: 最后一句',
    '带换行',
  ]);
});

const moss: InstalledModel = { id: 'moss-transcribe-diarize-q8', path: 'MOSS-Transcribe-Diarize-GGUF', managed: true };
const plainAsr: InstalledModel = { id: 'qwen3-asr-0.6b-q8', path: 'Qwen3-ASR-GGUF', managed: true };

async function openPreviewEditor(page: Page, model: InstalledModel, name = '采访录音') {
  const state = emptyState();
  state.models = [model];
  await seedState(page, state);
  await page.goto('/');
  await page.getByTestId('nav-transcribe').click();
  await page.getByTestId('transcribe-page').locator('input[type=file]').setInputFiles({
    name: `${name}.mp3`, mimeType: 'audio/mpeg', buffer: Buffer.from('mp3'),
  });
  const editor = page.getByTestId('transcript-editor');
  await expect(editor.getByRole('heading', { name, exact: true })).toBeVisible();
  await expect(editor.locator('.transcribe-line').first()).toBeVisible();
  return editor;
}

async function reloadIntoPreviewTranscript(page: Page, name: string) {
  await page.reload();
  await page.getByTestId('nav-transcribe').click();
  await page.getByTestId('transcribe-page').getByRole('button', { name, exact: true }).click();
  await expect(page.getByTestId('transcript-editor').getByRole('heading', { name, exact: true })).toBeVisible();
}

test('预览说话人管理：列表计数、新建去空白、非法名称拒绝、重名提示与取消不改记录、普通 ASR 默认不显示行标签但可主动启用', async ({ page }) => {
  const editor = await openPreviewEditor(page, moss);
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S02', 'S02']);

  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  let dialog = page.getByRole('dialog');
  await expect(dialog.getByText('1 条字幕', { exact: true })).toBeVisible();
  await expect(dialog.getByText('2 条字幕', { exact: true })).toBeVisible();

  // 非法名称：空/纯空白、换行、超过 64 个 UTF-8 字节（22 个汉字为 66 字节，但字符数只有 22）。
  await dialog.getByRole('button', { name: '添加说话人', exact: true }).click();
  const nameInput = dialog.getByRole('textbox', { name: '说话人名称', exact: true });
  await nameInput.fill('   ');
  await expect(dialog.getByRole('button', { name: '保存', exact: true })).toBeDisabled();
  // 粘贴带换行的文本会被显式拒绝并提示，而不是被单行 input 静默拼接。
  await nameInput.evaluate(element => {
    const data = new DataTransfer();
    data.setData('text/plain', '第一行\n第二行');
    element.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }));
  });
  await expect(dialog.getByText('请输入单行名称，最多 64 个 UTF-8 字节。')).toBeVisible();
  await expect(dialog.getByRole('button', { name: '保存', exact: true })).toBeDisabled();
  await nameInput.fill('有效名字');
  await expect(dialog.getByText('请输入单行名称，最多 64 个 UTF-8 字节。')).toHaveCount(0);
  await nameInput.fill('中'.repeat(22));
  await expect(dialog.getByRole('button', { name: '保存', exact: true })).toBeDisabled();

  // 新建重名（忽略大小写和连续空白）提示已存在且不执行；取消回列表不改记录。
  await nameInput.fill('s01');
  await expect(dialog.getByText('说话人已存在，请从列表选择。')).toBeVisible();
  await expect(dialog.getByRole('button', { name: '保存', exact: true })).toBeDisabled();
  await dialog.getByRole('button', { name: '取消', exact: true }).click();
  await expect(dialog.getByRole('heading', { name: '管理说话人', exact: true })).toBeVisible();
  await expect(dialog.locator('strong', { hasText: 'S01' })).toBeVisible();

  // 添加带首尾空白的名字，保存后去除首尾空白并保留大小写。
  await dialog.getByRole('button', { name: '添加说话人', exact: true }).click();
  await dialog.getByRole('textbox', { name: '说话人名称', exact: true }).fill('  张三  ');
  await dialog.getByRole('button', { name: '保存', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  dialog = page.getByRole('dialog');
  await expect(dialog.locator('strong', { hasText: '张三' })).toBeVisible();
  // 未被引用的说话人（0 条字幕）不出现在导出的字幕里。
  await dialog.getByRole('button', { name: '完成', exact: true }).click();
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await editor.getByRole('button', { name: /的更多操作/ }).click();
  await page.getByRole('menuitem', { name: '复制全文', exact: true }).click();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toContain('S01: ');
  expect(copied).not.toContain('张三');

  // 普通 ASR 默认保持原界面（无行首说话人按钮），管理说话人里添加名字后可逐行人工标注。
  const plainEditor = await openPreviewEditor(page, plainAsr, '普通访谈');
  await expect(plainEditor.getByTestId('transcribe-speaker')).toHaveCount(0);
  await plainEditor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('button', { name: '恢复原始说话人', exact: true })).toHaveCount(0);
  await page.getByRole('dialog').getByRole('button', { name: '添加说话人', exact: true }).click();
  await page.getByRole('dialog').getByRole('textbox', { name: '说话人名称', exact: true }).fill('主持人');
  await page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click();
  await expect(plainEditor.getByTestId('transcribe-speaker')).toHaveText(['未分配', '未分配', '未分配']);
  await plainEditor.locator('[data-line="1"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '主持人', exact: true }).click();
  await expect(plainEditor.getByTestId('transcribe-speaker')).toHaveText(['未分配', '主持人', '未分配']);
});

test('预览单行纠错、改名冲突合并、撤销重做与重开持久化', async ({ page }) => {
  const editor = await openPreviewEditor(page, moss);
  const line = (n: number) => editor.getByRole('textbox', { name: `第 ${n} 行字幕`, exact: true });
  const textsBefore = await Promise.all([1, 2, 3].map(n => line(n).inputValue()));

  // 单行改派给已有说话人、改派给新说话人、清除归属，均只影响目标行。
  await editor.locator('[data-line="1"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: 'S01', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S01', 'S02']);

  await editor.locator('[data-line="0"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '添加说话人', exact: true }).click();
  await page.getByRole('dialog').getByRole('textbox', { name: '说话人名称', exact: true }).fill('嘉宾A');
  await page.getByRole('dialog').getByRole('button', { name: '保存', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', 'S01', 'S02']);

  await editor.locator('[data-line="1"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: '清除本行归属', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', 'S02']);

  // 改名冲突：S02 改成嘉宾A（忽略大小写也可冲突，这里直接重名），提示合并；先取消，再确认。
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const sourceRow = dialog.locator('strong', { hasText: 'S02' }).locator('..');
  await sourceRow.getByRole('button', { name: '改名', exact: true }).click();
  await dialog.getByRole('textbox', { name: '说话人名称', exact: true }).fill('嘉宾A');
  await expect(dialog.getByText(/将「S02」合并到「嘉宾A」.*共影响 1 条字幕/)).toBeVisible();
  await dialog.getByRole('button', { name: '取消', exact: true }).click();
  // 取消回到列表且未修改记录。
  await expect(dialog.locator('strong', { hasText: 'S02' })).toBeVisible();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', 'S02']);

  // 从列表点合并：选目标、看确认来源与影响行数、确认后沿用目标名称。
  await sourceRow.getByRole('button', { name: '合并说话人', exact: true }).click();
  await dialog.getByRole('combobox', { name: '合并到', exact: true }).click();
  await page.getByRole('option', { name: '嘉宾A', exact: true }).click();
  await dialog.getByRole('button', { name: '合并说话人', exact: true }).click();
  await expect(dialog.getByText(/将「S02」合并到「嘉宾A」.*共影响 1 条字幕/)).toBeVisible();
  await dialog.getByRole('button', { name: '确认合并', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', '嘉宾A']);

  // 正文、行数、时间未变；撤销逐步回退每次批量操作，重做恢复。
  await expect(editor.locator('.transcribe-line')).toHaveCount(3);
  for (let i = 0; i < 3; i++) await expect(line(i + 1)).toHaveValue(textsBefore[i]);
  await editor.getByRole('button', { name: '撤销', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', 'S02']);
  // 在字幕文本框内用快捷键重做。
  await line(1).focus();
  await page.keyboard.press('Control+Shift+z');
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', '嘉宾A']);
  await line(1).focus();
  await page.keyboard.press('Control+z');
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', 'S02']);
  await page.keyboard.press('Control+y');
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', '嘉宾A']);

  // 自动保存后重开仍保留。
  await expect(editor.getByText('已自动保存')).toBeVisible();
  await reloadIntoPreviewTranscript(page, '采访录音');
  await expect(page.getByTestId('transcript-editor').getByTestId('transcribe-speaker')).toHaveText(['嘉宾A', '未分配', '嘉宾A']);
  await expect(page.getByTestId('transcript-editor').locator('[data-line="1"] textarea')).toHaveValue(textsBefore[1]);
});

test('预览跨人合行确认沿用前一行、同人合行免确认、拆行保留说话人与恢复原始归属', async ({ page }) => {
  const editor = await openPreviewEditor(page, moss, '合并测试');
  const line = (n: number) => editor.getByRole('textbox', { name: `第 ${n} 行字幕`, exact: true });

  // 第 1 行 S01、第 2 行 S02：点合并按钮弹出确认，取消不改，确认后沿用第 1 行归属 S01。
  await editor.locator('[data-line="0"]').getByRole('button', { name: '与下一行合并', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('沿用前一行的归属「S01」');
  await dialog.getByRole('button', { name: '取消', exact: true }).click();
  await expect(editor.locator('.transcribe-line')).toHaveCount(3);

  // 通过行尾 Delete 触发跨人合行并确认。
  await line(1).focus();
  await line(1).evaluate((field: HTMLTextAreaElement) => field.setSelectionRange(field.value.length, field.value.length));
  await page.keyboard.press('Delete');
  await page.getByRole('dialog').getByRole('button', { name: '与下一行合并', exact: true }).click();
  await expect(editor.locator('.transcribe-line')).toHaveCount(2);
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S02']);
  await expect(line(1)).toHaveValue('浏览器预览不运行识别模型这是模拟的转写文字');

  // 把第 2 行（S02）拆成两行后两行都保留 S02，此时合并它们属于同人合行，不再弹确认。
  await line(2).focus();
  await line(2).evaluate((field: HTMLTextAreaElement) => field.setSelectionRange(4, 4));
  await page.keyboard.press('Enter');
  await expect(editor.locator('.transcribe-line')).toHaveCount(3);
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S02', 'S02']);
  await editor.locator('[data-line="1"]').getByRole('button', { name: '与下一行合并', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(editor.locator('.transcribe-line')).toHaveCount(2);
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S02']);

  // 手动把两行都改成 S01、改写第 1 行正文后再恢复原始说话人：正文与行数不变，只恢复归属；取消不改，确认可撤销重做。
  await editor.locator('[data-line="1"]').getByTestId('transcribe-speaker').click();
  await page.getByRole('dialog').getByRole('button', { name: 'S01', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S01']);
  await line(1).fill('人工改写后的正文');
  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '恢复原始说话人', exact: true }).click();
  await expect(page.getByRole('dialog')).toContainText('恢复原始编号和归属');
  await page.getByRole('dialog').getByRole('button', { name: '取消', exact: true }).click();
  // 取消回到说话人列表且未改动归属，点完成关闭弹窗。
  await expect(page.getByRole('dialog').getByRole('button', { name: '恢复原始说话人', exact: true })).toBeVisible();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S01']);
  await page.getByRole('dialog').getByRole('button', { name: '完成', exact: true }).click();

  await editor.getByRole('button', { name: '管理说话人', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '恢复原始说话人', exact: true }).click();
  await page.getByRole('dialog').getByRole('button', { name: '恢复原始说话人', exact: true }).click();
  await expect(editor.locator('.transcribe-line')).toHaveCount(2);
  await expect(line(1)).toHaveValue('人工改写后的正文');
  await expect.poll(() => editor.getByTestId('transcribe-speaker').allTextContents()).toEqual(['S01', 'S02']);

  await editor.getByRole('button', { name: '撤销', exact: true }).click();
  await expect(editor.getByTestId('transcribe-speaker')).toHaveText(['S01', 'S01']);
  await editor.getByRole('button', { name: '重做', exact: true }).click();
  await expect.poll(() => editor.getByTestId('transcribe-speaker').allTextContents()).toEqual(['S01', 'S02']);
});

test('预览后端 transcript.save 校验说话人字节/换行/非法时间并保护原始 speakers 快照', async ({ page }) => {
  const editor = await openPreviewEditor(page, moss);
  await expect(editor.getByTestId('transcribe-speaker')).toHaveCount(3);
  const results = await page.evaluate(async () => {
    const loadModule = new Function('p', 'return import(p)') as (p: string) => Promise<{ previewCall: (method: string, data: unknown) => Promise<unknown> }>;
    const rpc = await loadModule('/src/shared/lib/preview/rpc.ts');
    const state = (await rpc.previewCall('state.get', {})) as { state: { transcripts: { id: string }[] } };
    const id = state.state.transcripts[0].id;
    const before = (await rpc.previewCall('transcript.read', { id })) as { speakers: unknown[] };
    const originalSpeakers = JSON.parse(JSON.stringify(before.speakers));
    const attempt = async (data: unknown) => {
      try {
        await rpc.previewCall('transcript.save', data);
        return 'ok';
      } catch (error) {
        return (error as { code?: string; message?: string }).code ?? (error as Error).message;
      }
    };
    const outcomes = {
      newlineSpeaker: await attempt({ id, captions: [{ start: 0, end: 1, text: '正文', speaker: '甲\n乙' }] }),
      longUtf8Speaker: await attempt({ id, captions: [{ start: 0, end: 1, text: '正文', speaker: '中'.repeat(22) }] }),
      nanTime: await attempt({ id, captions: [{ start: NaN, end: 1, text: '正文' }] }),
      badSpeakerNames: await attempt({ id, captions: [{ start: 0, end: 1, text: '正文' }], speakerNames: ['   '] }),
      valid: await attempt({ id, captions: [{ start: 0, end: 1, text: '正文', speaker: '张三' }], speakerNames: ['张三'] }),
    };
    const after = (await rpc.previewCall('transcript.read', { id })) as { speakers: unknown[]; captions: { start: number; end: number; text: string; speaker?: string }[] };
    return { outcomes, speakersUnchanged: JSON.stringify(after.speakers) === JSON.stringify(originalSpeakers), first: after.captions[0] };
  });
  expect(results.outcomes.newlineSpeaker).toBe('@yovoice.error.requestInvalid');
  expect(results.outcomes.longUtf8Speaker).toBe('@yovoice.error.requestInvalid');
  expect(results.outcomes.nanTime).toBe('@yovoice.error.requestInvalid');
  expect(results.outcomes.badSpeakerNames).toBe('@yovoice.error.requestInvalid');
  expect(results.outcomes.valid).toBe('ok');
  expect(results.speakersUnchanged).toBe(true);
  expect(results.first).toEqual({ start: 0, end: 1, text: '正文', speaker: '张三' });
});
