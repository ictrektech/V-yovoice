import { timedCaptions } from './timed-captions';
import { call } from '../../shared/lib/client';
import { hybRagAbsent, hybRagFetch, vosFetch } from '../../shared/lib/vos';
import { readLocal, writeLocal } from '../../shared/lib/local-store';
import type { Transcript, TranscriptCaption, TranscriptContent } from '../../shared/workbench';

export type Target = { id: string; name: string };
export type Phase = 'sending' | 'indexing' | 'ready' | 'changed' | 'missing' | 'failed' | 'denied' | 'disabled' | 'different' | 'busy' | 'interrupted' | 'invalid' | 'tooLarge';
export type Progress = { phase: Phase; existing?: boolean; version?: string; document?: string };
type Receipt = { action: string; id?: string; version?: string; status?: string; ready?: boolean };

export async function destinations() {
  const [identity, response] = await Promise.all([
    vosFetch('/studio-api/import-scope'), hybRagFetch('?voice_targets=1'),
  ]);
  if (response.status === 403) throw new Error('denied');
  if (!response.ok) {
    if (await hybRagAbsent().catch(() => false)) throw new Error('absent');
    throw new Error('unavailable');
  }
  const { voice_targets: targets } = await response.json();
  if (!Array.isArray(targets)) throw new Error('upgrade');
  const { scope } = await identity.json();
  if (!scope) throw new Error('unavailable');
  return { targets: targets as Target[], key: 'vvoice.hybrag.' + scope };
}

function endpoint(kb: string) {
  return '/' + encodeURIComponent(kb) + '/knowledge/voice';
}

async function receipt(response: Response, submitted = false): Promise<Progress | undefined> {
  if (response.status === 403) return { phase: 'denied' };
  if (response.status === 413) return { phase: 'tooLarge' };
  if (response.status === 400) return { phase: 'invalid' };
  if (!response.ok) throw new Error('unavailable');
  const data: Receipt = await response.json();
  if (data.action === 'missing') return;
  if (!data.id || !data.status) throw new Error('unavailable');
  const phase = data.action === 'changed' ? 'changed' : data.action === 'busy' ? 'busy'
    : data.action === 'audio_changed' ? 'different' : data.ready ? 'ready'
    : ['failed', 'cancelled'].includes(data.status) ? 'failed'
    : data.status === 'completed' ? 'disabled' : 'indexing';
  return { phase, existing: submitted && data.action === 'existing', version: data.version, document: data.id };
}

export async function lookup(kb: string, id: string) {
  return receipt(await hybRagFetch(endpoint(kb) + '/' + encodeURIComponent(id)));
}

export function remembered(key: string, kb: string, id: string): Progress | undefined {
  const phase = readLocal([key, kb, id].join('.'));
  if (!phase) return;
  return { phase: phase === 'sending' ? 'interrupted' : phase as Phase };
}

export function remember(key: string, kb: string, id: string, state: Progress) {
  writeLocal([key, kb, id].join('.'), state.phase);
}

export async function submit(kb: string, item: Transcript, current?: TranscriptCaption[], previous?: Progress): Promise<Progress> {
  const body = new FormData();
  body.set('record', item.id);
  if (previous?.phase === 'failed') {
    body.set('retry', 'true');
  } else {
    if (!item.audioFile) return { phase: 'missing' };
    const saved = await call<TranscriptContent>('transcript.read', { id: item.id });
    const captions = current ?? saved.captions;
    if (!captions?.some(c => c.text.trim())) return { phase: 'invalid' };
    body.set('captions', JSON.stringify(timedCaptions(captions, saved.words)));
    if (previous?.phase === 'changed' && previous.version) body.set('expected', previous.version);
    const sourceExt = item.audioFile.split('.').pop()?.toLowerCase();
    const legacy = !sourceExt || !['wav', 'mp3', 'm4a', 'flac', 'ogg'].includes(sourceExt);
    const audio = await vosFetch('/studio-api/media/outputs/' + encodeURIComponent(item.audioFile) + (legacy ? '?voice=1' : ''));
    if (!audio.ok) return { phase: 'missing' };
    const ext = audio.headers.get('X-Audio-Extension')?.slice(1) || sourceExt;
    body.set('file', await audio.blob(), (item.name || item.id).replace(/[/\\]/g, '_') + '.' + ext);
  }
  const result = await receipt(await hybRagFetch(endpoint(kb), { method: 'POST', body }), !body.has('retry'));
  return result ?? { phase: 'interrupted' };
}

export async function openKnowledge(kb: string, id: string) {
  const url = '/app/com.ictrek.hybrag/platform/knowledge-bases/' + encodeURIComponent(kb) + '?knowledge_id=' + encodeURIComponent(id);
  const bridge = window.vos_platform?.platform;
  if (bridge?.openTab) return bridge.openTab({ url, title: 'HybRAG' });
  window.open(url, '_blank', 'noopener');
}
