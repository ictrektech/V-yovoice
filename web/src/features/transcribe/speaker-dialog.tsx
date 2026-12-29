import { useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { TextInput } from '@astryxdesign/core/TextInput';
import { useTranslator } from '@astryxdesign/core/i18n';
import { AppDialog } from '../../shared/ui/app-dialog';
import { Selector } from '../../shared/selector';
import type { TranscriptCaption, TranscriptTurn } from '../../shared/workbench';

export type SpeakerEdit = { captions: TranscriptCaption[]; speakerNames: string[] };

export function namesIn(captions: TranscriptCaption[]) {
  return [...new Set(captions.flatMap(row => row.speaker ? [row.speaker] : []))];
}

const clean = (value: string) => value.normalize('NFC').trim().replace(/\s+/gu, ' ');
const key = (value: string) => clean(value).replace(/[A-Z]/g, letter => letter.toLowerCase());

// 按时间排序的字幕可以跳过已经结束的发言。相同覆盖时长保留最早的发言；transcript.create 写回的 turns 不一定有序，先排序。
function originalAttribution(rows: TranscriptCaption[], turns: TranscriptTurn[]) {
  const sorted = [...turns].sort((a, b) => a.start - b.start || a.end - b.end);
  let first = 0;
  return rows.map(row => {
    while (first < sorted.length && sorted[first].end <= row.start) first++;
    let best = 0;
    let speaker: string | undefined;
    for (let i = first; i < sorted.length && sorted[i].start < row.end; i++) {
      const turn = sorted[i];
      const overlap = Math.round(1000 * (Math.min(turn.end, row.end) - Math.max(turn.start, row.start)));
      if (overlap > best) { best = overlap; speaker = turn.speaker; }
    }
    return { ...row, speaker };
  });
}

interface Props extends SpeakerEdit {
  row: number | null;
  turns: TranscriptTurn[];
  onSave: (edit: SpeakerEdit) => void;
  onClose: () => void;
}

export function SpeakerDialog({ captions, speakerNames, turns, row, onSave, onClose }: Props) {
  const t = useTranslator();
  const label = (id: string) => t('@vvoice.speakers.' + id);
  const [mode, setMode] = useState<'list' | 'new' | 'rename' | 'merge' | 'confirm' | 'reset'>('list');
  const [source, setSource] = useState('');
  const [target, setTarget] = useState('');
  const [input, setInput] = useState('');
  const [badPaste, setBadPaste] = useState(false);
  const name = clean(input);
  // 重名判断只用于新建和改名；从列表直接发起合并时以用户选的目标为准。
  const duplicate = (mode === 'new' || mode === 'rename') && name
    ? speakerNames.find(item => (mode === 'new' || item !== source) && key(item) === key(name))
    : undefined;
  // 单行 <input> 会原生吞掉粘贴文本里的换行把两段名字拼起来；显式拦截并提示，直到用户重新输入。
  const invalid = badPaste || !name || /[\r\n\u2028\u2029]/.test(input) || new TextEncoder().encode(name).length > 64;
  const counts = new Map<string, number>();
  for (const { speaker } of captions) if (speaker) counts.set(speaker, (counts.get(speaker) ?? 0) + 1);
  const creating = mode === 'new';
  const editing = creating || mode === 'rename';
  const assign = (speaker?: string) => {
    const names = speaker && !speakerNames.includes(speaker) ? [...speakerNames, speaker] : speakerNames;
    onSave({ speakerNames: names, captions: captions.map((item, i) => i === row ? { ...item, speaker } : item) });
  };
  const backToList = () => { setInput(''); setBadPaste(false); setSource(''); setTarget(''); setMode('list'); };
  function submit() {
    if (mode === 'reset') {
      const restored = originalAttribution(captions, turns);
      onSave({ captions: restored, speakerNames: [...new Set(turns.map(turn => turn.speaker))] });
      return;
    }
    if (creating) { assign(name); return; }
    if (mode === 'merge') { setMode('confirm'); return; }
    if (duplicate && mode === 'rename') { setTarget(duplicate); setMode('confirm'); return; }
    const replacement = mode === 'confirm' ? target : name;
    onSave({
      captions: captions.map(item => item.speaker === source ? { ...item, speaker: replacement } : item),
      speakerNames: [...new Set(speakerNames.map(item => item === source ? replacement : item))],
    });
  }
  return <AppDialog title={label(row === null ? 'manage' : 'assign')} onClose={onClose}
    error={editing && invalid && (input || badPaste) ? label('invalid') : creating && duplicate ? label('exists') : ''}
    actions={<>
      <Button label={mode === 'list' ? label('done') : t('@yovoice.action.cancel')} onClick={() => { if (mode === 'list') onClose(); else backToList(); }} />
      {mode !== 'list' && <Button variant="primary" label={label(mode === 'confirm' ? 'confirm' : mode === 'reset' ? 'reset' : mode === 'merge' || (mode === 'rename' && duplicate) ? 'merge' : 'save')}
        isDisabled={editing && (invalid || (creating && !!duplicate))} onClick={submit} />}
    </>}>
    {mode === 'list' && <VStack gap={3}>
      {turns.length > 0 && row === null && <small>{label('parts')}</small>}
      {speakerNames.map(item => <HStack key={item} gap={2} vAlign="center" wrap="wrap">
        {row !== null ? <Button label={item} aria-pressed={captions[row].speaker === item} onClick={() => assign(item)} /> : <>
          <strong className="grow">{item}</strong>
          <small>{t('@vvoice.speakers.count', { count: counts.get(item) ?? 0 })}</small>
          <Button size="sm" label={label('rename')} onClick={() => { setSource(item); setInput(item); setMode('rename'); }} />
          <Button size="sm" label={label('merge')} isDisabled={speakerNames.length < 2}
            onClick={() => { setSource(item); setTarget(speakerNames.find(other => other !== item) ?? ''); setMode('merge'); }} />
        </>}
      </HStack>)}
      {row !== null && <Button label={label('clear')} onClick={() => assign()} />}
      <Button label={label('add')} onClick={() => setMode('new')} />
      {row === null && turns.length > 0 && <Button label={label('reset')} onClick={() => setMode('reset')} />}
    </VStack>}
    {editing && <TextInput label={label('name')} value={input} onChange={value => { setBadPaste(false); setInput(value); }} hasAutoFocus
      onPaste={event => {
        if (/[\r\n\u2028\u2029]/.test(event.clipboardData.getData('text'))) { event.preventDefault(); setBadPaste(true); }
      }} />}
    {mode === 'rename' && duplicate && <p>{t('@vvoice.speakers.confirmText', { source, target: duplicate, count: counts.get(source) ?? 0 })}</p>}
    {mode === 'merge' && <Selector label={label('target')} value={target} onChange={setTarget} width="100%"
      options={speakerNames.filter(item => item !== source).map(value => ({ value, label: value }))} />}
    {mode === 'confirm' && <p>{t('@vvoice.speakers.confirmText', { source, target, count: counts.get(source) ?? 0 })}</p>}
    {mode === 'reset' && <p>{label('resetText')}</p>}
  </AppDialog>;
}
