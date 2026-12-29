import { CallError } from './call-error';

// 浏览器直接格式化当前字幕，断网未保存时也能导出。
export function formatCaptions(data: unknown): string {
  const { captions, format, speaker } = data as { captions: { start: number; end: number; text: string; speaker?: string }[]; format: string; speaker?: boolean };
  const clock = (seconds: number, separator: string) => { const ms = Math.max(0, Math.round(seconds * 1000)); return [ms / 3600000, ms / 60000 % 60, ms / 1000 % 60].map(v => String(Math.floor(v)).padStart(2, '0')).join(':') + separator + String(ms % 1000).padStart(3, '0'); };
  const text = (c: { text: string }) => c.text.replace(/\r\n?/g, '\n').replace(/\n\s*\n+/g, '\n');
  const name = (c: { speaker?: string }) => (c.speaker ?? '').trim().replace(/\s+/gu, ' ');
  const escapeVtt = (value: string) => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
  if (format === 'srt') return captions.map((c, i) => `${i + 1}\n${clock(c.start, ',')} --> ${clock(c.end, ',')}\n${speaker && name(c) ? `${name(c)}: ` : ''}${text(c)}\n`).join('\n');
  if (format === 'vtt') return ['WEBVTT\n', ...captions.map(c => `${clock(c.start, '.')} --> ${clock(c.end, '.')}\n${speaker && name(c) ? `<v ${escapeVtt(name(c))}>` : ''}${escapeVtt(text(c))}\n`)].join('\n');
  if (format === 'txt') return captions.map(c => `${speaker && name(c) ? `${name(c)}: ` : ''}${text(c).trim()}\n`).join('');
  throw new CallError('@yovoice.error.requestInvalid');
}
