import type { AlignedWord, TranscriptCaption } from '../../shared/workbench';

const letters = (s: string) => s.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');

// 用非标点字符对齐原文；不把改写过的句子强行套到识别时的字词上。
export function timedCaptions(captions: TranscriptCaption[], words?: AlignedWord[]): TranscriptCaption[] {
  const source = captions.filter(c => c.text.trim());
  if (!words?.length || source.length > 20000) return source;
  const result: TranscriptCaption[] = [];
  let pending: TranscriptCaption | undefined;
  let cursor = 0;
  const flush = () => {
    if (pending) result.push(pending);
    pending = undefined;
  };
  for (const caption of source) {
    const { start, end, text } = caption;
    while (cursor < words.length && words[cursor].end <= start) cursor++;
    const tokens: AlignedWord[] = [];
    while (cursor < words.length && words[cursor].start < end) {
      const word = words[cursor++];
      if (letters(word.word)) tokens.push(word);
    }
    if (!tokens.length || tokens.some((w, i) => !(w.start >= start && w.end > w.start && w.end <= end)
        || (i > 0 && w.start < tokens[i - 1].start))
        || letters(tokens.map(w => w.word).join('')) !== letters(text)) {
      flush();
      result.push(caption);
      continue;
    }
    // 保留原始标点和空白。分片边界不是句末，连续语音可以跨字幕拼接。
    const chars = Array.from(text);
    let pos = 0;
    let consumed = 0;
    let expected = 0;
    for (const [i, token] of tokens.entries()) {
      const from = pos;
      expected += letters(token.word).length;
      while (pos < chars.length && consumed < expected) consumed += letters(chars[pos++]).length;
      while (pos < chars.length && !letters(chars[pos])) pos++;
      const piece = chars.slice(from, pos).join('');
      if (pending && token.start - pending.end > 0.85) flush();
      if (!pending) pending = { start: token.start, end: token.end, text: '' };
      else if (i === 0 && /[a-z]$/i.test(pending.text) && /^[a-z]/i.test(piece)) pending.text += ' ';
      pending.text += piece;
      pending.end = Math.max(pending.end, token.end);
      const elapsed = pending.end - pending.start;
      // ASR 会给恰好撞到分片末尾的字补句号。下一片紧接着说话时，
      // 保留原文，推迟切分到下一处停顿，避免只播放半个时间或日期。
      const next = words[cursor];
      const clipped = i === tokens.length - 1 && Math.abs(token.end - end) < 0.01
        && token.end - token.start < 0.65 && next && next.start - end <= 0.45
        && /[。.]$/.test(token.word.trim()) && /[。.]$/.test(piece.trim());
      const stop = /[。！？!?；;]|\.(?:\s|$)/u.test(piece)
        && !(/\d\.$/.test(piece) && /^\d/.test(chars[pos] ?? ''));
      // 单字时间有时包含后面的长静音，下一句要从下一个字开始。
      const longPause = letters(token.word).length === 1 && token.end - token.start >= 1.5;
      if ((!clipped && stop) || longPause || (elapsed >= 1.5 && /[，,：:]/u.test(piece))) flush();
    }
  }
  flush();
  if (result.length > 20000 || result.some(c => !c.text.trim() || c.text.length > 4000)) return source;
  const originals = new Set(source);
  return result.map(c => {
    if (originals.has(c)) return c;
    return { ...c, start: Math.max(0, c.start - 0.35), end: Math.min(source[source.length - 1].end, c.end + 0.45) };
  });
}
