import { useEffect, useRef, useState } from 'react';
import { Button } from '@astryxdesign/core/Button';
import { HStack, VStack } from '@astryxdesign/core/Layout';
import { useTranslator } from '@astryxdesign/core/i18n';
import { ChevronDown, Database } from 'lucide-react';
import { readLocal, writeLocal } from '../../shared/lib/local-store';
import { attachRecording } from '../../shared/lib/runtime';
import { Selector } from '../../shared/selector';
import { AppDialog } from '../../shared/ui/app-dialog';
import type { Transcript, TranscriptCaption } from '../../shared/workbench';
import { destinations, lookup, openKnowledge, remember, remembered, submit, type Progress, type Target } from './knowledge-import';

const retryable = new Set(['failed', 'interrupted', 'busy', 'denied', 'invalid', 'tooLarge']);

export function ImportButton({ items, captions }: { items: Transcript[]; captions?: TranscriptCaption[] }) {
  const t = useTranslator();
  const label = (key: string) => t('@vvoice.import.' + key);
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState('');
  const [targets, setTargets] = useState<Target[]>([]);
  const [kb, setKB] = useState('');
  const [saved, setSaved] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [states, setStates] = useState<Record<string, Progress>>({});
  const [refresh, setRefresh] = useState(0);
  const [attached, setAttached] = useState<Record<string, Transcript>>({});
  const upload = useRef<HTMLInputElement>(null);
  const missing = useRef<Transcript | null>(null);
  const single = captions !== undefined;
  const ids = JSON.stringify(items.map(i => i.id));
  const target = targets.find(k => k.id === kb);
  const last = targets.find(k => k.id === saved);

  useEffect(() => {
    let cancelled = false;
    destinations().then(({ targets, key }) => {
      if (cancelled) return;
      const prior = targets.find(k => k.id === readLocal(key))?.id || '';
      setKey(key); setTargets(targets); setSaved(prior); setKB(prior || targets[0]?.id || '');
      setError(targets.length ? '' : 'empty');
    }).catch(e => {
      if (!cancelled) setError(['denied', 'absent', 'upgrade'].includes(e.message) ? e.message : 'unavailable');
    });
    return () => { cancelled = true; };
  }, [refresh]);

  useEffect(() => {
    if (!kb || !key || busy) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const records: string[] = JSON.parse(ids);
    const next: Record<string, Progress> = {};
    async function resume() {
      for (const id of records) {
        if (cancelled) return;
        const previous = remembered(key, kb, id);
        if (!previous || (next[id] && next[id].phase !== 'indexing')) continue;
        let state = previous;
        if (['indexing', 'ready', 'interrupted', 'disabled', 'changed'].includes(state.phase)) {
          try {
            const remote = await lookup(kb, id);
            if (cancelled) return;
            if (previous.phase === 'changed' && remote?.version) {
              state = { ...remote, phase: 'changed' };
            } else if (remote) state = remote;
            else if (!remote) state = { phase: 'interrupted' };
          } catch { state = { phase: 'interrupted' }; }
        }
        next[id] = state;
        remember(key, kb, id, state);
      }
      if (cancelled) return;
      // 同一文档的状态查询只更新索引进度，不能覆盖刚才的重复导入回执。
      const snapshot = { ...next };
      setStates(old => {
        const updated = { ...snapshot };
        for (const [id, state] of Object.entries(snapshot)) {
          const prior = old[id];
          if (prior?.existing && prior.document && prior.document === state.document
              && prior.version === state.version && state.phase === 'ready') {
            updated[id] = { ...state, existing: true };
          }
        }
        return updated;
      });
      if (Object.values(next).some(s => s.phase === 'indexing')) timer = setTimeout(resume, 3000);
    }
    void resume();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [ids, kb, key, busy]);

  async function run(records: Transcript[], mode: 'new' | 'retry' | 'update' = 'new') {
    if (!target || busy || !records.length) return;
    setBusy(true); setOpen(true); setSaved(kb); writeLocal(key, kb);
    const show = (id: string, state: Progress) => {
      remember(key, kb, id, state);
      setStates(old => ({ ...old, [id]: state }));
    };
    try {
      for (const item of records) {
        show(item.id, { phase: 'sending' });
        try {
          const result = await submit(kb, attached[item.id] ?? item, captions, mode === 'new' ? undefined : states[item.id]);
          show(item.id, result);
        } catch { show(item.id, { phase: 'interrupted' }); }
      }
    } finally { setBusy(false); }
  }

  async function restore(file?: File) {
    const item = missing.current;
    if (!file || !item || !window.confirm(label('confirmAudio'))) return;
    setBusy(true);
    try {
      const restored = await attachRecording(item.id, file);
      if (!restored.audioFile) throw new Error();
      setAttached(old => ({ ...old, [item.id]: restored }));
      writeLocal([key, kb, item.id].join('.'), '');
    } catch { setError('restoreError'); }
    finally { setBusy(false); }
  }

  const failed = items.filter(item => retryable.has(states[item.id]?.phase));
  const quick = single && last && !error && last.id === kb;
  const primary = single && items[0] ? attached[items[0].id] ?? items[0] : undefined;
  const phase = primary && states[primary.id]?.phase;
  const canSend = !!target && !busy && !error && items.length > 0 && (!single || !!captions.length);
  const choose = () => { setOpen(true); if (!busy) setRefresh(v => v + 1); };
  return <>
    <HStack gap={1} vAlign="center">
      <Button size="sm" icon={<Database />} label={quick ? label('sendTo') + last.name : label(single ? 'title' : 'batch')}
        isDisabled={!items.length || busy || (single && !captions.length)}
        onClick={() => quick && primary?.audioFile ? void run(items) : choose()} />
      {quick && <Button size="sm" variant="ghost" icon={<ChevronDown />} isIconOnly label={label('choose')} onClick={choose} />}
      {single && (phase || !primary?.audioFile) && <Button size="sm" variant="ghost" label={label(phase ?? 'missing')} onClick={choose} />}
    </HStack>
    {open && <AppDialog title={label('title')} width={560} onClose={() => setOpen(false)}
      subtitle={label('notice')} error={error ? label(error) : undefined}
      actions={<>
        {error && <Button label={label('reload')} onClick={() => setRefresh(v => v + 1)} />}
        {(error === 'absent' || error === 'unavailable') && <Button label={label('store')} onClick={async () => {
          try {
            const platform = window.vos_platform?.platform;
            if (!platform?.openTab) throw new Error();
            await platform.openTab({ page: 'Store' });
          } catch { setError('manualStore'); }
        }} />}
        {!!failed.length && <Button label={label('retry')} isDisabled={!canSend} onClick={() => void run(failed, 'retry')} />}
        {!error && <Button label={label('send')} variant="primary" isDisabled={!canSend} onClick={() => void run(items)} />}
      </>}>
      {target && !error && <Selector label={label('choose')} value={kb} options={targets.map(k => ({ value: k.id, label: k.name }))}
        onChange={id => { if (!busy) { setStates({}); setKB(id); } }} width="100%" />}
      <input hidden type="file" accept="audio/*,video/*" ref={upload} onChange={e => { void restore(e.target.files?.[0]); e.target.value = ''; }} />
      <VStack gap={2}>
        {items.map(item => {
          const state = states[item.id];
          return <HStack key={item.id} gap={2} vAlign="center" wrap="wrap">
            <strong className="grow">{item.name || label('recording')}</strong>
            <small role="status">{state ? label(state.existing && state.phase === 'ready' ? 'existing' : state.phase) : ''}</small>
            {(!(attached[item.id] ?? item).audioFile || state?.phase === 'missing') && <Button size="sm" label={label('attach')} isDisabled={busy || !target} onClick={() => { missing.current = item; upload.current?.click(); }} />}
            {state?.phase === 'changed' && <Button size="sm" label={label('update')} isDisabled={!canSend} onClick={() => void run([item], 'update')} />}
            {state?.phase === 'ready' && state.document && <Button size="sm" label={label('view')} onClick={() => void openKnowledge(kb, state.document!).catch(() => setError('unavailable'))} />}
          </HStack>;
        })}
      </VStack>
    </AppDialog>}
  </>;
}
