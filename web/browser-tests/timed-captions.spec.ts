import { expect, test } from '@playwright/test';
import { timedCaptions } from '../src/features/transcribe/timed-captions';

test('回听按原句切分，跨分片保留完整时间和校对文本', () => {
  const captions = [{ start: 0, end: 20, text: '开场。星期' }, { start: 20, end: 40, text: '三上午。散会。' }];
  const words = ['开场', '星期', '三', '上午', '散会'].map((word, i) => {
    const start = [1, 19.5, 20, 20.3, 31][i];
    return { word, start, end: start + 0.3 };
  });
  const result = timedCaptions(captions, words);
  expect(result.map(c => c.text)).toEqual(['开场。', '星期三上午。', '散会。']);
  expect(result[1].start).toBeLessThan(19.5);
  expect(result[1].end).toBeGreaterThan(20.6);
  expect(timedCaptions(captions, [])).toEqual(captions);
  const edited = { ...captions[1], text: '四上午。散会。' };
  expect(timedCaptions([captions[0], edited], words).at(-1)).toEqual(edited);
});

test('分片补句号不截断日期，长静音后的话独立定位', () => {
  const captions = [{ start: 0, end: 20, text: '星期。' }, { start: 20.1, end: 40, text: '三开会下一项。' }];
  const words = [
    { word: '星', start: 19.4, end: 19.7 }, { word: '期。', start: 19.7, end: 20 },
    { word: '三', start: 20.1, end: 20.4 }, { word: '开', start: 20.4, end: 20.6 },
    { word: '会', start: 20.6, end: 29 }, { word: '下一项。', start: 29, end: 30 },
  ];
  const result = timedCaptions(captions, words);
  expect(result.map(c => c.text)).toEqual(['星期。三开会', '下一项。']);
  expect(result[1].start).toBeGreaterThan(28);
});
